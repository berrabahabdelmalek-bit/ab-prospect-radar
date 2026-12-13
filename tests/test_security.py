"""Tests de sécurité (vague 2) : XSS, SSRF, e-mail verrouillé, exports, jeton local."""

from __future__ import annotations

import asyncio
import itertools
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("COMPANY_NAME", "Agence Test")

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import config, database, main  # noqa: E402
from backend.web_auditor import (  # noqa: E402
    BlockedUrlError,
    audit_single_url,
    is_public_ip,
    validate_public_url,
)

_counter = itertools.count(1)


def insert_prospect(nom="Entreprise Test", statut="A_CONTACTER", email=None, ville="Lyon"):
    n = next(_counter)
    conn = database.get_connection()
    pid = database.upsert_prospect(conn, {
        "siret": f"100000000000{n:02d}",
        "source": "sirene",
        "nom": nom,
        "nom_normalise": nom.lower(),
        "ville": ville,
        "lat": 45.7640,
        "lon": 4.8357,
        "distance_km": 1.0,
        "email": email,
    })
    conn.execute("UPDATE prospects SET statut_kanban = ? WHERE id = ?", (statut, pid))
    conn.commit()
    conn.close()
    return pid


class FakeSMTP:
    sent = 0
    fail = False

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def login(self, user, password):
        if FakeSMTP.fail:
            raise RuntimeError("535 auth failed for secret-app-password")

    def send_message(self, msg):
        FakeSMTP.sent += 1


class TestSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        database.DB_PATH = Path(_TMP.name) / "test_security.db"
        config.DB_PATH = database.DB_PATH
        database.init_db()
        cls.client = TestClient(main.app)

    def test_frontend_escapes_and_no_serialized_onclick(self) -> None:
        html = (Path(__file__).resolve().parent.parent / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertIn("function escapeHtml", html)
        self.assertNotIn("onclick='openProspect(${JSON.stringify", html)
        self.assertNotIn("JSON.stringify(p)", html)
        self.assertIn("data-open-prospect", html)
        self.assertIn("integrity=\"sha384-", html)

    def test_api_version(self) -> None:
        self.assertEqual(main.app.version, "0.2.0")

    def test_limit_is_bounded(self) -> None:
        for bad in ("0", "-5", "99999"):
            resp = self.client.get(f"/api/prospects?limit={bad}")
            self.assertEqual(resp.status_code, 422, bad)

    def test_csv_safe_and_filtered_export(self) -> None:
        self.assertEqual(main.csv_safe("=2+5"), "'=2+5")
        self.assertEqual(main.csv_safe("+33 6 00"), "'+33 6 00")
        self.assertEqual(main.csv_safe("-2"), "'-2")
        self.assertEqual(main.csv_safe("@SUM(A1)"), "'@SUM(A1)")
        self.assertEqual(main.csv_safe("Boulangerie"), "Boulangerie")

        insert_prospect(nom="=cmd|' /C calc'!A0", statut="RDV")
        insert_prospect(nom="Hors Filtre SARL", statut="A_CONTACTER")
        resp = self.client.get("/api/export/csv?statut=RDV")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("'=cmd", resp.text)
        self.assertNotIn("Hors Filtre SARL", resp.text)
        resp_json = self.client.get("/api/export/json?statut=RDV")
        noms = [p["nom"] for p in resp_json.json()["prospects"]]
        self.assertNotIn("Hors Filtre SARL", noms)

    def test_ssrf_refuses_private_and_loopback(self) -> None:
        self.assertFalse(is_public_ip("127.0.0.1"))
        self.assertFalse(is_public_ip("10.0.0.5"))
        self.assertFalse(is_public_ip("192.168.1.1"))
        self.assertFalse(is_public_ip("::1"))
        self.assertFalse(is_public_ip("169.254.169.254"))
        self.assertTrue(is_public_ip("8.8.8.8"))
        for url in ("http://127.0.0.1:8001/api/stats", "http://10.0.0.1/", "http://[::1]/",
                    "file:///etc/passwd", "http://localhost:8001/"):
            with self.assertRaises(BlockedUrlError, msg=url):
                asyncio.run(validate_public_url(url))

        async def run_audit():
            async with httpx.AsyncClient(trust_env=False) as client:
                return await audit_single_url(client, "http://127.0.0.1:8001/admin")

        result = asyncio.run(run_audit())
        self.assertEqual(result["audit_statut"], "URL_REFUSEE")

    def test_ssrf_redirect_to_private_and_content_controls(self) -> None:
        def redirect_handler(request):
            return httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})

        async def run(handler, url="http://8.8.8.8/"):
            transport = httpx.MockTransport(handler)
            async with httpx.AsyncClient(transport=transport, trust_env=False) as client:
                return await audit_single_url(client, url)

        self.assertEqual(asyncio.run(run(redirect_handler))["audit_statut"], "URL_REFUSEE")

        def pdf_handler(request):
            return httpx.Response(200, content=b"%PDF-1.4", headers={"content-type": "application/pdf"})

        self.assertEqual(asyncio.run(run(pdf_handler))["audit_statut"], "TYPE_NON_SUPPORTE")

        big = b"<html><head><title>x</title></head><body>" + b"a" * (3 * 1024 * 1024) + b"</body></html>"

        def big_handler(request):
            return httpx.Response(200, content=big, headers={"content-type": "text/html"})

        result = asyncio.run(run(big_handler))
        self.assertEqual(result["audit_statut"], "OK")
        self.assertLessEqual(result["size_kb"], 2048)

    def test_email_locked_idempotent_and_generic_smtp_error(self) -> None:
        pid = insert_prospect(nom="Mail Verrouillé", email="contact@exemple.fr")
        FakeSMTP.sent = 0
        FakeSMTP.fail = False
        with patch.object(main, "SMTP_EMAIL", "moi@exemple.fr"), \
                patch.object(main, "SMTP_APP_PASSWORD", "app-password"), \
                patch.object(main.smtplib, "SMTP_SSL", FakeSMTP):
            # Destinataire différent de la fiche : refusé, rien n'est envoyé
            resp = self.client.post(f"/api/prospects/{pid}/send-email", json={
                "to_email": "victime@exemple.fr", "subject": "s", "body": "b"})
            self.assertEqual(resp.status_code, 403)
            self.assertEqual(FakeSMTP.sent, 0)
            # Envoi légitime puis double-clic avec la même clé d'idempotence
            payload = {"to_email": "Contact@Exemple.fr", "subject": "s", "body": "b",
                       "idempotency_key": "test-key-1"}
            resp = self.client.post(f"/api/prospects/{pid}/send-email", json=payload)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["status"], "sent")
            resp = self.client.post(f"/api/prospects/{pid}/send-email", json=payload)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["status"], "already_sent")
            self.assertEqual(FakeSMTP.sent, 1)
            # Erreur SMTP : message générique, pas de détail interne
            FakeSMTP.fail = True
            resp = self.client.post(f"/api/prospects/{pid}/send-email", json={
                "to_email": "contact@exemple.fr", "subject": "s2", "body": "b2",
                "idempotency_key": "test-key-2"})
            self.assertEqual(resp.status_code, 502)
            self.assertNotIn("secret-app-password", resp.text)
            FakeSMTP.fail = False

    def test_emails_sent_today_paris_day(self) -> None:
        pid = insert_prospect(nom="Quota Paris")
        conn = database.get_connection()
        before = main.emails_sent_today(conn)
        conn.execute(
            "INSERT INTO contacts_log (prospect_id, date, canal, message, resultat) VALUES (?, ?, 'email', '', '')",
            (pid, datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        conn.commit()
        after = main.emails_sent_today(conn)
        conn.close()
        self.assertEqual(after, before + 1)
        self.assertRegex(main.paris_today(), r"^\d{4}-\d{2}-\d{2}$")

    def test_radar_token_required_on_mutating_routes(self) -> None:
        pid = insert_prospect(nom="Jeton Local")
        with patch.object(main, "RADAR_TOKEN", "jeton-secret"):
            resp = self.client.post(f"/api/prospects/{pid}/contacts",
                                    json={"canal": "tel", "message": "", "resultat": ""})
            self.assertEqual(resp.status_code, 401)
            resp = self.client.post(f"/api/prospects/{pid}/contacts",
                                    json={"canal": "tel", "message": "", "resultat": ""},
                                    headers={"X-Radar-Token": "jeton-secret"})
            self.assertEqual(resp.status_code, 200)
            # Les lectures restent libres
            self.assertEqual(self.client.get("/api/stats").status_code, 200)


if __name__ == "__main__":
    unittest.main()
