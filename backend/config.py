"""Configuration centrale de AB_Prospect_Radar."""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Identité & SMTP (personnalisable via .env)
COMPANY_NAME = os.getenv("COMPANY_NAME", os.getenv("SENDER_NAME", "Mon Agence Web"))
COMPANY_CITY = os.getenv("COMPANY_CITY", "Lyon")
COMPANY_TAGLINE = os.getenv(
    "COMPANY_TAGLINE",
    "Création de sites web • Référencement local SEO & GEO (Google, Maps & IA)",
)
COMPANY_PHONE = os.getenv("COMPANY_PHONE", os.getenv("CONTACT_PHONE", ""))
COMPANY_EMAIL = os.getenv("COMPANY_EMAIL", os.getenv("REPLY_TO_EMAIL", "contact@exemple.fr"))
COMPANY_WEBSITE = os.getenv("COMPANY_WEBSITE", "https://exemple.fr")
COMPANY_ZONE = os.getenv("COMPANY_ZONE", f"{COMPANY_CITY} — Rayon 30 km")
COMPANY_SIREN = os.getenv("COMPANY_SIREN", "")

SENDER_NAME = COMPANY_NAME
CONTACT_EMAIL = COMPANY_EMAIL
CONTACT_PHONE = COMPANY_PHONE
CONTACT_ZONE = COMPANY_ZONE
SMTP_EMAIL = os.getenv("SMTP_EMAIL", "")
SMTP_APP_PASSWORD = os.getenv("SMTP_APP_PASSWORD", "")
REPLY_TO_EMAIL = os.getenv("REPLY_TO_EMAIL", COMPANY_EMAIL)
MAX_DAILY_EMAILS = int(os.getenv("MAX_DAILY_EMAILS", "20"))
# Jeton local optionnel : si défini, il est exigé (en-tête X-Radar-Token) sur toutes les routes mutantes.
RADAR_TOKEN = os.getenv("RADAR_TOKEN", "")
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"
DB_PATH = DATA_DIR / "prospects.db"
ERROR_LOG_PATH = LOGS_DIR / "errors.log"
REQUEST_LOG_PATH = LOGS_DIR / "requests.log"

DATA_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)

# Centre géographique configurable (par défaut : Lyon)
CENTER_LAT = float(os.getenv("CENTER_LAT", "45.7640"))
CENTER_LON = float(os.getenv("CENTER_LON", "4.8357"))
RADIUS_KM = float(os.getenv("RADIUS_KM", "30.0"))

# API Recherche d'Entreprises (endpoint géographique validé)
SIRENE_API_URL = "https://recherche-entreprises.api.gouv.fr/near_point"
SIRENE_PER_PAGE = 25  # Plafond réel validé (26 -> HTTP 400)
SIRENE_MAX_RESULTS = 10000  # Plafond réel validé : page * per_page <= 10000
SIRENE_DELAY_SEC = 0.25  # Délai entre requêtes pour éviter HTTP 429

# Codes NAF principaux (artisans & commerces locaux)
NAF_CODES_PRIMARY = {
    "43.22A": "Plomberie / Chauffage",
    "43.21A": "Électricité",
    "43.32A": "Menuiserie bois/PVC",
    "43.99C": "Maçonnerie générale",
    "81.30Z": "Paysagiste / Espaces verts",
    "96.02A": "Coiffure",
    "56.10A": "Restauration traditionnelle",
    "56.10C": "Restauration rapide",
    "45.20A": "Entretien / Réparation auto",
}

# Codes NAF extensibles (activables à la demande)
NAF_CODES_EXTENDED = {
    "43.31Z": "Plâtrerie / Peinture",
    "43.34Z": "Peinture et vitrerie",
    "43.91B": "Couverture",
    "96.04Z": "Entretien corporel",
}

ALL_NAF_CODES = {**NAF_CODES_PRIMARY, **NAF_CODES_EXTENDED}

# Miroirs Overpass API (OpenStreetMap)
OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
OVERPASS_TIMEOUT_SEC = 60

# Sous-cercles Overpass (10 km) calculés dynamiquement autour de CENTER_LAT/LON
_SUB_OFFSETS = [
    ("Centre", 0.0, 0.0),
    ("Nord", 0.14, 0.0),
    ("Sud", -0.14, 0.0),
    ("Est", 0.0, 0.18),
    ("Ouest", 0.0, -0.18),
]
OVERPASS_SUBCIRCLES = [
    (label, round(CENTER_LAT + dlat, 4), round(CENTER_LON + dlon, 4), min(int(RADIUS_KM * 1000), 10000))
    for label, dlat, dlon in _SUB_OFFSETS
]

# Tranches d'effectif autorisées (TPE / Artisans : 0 à 19 salariés)
TPE_TRANCHES = {None, "", "NN", "00", "01", "02", "03", "11"}

# Catégories Overpass découpées pour éviter les timeouts
OVERPASS_CATEGORIES = [
    ("craft", '["craft"]'),
    ("shop", '["shop"]'),
    ("amenity_food", '["amenity"~"restaurant|cafe|fast_food|bakery|bar"]'),
    ("amenity_services", '["amenity"~"hairdresser|beauty|car_repair|veterinary|dentist"]'),
]

# Seuils de jointure SIRENE <-> OSM
MATCH_AUTO_MERGE_SCORE = 85.0
MATCH_CONFIRM_SCORE = 60.0
MATCH_MAX_DISTANCE_M = 150.0

# Domaines exclus (pas considérés comme un vrai site web)
EXCLUDED_SITE_DOMAINS = {
    "facebook.com",
    "fb.com",
    "instagram.com",
    "pagesjaunes.fr",
    "linkedin.com",
    "tiktok.com",
    "google.com",
    "goo.gl",
    "maps.google.com",
    "doctolib.fr",
    "ubereats.com",
    "deliveroo.fr",
    "tripadvisor.fr",
    "tripadvisor.com",
    "just-eat.fr",
    "planity.com",
    "treatwell.fr",
    "leboncoin.fr",
    "societe.com",
    "pappers.fr",
    "verif.com",
    "twitter.com",
    "x.com",
    "youtube.com",
}

# Audit Web
AUDIT_TIMEOUT_SEC = 8.0
AUDIT_CONCURRENCY = 10
AUDIT_CACHE_DAYS = 7
AUDIT_WEIGHTS = {
    "https": 25,
    "viewport": 25,
    "speed": 20,
    "title": 10,
    "meta_description": 10,
    "copyright": 10,
}
AUDIT_SCORE_THRESHOLD = 60

# Nouvelle création < 60 jours
NEW_CREATION_DAYS = 60

# Statuts Kanban
KANBAN_STATUSES = [
    "A_CONTACTER",
    "CONTACTE",
    "RELANCE",
    "RDV",
    "GAGNE",
    "PERDU",
    "NE_PAS_CONTACTER",
]
