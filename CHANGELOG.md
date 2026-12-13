# Changelog

Toutes les modifications notables de ce projet sont documentées ici.
Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versionnage [SemVer](https://semver.org/lang/fr/).

## [Non publié]

### Ajouté
- Recherche texte (interface et API, paramètre `q`), relances dues du jour (compteur, filtre et endpoint `/api/relances`).
- Import CSV de prospects avec validation ligne par ligne et déduplication par SIRET ou nom+ville.
- Sauvegarde et restauration de la base SQLite depuis l'interface, avec validation du fichier et copie de sécurité automatique avant restauration.
- Historique d'audit par prospect (table dédiée, évolution du score affichée dans la fiche).
- Modèle d'e-mail éditable dans l'interface (stocké localement, marqueurs `{nom}`, `{ville}`, `{company}`, `{salut}`, `{signature}`, `{footer}`).
- Vue des doublons probables (nom+ville, téléphone ou e-mail identiques), sans fusion automatique.
- Schéma du pipeline et FAQ RGPD/prospection dans le README.
- Boutons d'interface « Scanner OSM », « Auditer les sites » et « Compléter villes » (géocodage inverse), avec retour de progression et d'erreur dans l'interface.
- Badges CI / licence / Python / release et liens croisés vers les autres projets AB Solutions et absolutionsweb.fr dans les README.

### Corrigé
- Compteur Kanban réel avec mention « +N masqués » au-delà de 30 cartes par colonne ; paramètre `limit` de l'API borné (1 à 2000).
- Démarrage FastAPI via `lifespan` (fin de `on_event` déprécié), version API alignée sur 0.2.0, dépendance `beautifulsoup4` inutilisée retirée.
- Dockerfile (python slim, port publié sur 127.0.0.1 documenté) et CI renforcée (permissions minimales, cache pip, matrice Python, ruff, pytest).
- Les exports CSV et JSON reprennent désormais les filtres courants de l'interface (distance, tag, statut, téléphone, e-mail) au lieu d'exporter systématiquement toute la base.

### Sécurité
- Échappement HTML systématique dans l'interface (fonction `escapeHtml`), suppression des `onclick` sérialisant l'objet prospect au profit d'`addEventListener` + `data-id` (XSS stocké).
- Garde SSRF de l'auditeur web : refus des IP privées/loopback/réservées après résolution DNS et à chaque redirection, réponse plafonnée à 2 Mo, types HTML uniquement, timeout conservé.
- Envoi d'e-mail verrouillé sur l'adresse de la fiche prospect, clé d'idempotence anti double-envoi, quota journalier en heure Europe/Paris, erreurs SMTP génériques côté client.
- Jeton local optionnel `RADAR_TOKEN` exigé sur les routes mutantes s'il est défini ; avertissement « ne pas exposer » dans le README.
- CDN Leaflet/markercluster épinglés avec intégrité SRI ; Tailwind Play épinglé en 3.4.17 (outil local).
- Neutralisation de l'injection de formule CSV : les cellules commençant par `=`, `+`, `-` ou `@` sont préfixées d'une apostrophe.

## [0.2.0]

- Version publiée sur GitHub (voir les releases du dépôt).
