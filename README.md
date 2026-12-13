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
- **Interface interactive :** carte Leaflet avec clustering, vue tableau triable, Kanban glisser-déposer, recherche texte, relances dues du jour, export CSV/JSON filtré, import CSV, sauvegarde/restauration de la base, détection de doublons probables, modèle d'e-mail éditable, historique d'audit, générateur de maquette PNG Pillow et scripts d'approche (e-mail, SMS, appel).

## Pipeline

```mermaid
flowchart LR
    SIRENE[API Recherche d'Entreprises<br/>SIRENE] --> SCAN[Scan par codes NAF<br/>dans le rayon configuré]
    OSM[OpenStreetMap<br/>Overpass] --> JOINTURE[Jointure floue rapidfuzz<br/>nom + code postal + distance]
    SCAN --> DB[(SQLite locale<br/>data/prospects.db)]
    JOINTURE --> DB
    DB --> AUDIT[Audit web<br/>HTTPS, mobile, vitesse, SEO<br/>garde SSRF, cache 7 jours]
    AUDIT --> DB
    DB --> SCORE[Scoring d'opportunité<br/>+ tags]
    SCORE --> UI[Interface locale<br/>Carte / Liste / Kanban]
    UI --> APPROCHE[Messages d'approche<br/>sans LLM, modèle éditable]
    APPROCHE --> ENVOI[Envoi SMTP verrouillé<br/>sur l'e-mail du prospect<br/>quota jour Europe/Paris]
    UI --> EXPORT[Exports CSV/JSON filtrés<br/>import CSV, sauvegarde base]
```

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
- `GET /api/export/json` — Export JSON filtrable (mêmes paramètres que `/api/prospects`, dont `q` et `relances_dues`)
- `GET /api/relances` — Relances dues du jour (Europe/Paris)
- `POST /api/import/csv` — Import CSV de prospects (colonne `nom` requise, validation ligne par ligne)
- `GET /api/backup` / `POST /api/restore` — Sauvegarde et restauration de la base SQLite (validation + copie de sécurité avant restauration)
- `GET /api/duplicates` — Doublons probables (nom+ville, téléphone ou e-mail identiques)
- `GET/PUT/DELETE /api/settings/email-template` — Modèle d'e-mail personnalisé (marqueurs `{nom}`, `{ville}`, `{company}`, `{salut}`, `{signature}`, `{footer}`)
- `GET /api/prospects/{id}/audit-history` — Historique des audits et évolution du score

---

## Tests

```bash
python -m unittest discover -s tests -v
```

---

## Respect des données et conformité

Cet outil s'appuie sur des registres publics ouverts (SIRENE / OpenStreetMap). Si vous utilisez les fonctions d'envoi d'e-mails B2B, assurez-vous de respecter la réglementation applicable (RGPD, prospection B2B en rapport avec l'activité professionnelle, lien/mention d'opposition). Ne publiez jamais votre fichier `.env` ni votre base `data/prospects.db`.

### FAQ RGPD / prospection

**D'où viennent les données ?** Des registres publics ouverts : API Recherche d'Entreprises (données SIRENE) et OpenStreetMap. Aucune donnée n'est achetée ni scrapée depuis des annuaires privés.

**Puis-je envoyer un e-mail de prospection à ces entreprises ?** En B2B, la prospection par e-mail est encadrée : le message doit être en rapport avec l'activité professionnelle du destinataire, identifier clairement l'expéditeur, indiquer l'origine des coordonnées et offrir un moyen simple de s'opposer (mention « Répondez STOP » incluse par défaut dans les modèles). Vérifiez la réglementation en vigueur (RGPD, code des postes et communications électroniques, recommandations CNIL) avant tout envoi ; cet outil ne remplace pas un avis juridique.

**Comment gérer les oppositions ?** Passez la fiche en statut `NE_PAS_CONTACTER` : l'envoi SMTP sera alors refusé par le serveur. Conservez ce statut même après un nouvel import ou scan (les mises à jour ne l'écrasent pas).

**Où sont stockées les données ?** Uniquement dans la base SQLite locale `data/prospects.db`, sur votre machine. Rien n'est envoyé à un tiers, hormis les requêtes aux API publiques (SIRENE, Overpass, géocodage) et l'audit des sites web des prospects.

**Combien de temps conserver les fiches ?** Définissez votre propre durée de conservation, proportionnée à votre prospection, et purgez régulièrement les fiches sans suite (export puis suppression de la base, ou restauration d'une sauvegarde épurée).

**L'outil envoie-t-il des e-mails tout seul ?** Non : chaque envoi est déclenché manuellement depuis la fiche, après confirmation, vers la seule adresse enregistrée sur la fiche, dans la limite du quota quotidien configuré.

## Licence

[MIT](LICENSE)

---

## Projets AB Solutions

- [AB Prospect Radar](https://github.com/berrabahabdelmalek-bit/ab-prospect-radar) — prospection locale SIRENE + OpenStreetMap (ce dépôt)
- [AB Motion Studio](https://github.com/berrabahabdelmalek-bit/ab-motion-studio) — création de vidéos courtes par code
- [AB Solutions Templates](https://github.com/berrabahabdelmalek-bit/ab-solutions-templates) — templates de sites vitrines pour artisans et TPE
- Site : [absolutionsweb.fr](https://absolutionsweb.fr)
