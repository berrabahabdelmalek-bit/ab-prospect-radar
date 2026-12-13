# Politique de sécurité

## Signaler une vulnérabilité

Si vous découvrez une faille de sécurité (SSRF dans l'auditeur web, injection SQL, XSS dans le tableau de bord), **n'ouvrez pas d'issue publique**.

Utilisez la fonction **Private Vulnerability Reporting** de GitHub (onglet *Security → Advisories → Report a vulnerability*) ou contactez le mainteneur via son profil GitHub.

## Bonnes pratiques

- Exécutez toujours le serveur sur `127.0.0.1` en local (pas d'exposition directe sur Internet sans authentification).
- Utilisez un mot de passe d'application dédié dans `.env` pour le SMTP, et ne partagez jamais `.env` ni `data/prospects.db`.
- Définissez `RADAR_TOKEN` dans `.env` si le port doit être atteint depuis une autre machine : les routes mutantes exigeront alors l'en-tête `X-Radar-Token`. Sans jeton, restez strictement en `127.0.0.1`.
- L'auditeur web refuse les URL pointant vers des adresses IP privées/loopback/réservées (contrôle après résolution DNS et à chaque redirection), plafonne la réponse à 2 Mo et n'accepte que du HTML. Limite résiduelle : un DNS malveillant peut changer sa réponse entre le contrôle et la connexion (rebinding) ; l'épinglage d'IP casserait TLS/SNI.
- L'envoi d'e-mail est verrouillé sur l'adresse de la fiche prospect, avec clé d'idempotence anti double-envoi et quota journalier en heure Europe/Paris.
