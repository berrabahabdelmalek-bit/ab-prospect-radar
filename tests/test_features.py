"""Tests des fonctionnalités vague 3 : recherche, relances, import, sauvegarde, doublons, modèle, historique."""

from __future__ import annotations

import asyncio
import io
import itertools
import os
import tempfile
import unittest
from pathlib import Path

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("COMPANY_NAME", "Agence Test")

from fastapi.testclient import TestClient  # noqa: E402

from backend import config, database, main  # noqa: E402
from backend.web_auditor import audit_prospects  # noqa: E402

_counter = itertools.count(1)


def insert(nom="Entreprise", ville="Lyon", statut="A_CONTACTER", relance=None,
           email=None, telephone=None, site_web=None):
    n = next(_counter)
    conn = database.get_connection()
    pid = database.upsert_prospect(conn, {
        "siret": f"200000000000{n:02d}",
        "source": "sirene",
        "nom": nom,
        "nom_normalise": nom.lower(),
        "ville": ville,
        "lat": 45.7640,
        "lon": 4.8357,
        "distance_km": 1.0,
        "email": email,
        "telephone": telephone,
        "site_web": site_web,
    })
    conn.execute(
        "UPDATE prospects SET statut_kanban = ?, date_relance = ? WHERE id = ?",
        (statut, relance, pid),
    )
    conn.commit()
    conn.close()
    return pid


class TestFeatures(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        database.DB_PATH = Path(_TMP.name) / "test_features.db"
        config.DB_PATH = database.DB_PATH
        database.init_db()
        cls.client = TestClient(main.app)

    def test_search_text(self) -> None:
        insert(nom="Plomberie RechercheUnique", ville="Villeurbanne")
        insert(nom="Autre Entreprise", ville="Lyon")
        resp = self.client.get("/api/prospects?q=RechercheUnique")
        self.assertEqual(resp.status_code, 200)
        noms = [p["nom"] for p in resp.json()]
        self.assertIn("Plomberie RechercheUnique", noms)
        self.assertNotIn("Autre Entreprise", noms)
        resp = self.client.get("/api/export/csv?q=RechercheUnique")
        self.assertIn("RechercheUnique", resp.text)
        self.assertNotIn("Autre Entreprise", resp.text)

    def test_relances_dues(self) -> None:
        today = main.paris_today()
        insert(nom="Relance Due", statut="CONTACTE", relance=today)
        insert(nom="Relance Future", statut="CONTACTE", relance="2999-01-01")
        insert(nom="Relance Close", statut="GAGNE", relance=today)
        resp = self.client.get("/api/relances")
        noms = [p["nom"] for p in resp.json()]
        self.assertIn("Relance Due", noms)
        self.assertNotIn("Relance Future", noms)
        self.assertNotIn("Relance Close", noms)
        stats = self.client.get("/api/stats").json()
        self.assertGreaterEqual(stats["relances_dues"], 1)
        resp = self.client.get("/api/prospects?relances_dues=true")
        self.assertIn("Relance Due", [p["nom"] for p in resp.json()])

    def test_import_csv_with_validation(self) -> None:
        csv_text = (
            "nom;ville;telephone;email;site_web\n"
            "Importée SARL;Lyon;0601020304;contact@importee.fr;importee.fr\n"
            ";Lyon;;; \n"
            "Mail Invalide;Lyon;;pas-un-mail;\n"
        )
        resp = self.client.post(
            "/api/import/csv",
            files={"file": ("prospects.csv", io.BytesIO(csv_text.encode("utf-8")), "text/csv")},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["imported"], 1)
        self.assertEqual(len(data["errors"]), 2)
        found = self.client.get("/api/prospects?q=Importée").json()
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["email"], "contact@importee.fr")
        # Réimport du même fichier : mise à jour, pas de doublon
        resp = self.client.post(
            "/api/import/csv",
            files={"file": ("prospects.csv", io.BytesIO(csv_text.encode("utf-8")), "text/csv")},
        )
        self.assertEqual(resp.json()["imported"], 1)
        self.assertEqual(len(self.client.get("/api/prospects?q=Importée").json()), 1)
        # CSV sans colonne nom : refusé
        resp = self.client.post(
            "/api/import/csv",
            files={"file": ("x.csv", io.BytesIO(b"ville\nLyon\n"), "text/csv")},
        )
        self.assertEqual(resp.status_code, 400)

    def test_backup_and_restore_with_guards(self) -> None:
        insert(nom="Avant Sauvegarde")
        resp = self.client.get("/api/backup")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.content.startswith(b"SQLite format 3\x00"))
        backup = resp.content
        insert(nom="Après Sauvegarde")
        self.assertEqual(len(self.client.get("/api/prospects?q=Après Sauvegarde").json()), 1)
        # Fichier non SQLite refusé
        resp = self.client.post(
            "/api/restore",
            files={"file": ("x.db", io.BytesIO(b"pas une base"), "application/octet-stream")},
        )
        self.assertEqual(resp.status_code, 400)
        # Restauration valide : l'ajout postérieur disparaît, copie de sécurité créée
        resp = self.client.post(
            "/api/restore",
            files={"file": ("backup.db", io.BytesIO(backup), "application/octet-stream")},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "restored")
        self.assertTrue(resp.json()["safety_backup"].startswith("backup-before-restore-"))
        self.assertEqual(len(self.client.get("/api/prospects?q=Après Sauvegarde").json()), 0)
        self.assertEqual(len(self.client.get("/api/prospects?q=Avant Sauvegarde").json()), 1)

    def test_duplicates_detection(self) -> None:
        insert(nom="Doublon Même Nom", ville="Bron", telephone="0611111111")
        insert(nom="Doublon Même Nom", ville="Bron", telephone="0622222222")
        insert(nom="Unique Sans Doublon", ville="Bron", telephone="0633333333")
        groups = self.client.get("/api/duplicates").json()
        noms = [[p["nom"] for p in g["prospects"]] for g in groups]
        self.assertTrue(any(n.count("Doublon Même Nom") == 2 for n in noms))
        self.assertFalse(any("Unique Sans Doublon" in n for n in noms))

    def test_email_template_editable(self) -> None:
        pid = insert(nom="Modèle Perso SARL", ville="Caluire", email="a@b.fr")
        resp = self.client.put("/api/settings/email-template", json={
            "subject": "Bonjour {nom} à {ville}",
            "body": "{salut}, message personnalisé pour {nom} par {company}.",
        })
        self.assertEqual(resp.status_code, 200)
        outreach = self.client.get(f"/api/prospects/{pid}/outreach").json()
        self.assertEqual(outreach["tag_utilise"], "MODELE_PERSO")
        self.assertEqual(outreach["email_subject"], "Bonjour Modèle Perso SARL à Caluire")
        self.assertIn("message personnalisé pour Modèle Perso SARL", outreach["email_body"])
        self.assertIn("STOP", outreach["email_body"])  # mention d'opposition ajoutée
        # Corps vide refusé, puis réinitialisation
        self.assertEqual(self.client.put(
            "/api/settings/email-template", json={"subject": "", "body": "  "}).status_code, 400)
        self.assertEqual(self.client.delete("/api/settings/email-template").status_code, 200)
        outreach = self.client.get(f"/api/prospects/{pid}/outreach").json()
        self.assertNotEqual(outreach["tag_utilise"], "MODELE_PERSO")

    def test_audit_history_recorded(self) -> None:
        pid = insert(nom="Historique Audit", site_web="http://127.0.0.1:9/interne")
        conn = database.get_connection()
        conn.execute("UPDATE prospects SET site_web = NULL WHERE id != ?", (pid,))
        conn.commit()
        conn.close()
        results = asyncio.run(audit_prospects(limit=50, force=True))
        self.assertTrue(any(r["id"] == pid for r in results))
        history = self.client.get(f"/api/prospects/{pid}/audit-history").json()
        self.assertGreaterEqual(len(history), 1)
        self.assertEqual(history[-1]["statut"], "URL_REFUSEE")


if __name__ == "__main__":
    unittest.main()
