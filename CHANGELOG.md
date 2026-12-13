# Changelog

Toutes les modifications notables de ce projet sont documentées ici.
Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versionnage [SemVer](https://semver.org/lang/fr/).

## [Non publié]

### Ajouté
- Boutons d'interface « Scanner OSM », « Auditer les sites » et « Compléter villes » (géocodage inverse), avec retour de progression et d'erreur dans l'interface.
- Badges CI / licence / Python / release et liens croisés vers les autres projets AB Solutions et absolutionsweb.fr dans les README.

### Corrigé
- Les exports CSV et JSON reprennent désormais les filtres courants de l'interface (distance, tag, statut, téléphone, e-mail) au lieu d'exporter systématiquement toute la base.

### Sécurité
- Neutralisation de l'injection de formule CSV : les cellules commençant par `=`, `+`, `-` ou `@` sont préfixées d'une apostrophe.

## [0.2.0]

- Version publiée sur GitHub (voir les releases du dépôt).
