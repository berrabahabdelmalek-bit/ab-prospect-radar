# Contribuer à AB Prospect Radar

Les contributions (nouveaux connecteurs de données publiques, règles d'audit web, améliorations UI ou tests) sont les bienvenues.

## Workflow recommandé

1. Forkez le dépôt et créez une branche dédiée (`feat/mon-ajout` ou `fix/mon-correctif`).
2. Installez les dépendances :
   ```bash
   pip install -r requirements.txt
   ```
3. Lancez les tests unitaires hors-ligne :
   ```bash
   python -m unittest discover -s tests -v
   ```
4. Ne commitez jamais de fichier `.env`, de base `data/prospects.db` ni de données réelles de prospects.
