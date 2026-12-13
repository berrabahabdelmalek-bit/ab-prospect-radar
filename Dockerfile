# AB Prospect Radar — image locale.
# Le serveur écoute sur 0.0.0.0 DANS le conteneur ; publiez le port uniquement sur
# la boucle locale de l'hôte, par exemple :
#   docker build -t ab-prospect-radar .
#   docker run --rm -p 127.0.0.1:8001:8001 -v "$PWD/data:/app/data" --env-file .env ab-prospect-radar
# N'exposez jamais ce port sur Internet sans RADAR_TOKEN et un reverse-proxy authentifié.
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ backend/
COPY frontend/ frontend/

RUN mkdir -p data logs
EXPOSE 8001
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8001"]
