# AB Prospect Radar

[![CI](https://github.com/berrabahabdelmalek-bit/ab-prospect-radar/actions/workflows/ci.yml/badge.svg)](https://github.com/berrabahabdelmalek-bit/ab-prospect-radar/actions/workflows/ci.yml)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)
[![Release](https://img.shields.io/github/v/release/berrabahabdelmalek-bit/ab-prospect-radar)](https://github.com/berrabahabdelmalek-bit/ab-prospect-radar/releases)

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

> ⚠️ **Ne pas exposer ce serveur sur Internet ni sur un réseau non maîtrisé.**
> L'outil est conçu pour un usage local (`127.0.0.1`) : sans protection, quiconque
> atteint le port peut consulter, modifier et exporter vos prospects et déclencher
> des scans, audits et envois d'e-mails. Si vous devez y accéder depuis une autre
> machine de confiance, définissez un jeton local dans `.env` (`RADAR_TOKEN=...`) :
> il sera alors exigé (en-tête `X-Radar-Token`, demandé une fois par l'interface)
> sur toutes les routes mutantes. L'envoi d'e-mail reste dans tous les cas verrouillé
> sur l'adresse enregistrée sur la fiche prospect.

### Docker (optionnel)

```bash
docker build -t ab-prospect-radar .
docker run --rm -p 127.0.0.1:8001:8001 -v "$PWD/data:/app/data" --env-file .env ab-prospect-radar
```

Le port n'est publié que sur `127.0.0.1` de l'hôte : gardez cette forme, ne publiez pas `8001:8001` sans jeton ni reverse-proxy authentifié.

### Endpoints principaux

- `POST /api/scan/sirene` — Lance la collecte SIRENE sur la zone configurée
- `POST /api/scan/overpass` — Lance la collecte OpenStreetMap et fusionne avec SIRENE
- `POST /api/audit?limit=50` — Audite les sites web détectés
- `GET /api/prospects` — Liste filtrable des prospects
- `GET /api/export/csv` — Export CSV filtrable (mêmes paramètres que `/api/prospects`, cellules neutralisées contre l'injection de formule)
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

---

## Projets AB Solutions

- [AB Prospect Radar](https://github.com/berrabahabdelmalek-bit/ab-prospect-radar) — prospection locale SIRENE + OpenStreetMap (ce dépôt)
- [AB Motion Studio](https://github.com/berrabahabdelmalek-bit/ab-motion-studio) — création de vidéos courtes par code
- [AB Solutions Templates](https://github.com/berrabahabdelmalek-bit/ab-solutions-templates) — templates de sites vitrines pour artisans et TPE
- Site : [absolutionsweb.fr](https://absolutionsweb.fr)
