"""Tests unitaires hors-ligne pour AB Prospect Radar."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("COMPANY_NAME", "Agence Test")
os.environ.setdefault("COMPANY_CITY", "Lyon")
os.environ.setdefault("COMPANY_WEBSITE", "https://exemple.fr")
os.environ.setdefault("COMPANY_EMAIL", "contact@exemple.fr")

from fastapi.testclient import TestClient  # noqa: E402

from backend import config, database, main, seed_demo  # noqa: E402
from backend.human_outreach import generate_outreach  # noqa: E402
from backend.mockup_generator import generate_mockup_png  # noqa: E402
from backend.prospect_scanner import clean_website, haversine_km, normalize_name  # noqa: E402


class TestProspectRadar(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        database.DB_PATH = Path(_TMP.name) / "test_prospects.db"
        config.DB_PATH = database.DB_PATH
        database.init_db()

    @classmethod
    def tearDownClass(cls) -> None:
        _TMP.cleanup()

    def test_normalize_and_haversine(self) -> None:
        self.assertEqual(normalize_name("SARL Électricité Martin & Fils"), "electricite martin fils")
        self.assertLess(haversine_km(45.7640, 4.8357, 45.7640, 4.8357), 0.001)
        self.assertGreater(haversine_km(45.7640, 4.8357, 45.8000, 4.9000), 5.0)

    def test_clean_website_filters_directories(self) -> None:
        self.assertIsNone(clean_website("https://www.facebook.com/moncommerce"))
        self.assertIsNone(clean_website("https://www.pagesjaunes.fr/pros/123"))
        self.assertEqual(clean_website("exemple-artisan.fr"), "https://exemple-artisan.fr")

    def test_upsert_and_outreach_and_mockup(self) -> None:
        conn = database.get_connection()
        pid = database.upsert_prospect(
            conn,
            {
                "siret": "00000000000001",
                "source": "sirene",
                "nom": "Menuiserie Exemple",
                "nom_normalise": "menuiserie exemple",
                "secteur": "Menuiserie",
                "ville": "Lyon",
                "lat": 45.7640,
                "lon": 4.8357,
                "distance_km": 1.2,
            },
        )
        row = dict(conn.execute("SELECT * FROM prospects WHERE id = ?", (pid,)).fetchone())
        conn.close()

        msg = generate_outreach(row, variant_idx=0)
        self.assertIn("Menuiserie Exemple", msg["email_subject"])
        self.assertIn("Agence Test", msg["email_body"])

        png_bytes, filename = generate_mockup_png(row)
        self.assertTrue(png_bytes.startswith(b"\x89PNG"))
        self.assertTrue(filename.endswith(".png"))

    def test_seed_demo_and_api_routes(self) -> None:
        inserted = seed_demo.seed()
        self.assertEqual(inserted, 6)
        client = TestClient(main.app)
        stats = client.get("/api/stats")
        self.assertEqual(stats.status_code, 200)
        self.assertGreaterEqual(stats.json()["total"], 6)
        prospects = client.get("/api/prospects")
        self.assertEqual(prospects.status_code, 200)
        self.assertGreaterEqual(len(prospects.json()), 6)
        csv_resp = client.get("/api/export/csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("Menuiserie du", csv_resp.text)
        json_resp = client.get("/api/export/json?statut=RDV")
        self.assertEqual(json_resp.status_code, 200)
        data = json_resp.json()
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["prospects"][0]["statut_kanban"], "RDV")

    def test_config_and_custom_naf_scan(self) -> None:
        client = TestClient(main.app)
        cfg = client.get("/api/config")
        self.assertEqual(cfg.status_code, 200)
        body = cfg.json()
        self.assertIn("43.22A", body["all_naf"])
        self.assertIn("center", body)

        with patch("backend.main.scan_sirene", new=AsyncMock(return_value={"fetched": 2, "inserted": 1})) as m:
            resp = client.post("/api/scan/sirene?naf_codes=43.22A, 43.21a")
            self.assertEqual(resp.status_code, 200)
            m.assert_awaited_once_with(naf_codes=["43.22A", "43.21A"], max_pages_per_naf=None)


if __name__ == "__main__":
    unittest.main()
