# Politique de sécurité

## Signaler une vulnérabilité

Si vous découvrez une faille de sécurité (SSRF dans l'auditeur web, injection SQL, XSS dans le tableau de bord), **n'ouvrez pas d'issue publique**.

Utilisez la fonction **Private Vulnerability Reporting** de GitHub (onglet *Security → Advisories → Report a vulnerability*) ou contactez le mainteneur via son profil GitHub.

## Bonnes pratiques

- Exécutez toujours le serveur sur `127.0.0.1` en local (pas d'exposition directe sur Internet sans authentification).
- Utilisez un mot de passe d'application dédié dans `.env` pour le SMTP, et ne partagez jamais `.env` ni `data/prospects.db`.
