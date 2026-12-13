# AB Prospect Radar

[![CI](https://github.com/berrabahabdelmalek-bit/ab-prospect-radar/actions/workflows/ci.yml/badge.svg)](https://github.com/berrabahabdelmalek-bit/ab-prospect-radar/actions/workflows/ci.yml)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)
[![Release](https://img.shields.io/github/v/release/berrabahabdelmalek-bit/ab-prospect-radar)](https://github.com/berrabahabdelmalek-bit/ab-prospect-radar/releases)

> **Language:** English | [Français](README.md)

A local **geolocated B2B prospecting tool** for web agencies, freelancers, and SEO consultants.

It combines French public company registry data (**API Recherche d'Entreprises / SIRENE**) and **OpenStreetMap (Overpass)**, runs an **automated technical web audit** on discovered websites, computes an opportunity score, and provides an interactive **Map + Table + Kanban + PNG Mockup Generator + Template-based Outreach** dashboard.

![Kanban view with demo data](docs/preview_kanban.png)

---

## Features

- **Multi-source collection:**
  - Official `recherche-entreprises.api.gouv.fr` API (micro-businesses/trades filtered by NAF code within a configurable radius).
  - Overpass API (OpenStreetMap) with fuzzy matching (`rapidfuzz`) on name, postal code, and haversine distance.
- **Automated Web Audit:** checks HTTPS, mobile viewport meta tag, response latency, `<title>`, `<meta name="description">`, and copyright year.
- **Scoring & Tagging:** `SANS_SITE_VERIFIE`, `SANS_SITE_PROBABLE`, `SITE_A_AMELIORER`, `SITE_INJOIGNABLE`, `NOUVELLE_CREATION`.
- **Interactive UI & Exports:** Leaflet map with marker clustering, sortable table, drag-and-drop Kanban, CSV and JSON exports (`/api/export/csv`, `/api/export/json`), Pillow PNG mockup generator, and zero-LLM outreach scripts.

---

## Quick Start

```bash
git clone https://github.com/berrabahabdelmalek-bit/ab-prospect-radar.git
cd ab-prospect-radar
pip install -r requirements.txt
cp .env.example .env

# Optional: load 6 fictional demo records to preview the UI immediately
python -m backend.seed_demo

uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

Open `http://127.0.0.1:8001`.

### Main Endpoints

- `POST /api/scan/sirene` — Run SIRENE scan on configured coordinates/radius
- `POST /api/scan/overpass` — Run OpenStreetMap Overpass scan & merge with SIRENE
- `POST /api/audit?limit=50` — Audit detected websites
- `GET /api/prospects` — Filterable prospect list
- `GET /api/export/csv` — Full CSV export
- `GET /api/export/json` — Filterable JSON export

---

## Tests

```bash
python -m unittest discover -s tests -v
```

---

## Data Compliance

This tool queries public open registries (SIRENE / OpenStreetMap). If you use the optional SMTP outreach features, ensure compliance with applicable B2B prospecting and privacy laws (GDPR, opt-out notice). Never commit `.env` or `data/prospects.db`.

## License

[MIT](LICENSE)

---

## AB Solutions projects

- [AB Prospect Radar](https://github.com/berrabahabdelmalek-bit/ab-prospect-radar) — local prospecting with SIRENE + OpenStreetMap (this repository)
- [AB Motion Studio](https://github.com/berrabahabdelmalek-bit/ab-motion-studio) — code-driven short video creation
- [AB Solutions Templates](https://github.com/berrabahabdelmalek-bit/ab-solutions-templates) — showcase website templates for tradespeople and small businesses
- Website: [absolutionsweb.fr](https://absolutionsweb.fr)
