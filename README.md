# AB Prospect Radar

> **Langue :** Français | [English](README.en.md)

Outil local de **prospection commerciale B2B géolocalisée** pour freelances, agences web et consultants SEO.

Il croise les données publiques françaises (**API Recherche d'Entreprises / SIRENE**) et **OpenStreetMap (Overpass)**, réalise un **audit technique automatisé** des sites web trouvés, calcule un score d'opportunité et propose un tableau de bord **Carte + Liste + Kanban + Générateur de maquette PNG + Messages d'approche sans LLM**.

![Vue Kanban avec données de démonstration](docs/preview_kanban.png)

---

## Fonctionnalités

- **Collecte multi-sources :**
  - API officielle `recherche-entreprises.api.gouv.fr` (filtrage TPE/artisans par codes NAF dans un rayon configurable).
  - Overpass API (OpenStreetMap) avec jointure floue (`rapidfuzz`) par nom, code postal et distance haversine.
- **Audit Web automatisé :** vérification HTTPS, balise viewport mobile, temps de réponse, `<title>`, `<meta name="description">` et année de copyright.
- **Scoring & Tagging :** `SANS_SITE_VERIFIE`, `SANS_SITE_PROBABLE`, `SITE_A_AMELIORER`, `SITE_INJOIGNABLE`, `NOUVELLE_CREATION`.
- **Interface interactive :** carte Leaflet avec clustering, vue tableau triable, Kanban glisser-déposer, export CSV, générateur de maquette PNG Pillow et scripts d'approche (e-mail, SMS, appel).

---

## Installation & Lancement

```bash
pip install -r requirements.txt
cp .env.example .env
# Optionnel : charger 6 fiches fictives de démonstration pour tester l'interface immédiatement
python -m backend.seed_demo
# Éditez .env pour définir votre ville (CENTER_LAT / CENTER_LON), vos coordonnées et votre SMTP
uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

Ouvrez ensuite `http://127.0.0.1:8001`.

### Endpoints principaux

- `POST /api/scan/sirene` — Lance la collecte SIRENE sur la zone configurée
- `POST /api/scan/overpass` — Lance la collecte OpenStreetMap et fusionne avec SIRENE
- `POST /api/audit?limit=50` — Audite les sites web détectés
- `GET /api/prospects` — Liste filtrable des prospects
- `GET /api/export/csv` — Export CSV complet
- `GET /api/export/json` — Export JSON filtrable (mêmes paramètres que `/api/prospects`)

---

## Tests

```bash
python -m unittest discover -s tests -v
```

---

## Respect des données et conformité

Cet outil s'appuie sur des registres publics ouverts (SIRENE / OpenStreetMap). Si vous utilisez les fonctions d'envoi d'e-mails B2B, assurez-vous de respecter la réglementation applicable (RGPD, prospection B2B en rapport avec l'activité professionnelle, lien/mention d'opposition). Ne publiez jamais votre fichier `.env` ni votre base `data/prospects.db`.

## Licence

[MIT](LICENSE)
