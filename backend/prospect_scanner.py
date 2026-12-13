"""Scanner SIRENE (API Recherche d'Entreprises) + OSM (Overpass) avec jointure floue."""

import asyncio
import logging
import math
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
from rapidfuzz import fuzz

from backend.config import (
    ALL_NAF_CODES,
    CENTER_LAT,
    CENTER_LON,
    ERROR_LOG_PATH,
    EXCLUDED_SITE_DOMAINS,
    MATCH_AUTO_MERGE_SCORE,
    MATCH_CONFIRM_SCORE,
    MATCH_MAX_DISTANCE_M,
    NAF_CODES_PRIMARY,
    OVERPASS_CATEGORIES,
    OVERPASS_MIRRORS,
    OVERPASS_SUBCIRCLES,
    OVERPASS_TIMEOUT_SEC,
    RADIUS_KM,
    REQUEST_LOG_PATH,
    SIRENE_API_URL,
    SIRENE_DELAY_SEC,
    SIRENE_MAX_RESULTS,
    SIRENE_PER_PAGE,
    TPE_TRANCHES,
)
from backend.database import get_connection, init_db, upsert_prospect

# Loggers dédiés
req_logger = logging.getLogger("ab_radar.requests")
req_logger.setLevel(logging.INFO)
if not req_logger.handlers:
    fh = logging.FileHandler(REQUEST_LOG_PATH, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    req_logger.addHandler(fh)

err_logger = logging.getLogger("ab_radar.errors")
err_logger.setLevel(logging.ERROR)
if not err_logger.handlers:
    eh = logging.FileHandler(ERROR_LOG_PATH, encoding="utf-8")
    eh.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    err_logger.addHandler(eh)

LEGAL_FORMS = {
    "sarl", "sas", "sasu", "eurl", "ei", "eirl", "sci", "sa", "snc", "scop",
    "scp", "selarl", "asso", "association", "auto", "entrepreneur", "ste",
    "societe", "entreprise", "ets", "etablissements", "et", "de", "du", "des",
    "la", "le", "les", "l", "d", "au", "aux", "en",
}


def normalize_name(name: str) -> str:
    """Normalise un nom d'entreprise : minuscules, sans accents, sans forme juridique."""
    if not name:
        return ""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9\s]", " ", text.lower())
    tokens = [t for t in text.split() if t and t not in LEGAL_FORMS]
    return " ".join(tokens).strip() or re.sub(r"\s+", " ", text).strip()


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calcule la distance Haversine en kilomètres."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def clean_website(url: Optional[str]) -> Optional[str]:
    """Normalise une URL et rejette les réseaux sociaux / annuaires."""
    if not url:
        return None
    u = url.strip()
    if not u:
        return None
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    try:
        parsed = urlparse(u)
        host = (parsed.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        if not host or "." not in host:
            return None
        for excl in EXCLUDED_SITE_DOMAINS:
            if host == excl or host.endswith("." + excl):
                return None
        return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
    except Exception:
        return None


async def _fetch_with_retry(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, Any],
    stats: dict[str, int],
    max_retries: int = 4,
) -> Optional[dict[str, Any]]:
    """Exécute une requête GET avec backoff exponentiel sur 429/5xx."""
    delay = SIRENE_DELAY_SEC
    for attempt in range(max_retries):
        await asyncio.sleep(delay)
        try:
            resp = await client.get(url, params=params, timeout=15.0)
            req_logger.info(f"GET {url} params={params} -> {resp.status_code}")
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (429, 500, 502, 503, 504):
                if resp.status_code == 429:
                    stats["rate_limits"] = stats.get("rate_limits", 0) + 1
                wait = (2 ** attempt) * 1.5
                err_logger.warning(f"HTTP {resp.status_code} sur {params}, retry dans {wait}s")
                await asyncio.sleep(wait)
                continue
            err_logger.error(f"HTTP {resp.status_code} sur {params}: {resp.text[:200]}")
            stats["errors"] = stats.get("errors", 0) + 1
            return None
        except Exception as exc:
            err_logger.error(f"Exception requête {params}: {exc}")
            stats["errors"] = stats.get("errors", 0) + 1
            await asyncio.sleep(1.5 * (attempt + 1))
    return None


def _extract_dirigeant(item: dict[str, Any]) -> Optional[str]:
    """Extrait le nom du premier dirigeant sans stocker de date de naissance."""
    dirs = item.get("dirigeants") or []
    if not dirs:
        return None
    d = dirs[0]
    nom = d.get("nom") or ""
    prenoms = d.get("prenoms") or ""
    denomination = d.get("denomination") or ""
    full = f"{prenoms} {nom}".strip() or denomination.strip()
    return full or None


async def scan_sirene(
    naf_codes: Optional[list[str]] = None,
    max_pages_per_naf: Optional[int] = None,
) -> dict[str, Any]:
    """Scanne l'API Recherche d'Entreprises (/near_point) pour les codes NAF donnés."""
    init_db()
    codes = naf_codes or list(NAF_CODES_PRIMARY.keys())
    stats: dict[str, Any] = {"fetched": 0, "inserted": 0, "rate_limits": 0, "errors": 0}
    conn = get_connection()

    async with httpx.AsyncClient(headers={"User-Agent": "AB_Prospect_Radar/1.0"}) as client:
        for naf in codes:
            secteur = ALL_NAF_CODES.get(naf, naf)
            row = conn.execute(
                "SELECT last_page, status FROM scan_runs WHERE run_type='sirene' AND naf_ou_cat=?",
                (naf,),
            ).fetchone()
            start_page = 1
            if row and row["status"] == "running" and row["last_page"] > 0:
                start_page = row["last_page"] + 1

            page = start_page
            total_pages = 1
            fetched_naf = 0
            total_results = 0

            while page <= total_pages:
                if max_pages_per_naf and (page - start_page + 1) > max_pages_per_naf:
                    break
                if page * SIRENE_PER_PAGE > SIRENE_MAX_RESULTS:
                    err_logger.warning(f"NAF {naf} atteint le plafond 10 000 résultats à page {page}")
                    break

                data = await _fetch_with_retry(
                    client,
                    SIRENE_API_URL,
                    {
                        "lat": CENTER_LAT,
                        "long": CENTER_LON,
                        "radius": RADIUS_KM,
                        "activite_principale": naf,
                        "per_page": SIRENE_PER_PAGE,
                        "page": page,
                    },
                    stats,
                )
                if not data:
                    break

                total_results = data.get("total_results", 0)
                total_pages = min(data.get("total_pages", 1), SIRENE_MAX_RESULTS // SIRENE_PER_PAGE)
                results = data.get("results") or []

                for item in results:
                    # Filtre TPE / Artisans uniquement (exclut GE / ETI et > 19 salariés)
                    cat_ent = item.get("categorie_entreprise")
                    if cat_ent in ("GE", "ETI"):
                        continue
                    tranche_ent = item.get("tranche_effectif_salarie")
                    if tranche_ent not in TPE_TRANCHES:
                        continue

                    dirigeant = _extract_dirigeant(item)
                    # On parcourt matching_etablissements si présent, sinon siege
                    etabs = item.get("matching_etablissements") or [item.get("siege") or {}]
                    for etab in etabs:
                        if etab.get("etat_administratif") != "A":
                            continue
                        lat_s = etab.get("latitude")
                        lon_s = etab.get("longitude")
                        if lat_s is None or lon_s is None:
                            continue
                        try:
                            lat, lon = float(lat_s), float(lon_s)
                        except (TypeError, ValueError):
                            continue
                        dist = haversine_km(CENTER_LAT, CENTER_LON, lat, lon)
                        if dist > RADIUS_KM:
                            continue

                        nom = item.get("nom_complet") or item.get("nom_raison_sociale") or "Entreprise sans nom"
                        siret = etab.get("siret")
                        if not siret:
                            continue

                        upsert_prospect(
                            conn,
                            {
                                "siret": siret,
                                "siren": item.get("siren"),
                                "source": "sirene",
                                "nom": nom,
                                "nom_normalise": normalize_name(nom),
                                "dirigeant": dirigeant,
                                "naf": etab.get("activite_principale") or naf,
                                "secteur": secteur,
                                "adresse": etab.get("adresse"),
                                "code_postal": etab.get("code_postal"),
                                "ville": etab.get("libelle_commune"),
                                "lat": lat,
                                "lon": lon,
                                "distance_km": round(dist, 2),
                                "date_creation": etab.get("date_creation") or item.get("date_creation"),
                            },
                        )
                        fetched_naf += 1
                        stats["fetched"] += 1

                conn.execute(
                    """
                    INSERT INTO scan_runs (run_type, naf_ou_cat, last_page, total_results, fetched_count, status, updated_at)
                    VALUES ('sirene', ?, ?, ?, ?, 'running', ?)
                    ON CONFLICT(run_type, naf_ou_cat) DO UPDATE SET
                        last_page=excluded.last_page,
                        total_results=excluded.total_results,
                        fetched_count=excluded.fetched_count,
                        status='running',
                        updated_at=excluded.updated_at
                    """,
                    (naf, page, total_results, fetched_naf, datetime.now(timezone.utc).isoformat()),
                )
                conn.commit()
                page += 1

            conn.execute(
                "UPDATE scan_runs SET status='done', updated_at=? WHERE run_type='sirene' AND naf_ou_cat=?",
                (datetime.now(timezone.utc).isoformat(), naf),
            )
            conn.commit()
            req_logger.info(f"NAF {naf} terminé : total_results={total_results}, récupérés={fetched_naf}")

    conn.close()
    return stats


async def scan_overpass(categories: Optional[list[tuple[str, str]]] = None) -> dict[str, Any]:
    """Scanne OpenStreetMap via Overpass API et fusionne avec SIRENE."""
    init_db()
    cats = categories or OVERPASS_CATEGORIES
    stats: dict[str, Any] = {"osm_elements": 0, "merged": 0, "to_confirm": 0, "osm_only": 0, "errors": 0}
    conn = get_connection()
    radius_m = int(RADIUS_KM * 1000)

    # Charge les prospects SIRENE en mémoire pour la jointure rapide
    sirene_rows = conn.execute(
        "SELECT id, siret, nom_normalise, code_postal, ville, lat, lon FROM prospects WHERE lat IS NOT NULL AND lon IS NOT NULL"
    ).fetchall()

    async with httpx.AsyncClient(headers={"User-Agent": "AB_Prospect_Radar/1.0"}) as client:
        for zone_name, z_lat, z_lon, z_rad_m in OVERPASS_SUBCIRCLES:
            for cat_name, cat_filter in cats:
                query = f"""
                [out:json][timeout:{OVERPASS_TIMEOUT_SEC}];
                (
                  node{cat_filter}["name"](around:{z_rad_m},{z_lat},{z_lon});
                  way{cat_filter}["name"](around:{z_rad_m},{z_lat},{z_lon});
                );
                out center tags;
                """
                data = None
                for mirror in OVERPASS_MIRRORS:
                    try:
                        resp = await client.post(mirror, data={"data": query}, timeout=OVERPASS_TIMEOUT_SEC + 10)
                        req_logger.info(f"POST Overpass {mirror} zone={zone_name} cat={cat_name} -> {resp.status_code}")
                        if resp.status_code == 200:
                            data = resp.json()
                            break
                        err_logger.warning(f"Overpass {mirror} ({zone_name}/{cat_name}) HTTP {resp.status_code}")
                    except Exception as exc:
                        err_logger.error(f"Overpass {mirror} ({zone_name}/{cat_name}) erreur: {exc}")

                if not data:
                    stats["errors"] += 1
                    continue

                for el in data.get("elements", []):
                    tags = el.get("tags") or {}
                    name = tags.get("name")
                    if not name:
                        continue
                    lat = el.get("lat") or (el.get("center") or {}).get("lat")
                    lon = el.get("lon") or (el.get("center") or {}).get("lon")
                    if lat is None or lon is None:
                        continue
                    dist_km = haversine_km(CENTER_LAT, CENTER_LON, float(lat), float(lon))
                    if dist_km > RADIUS_KM:
                        continue

                    stats["osm_elements"] += 1
                    nom_norm = normalize_name(name)
                    site = clean_website(tags.get("website") or tags.get("contact:website"))
                    phone = tags.get("phone") or tags.get("contact:phone")
                    email = tags.get("email") or tags.get("contact:email")
                    cp = tags.get("addr:postcode")
                    ville = tags.get("addr:city")
                    adresse = " ".join(
                        p for p in [tags.get("addr:housenumber"), tags.get("addr:street"), cp, ville] if p
                    ) or None

                    # Jointure SIRENE <-> OSM
                    best_match = None
                    best_score = 0.0
                    for sr in sirene_rows:
                        d_m = haversine_km(float(lat), float(lon), sr["lat"], sr["lon"]) * 1000.0
                        if d_m > MATCH_MAX_DISTANCE_M:
                            continue
                        name_score = fuzz.token_sort_ratio(nom_norm, sr["nom_normalise"])
                        geo_bonus = 15.0 if d_m < 50 else (10.0 if d_m < 100 else 5.0)
                        cp_bonus = 5.0 if (cp and sr["code_postal"] == cp) else 0.0
                        score = min(100.0, name_score * 0.8 + geo_bonus + cp_bonus)
                        if score > best_score:
                            best_score = score
                            best_match = sr

                    if best_match and best_score >= MATCH_CONFIRM_SCORE:
                        a_confirmer = 0 if best_score >= MATCH_AUTO_MERGE_SCORE else 1
                        upsert_prospect(
                            conn,
                            {
                                "siret": best_match["siret"],
                                "source": "les deux",
                                "nom": name,
                                "nom_normalise": nom_norm,
                                "site_web": site,
                                "site_source": "osm" if site else None,
                                "telephone": phone,
                                "email": email,
                                "match_score": round(best_score, 1),
                                "match_a_confirmer": a_confirmer,
                            },
                        )
                        if a_confirmer == 0:
                            stats["merged"] += 1
                        else:
                            stats["to_confirm"] += 1
                    else:
                        alt_key = f"osm:{nom_norm}:{round(float(lat), 4)}:{round(float(lon), 4)}"
                        upsert_prospect(
                            conn,
                            {
                                "siret": None,
                                "alt_key": alt_key,
                                "source": "osm",
                                "nom": name,
                                "nom_normalise": nom_norm,
                                "secteur": cat_name,
                                "adresse": adresse,
                                "code_postal": cp,
                                "ville": ville,
                                "lat": float(lat),
                                "lon": float(lon),
                                "distance_km": round(dist_km, 2),
                                "site_web": site,
                                "site_source": "osm" if site else None,
                                "telephone": phone,
                                "email": email,
                        },
                    )
                    stats["osm_only"] += 1

            conn.commit()

    conn.close()
    return stats
