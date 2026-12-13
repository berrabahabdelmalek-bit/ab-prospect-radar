"""API FastAPI principale de AB_Prospect_Radar (port 8001)."""

import csv
import hmac
import io
import json
import logging
import os
import re
import smtplib
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, time, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, AsyncIterator, Optional
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel

from backend.config import (
    ALL_NAF_CODES,
    BASE_DIR,
    CENTER_LAT,
    CENTER_LON,
    COMPANY_CITY,
    KANBAN_STATUSES,
    MAX_DAILY_EMAILS,
    NAF_CODES_EXTENDED,
    NAF_CODES_PRIMARY,
    RADIUS_KM,
    RADAR_TOKEN,
    REPLY_TO_EMAIL,
    SENDER_NAME,
    SMTP_APP_PASSWORD,
    SMTP_EMAIL,
)
from backend import database as db_module
from backend.database import compute_tags, get_connection, get_setting, init_db, set_setting, upsert_prospect
from backend.human_outreach import generate_outreach
from backend.mockup_generator import generate_mockup_png
from backend.prospect_scanner import clean_website, normalize_name, scan_overpass, scan_sirene
from backend.web_auditor import audit_prospects

logger = logging.getLogger("ab_prospect_radar")
PARIS_TZ = ZoneInfo("Europe/Paris")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


app = FastAPI(title="AB_Prospect_Radar", version="0.2.0", lifespan=lifespan)
FRONTEND_PATH = BASE_DIR / "frontend" / "index.html"


def require_token(request: Request) -> None:
    """Exige le jeton local sur les routes mutantes si RADAR_TOKEN est défini."""
    if not RADAR_TOKEN:
        return
    provided = request.headers.get("x-radar-token") or ""
    auth = request.headers.get("authorization") or ""
    if not provided and auth.lower().startswith("bearer "):
        provided = auth[7:].strip()
    if not hmac.compare_digest(provided, RADAR_TOKEN):
        raise HTTPException(status_code=401, detail="Jeton local requis (en-tête X-Radar-Token)")


def paris_today() -> str:
    """Date du jour en Europe/Paris (AAAA-MM-JJ)."""
    return datetime.now(PARIS_TZ).strftime("%Y-%m-%d")


def emails_sent_today(conn: sqlite3.Connection) -> int:
    """Nombre d'e-mails envoyés sur le jour calendaire Europe/Paris (dates stockées en UTC)."""
    start_local = datetime.combine(datetime.now(PARIS_TZ).date(), time.min, tzinfo=PARIS_TZ)
    start_utc = start_local.astimezone(timezone.utc).isoformat(timespec="seconds")
    end_utc = (start_local + timedelta(days=1)).astimezone(timezone.utc).isoformat(timespec="seconds")
    return conn.execute(
        "SELECT COUNT(*) FROM contacts_log WHERE canal = 'email' AND date >= ? AND date < ?",
        (start_utc, end_utc),
    ).fetchone()[0]


def _priority_score(row: Any) -> float:
    """Calcule un score d'opportunité pour le tri par priorité."""
    tags = json.loads(row["tags"] or "[]")
    score = 0.0
    if "SANS_SITE_VERIFIE" in tags:
        score += 40
    elif "SITE_A_AMELIORER" in tags:
        score += 35
    elif "SANS_SITE_PROBABLE" in tags:
        score += 20
    if "NOUVELLE_CREATION" in tags:
        score += 25
    if row["telephone"]:
        score += 15
    if row["email"]:
        score += 10
    dist = row["distance_km"] or 30.0
    score += max(0.0, 20.0 - dist * 0.6)
    return round(score, 1)


@app.get("/", response_class=HTMLResponse)
def serve_index() -> str:
    if not FRONTEND_PATH.exists():
        return "<h1>frontend/index.html introuvable</h1>"
    return FRONTEND_PATH.read_text(encoding="utf-8")


@app.get("/api/config")
def get_config() -> dict[str, Any]:
    """Retourne la configuration publique (zone et codes NAF disponibles)."""
    return {
        "city": COMPANY_CITY,
        "center": {"lat": CENTER_LAT, "lon": CENTER_LON, "radius_km": RADIUS_KM},
        "naf_primary": NAF_CODES_PRIMARY,
        "naf_extended": NAF_CODES_EXTENDED,
        "all_naf": ALL_NAF_CODES,
    }


@app.get("/api/stats")
def get_stats() -> dict[str, Any]:
    conn = get_connection()
    total = conn.execute("SELECT COUNT(*) FROM prospects").fetchone()[0]
    with_phone = conn.execute("SELECT COUNT(*) FROM prospects WHERE telephone IS NOT NULL AND telephone != ''").fetchone()[0]
    with_email = conn.execute("SELECT COUNT(*) FROM prospects WHERE email IS NOT NULL AND email != ''").fetchone()[0]
    osm_matched = conn.execute("SELECT COUNT(*) FROM prospects WHERE source IN ('osm', 'les deux')").fetchone()[0]
    rows = conn.execute("SELECT tags FROM prospects").fetchall()
    emails_today = emails_sent_today(conn)
    tag_counts: dict[str, int] = {}
    for r in rows:
        for t in json.loads(r["tags"] or "[]"):
            tag_counts[t] = tag_counts.get(t, 0) + 1
    relances_dues = conn.execute(
        "SELECT COUNT(*) FROM prospects WHERE date_relance IS NOT NULL AND date_relance != '' "
        "AND date_relance <= ? AND statut_kanban NOT IN ('GAGNE', 'PERDU', 'NE_PAS_CONTACTER')",
        (paris_today(),),
    ).fetchone()[0]
    conn.close()
    return {
        "relances_dues": relances_dues,
        "total": total,
        "with_phone": with_phone,
        "with_email": with_email,
        "osm_pct": round((osm_matched / total * 100), 1) if total else 0.0,
        "emails_today": emails_today,
        "max_daily_emails": MAX_DAILY_EMAILS,
        "tags": tag_counts,
        "center": {"lat": CENTER_LAT, "lon": CENTER_LON, "radius_km": RADIUS_KM},
    }


@app.get("/api/prospects")
def list_prospects(
    max_dist: float = Query(30.0),
    naf: Optional[str] = Query(None),
    tag: Optional[str] = Query(None),
    statut: Optional[str] = Query(None),
    has_phone: bool = Query(False),
    has_email: bool = Query(False),
    max_audit_score: Optional[int] = Query(None),
    q: Optional[str] = Query(None, description="Recherche texte (nom, ville, secteur, adresse, e-mail, téléphone, SIRET)"),
    relances_dues: bool = Query(False, description="Uniquement les relances dues (date <= aujourd'hui, Europe/Paris)"),
    limit: int = Query(500, ge=1, le=2000),
) -> list[dict[str, Any]]:
    conn = get_connection()
    query = "SELECT * FROM prospects WHERE (distance_km IS NULL OR distance_km <= ?)"
    params: list[Any] = [max_dist]

    if naf:
        query += " AND naf = ?"
        params.append(naf)
    if statut:
        query += " AND UPPER(TRIM(statut_kanban)) = UPPER(TRIM(?))"
        params.append(statut)
    if has_phone:
        query += " AND telephone IS NOT NULL AND telephone != ''"
    if has_email:
        query += " AND email IS NOT NULL AND email != ''"
    if max_audit_score is not None:
        query += " AND audit_score IS NOT NULL AND audit_score <= ?"
        params.append(max_audit_score)
    if relances_dues:
        query += (" AND date_relance IS NOT NULL AND date_relance != '' AND date_relance <= ?"
                  " AND statut_kanban NOT IN ('GAGNE', 'PERDU', 'NE_PAS_CONTACTER')")
        params.append(paris_today())
    if q and q.strip():
        like = f"%{q.strip()}%"
        query += (" AND (nom LIKE ? OR ville LIKE ? OR secteur LIKE ? OR adresse LIKE ?"
                  " OR email LIKE ? OR telephone LIKE ? OR siret LIKE ?)")
        params.extend([like] * 7)

    rows = conn.execute(query, params).fetchall()
    conn.close()

    results = []
    for r in rows:
        d = dict(r)
        raw_tags = d.get("tags") or "[]"
        if isinstance(raw_tags, list):
            d["tags_list"] = raw_tags
        else:
            try:
                parsed = json.loads(raw_tags)
                d["tags_list"] = parsed if isinstance(parsed, list) else [str(parsed)]
            except Exception:
                d["tags_list"] = [t.strip() for t in str(raw_tags).split(",") if t.strip()]
        d["audit_defauts_list"] = json.loads(d["audit_defauts"] or "[]")
        if tag and tag.strip() not in d["tags_list"]:
            continue
        d["priorite"] = _priority_score(r)
        results.append(d)

    results.sort(key=lambda x: x["priorite"], reverse=True)
    return results[:limit]


class UpdateProspectBody(BaseModel):
    statut_kanban: Optional[str] = None
    notes: Optional[str] = None
    date_relance: Optional[str] = None
    tutoiement: Optional[bool] = None
    site_web: Optional[str] = None
    confirm_no_site: Optional[bool] = None
    telephone: Optional[str] = None
    email: Optional[str] = None


@app.patch("/api/prospects/{prospect_id}", dependencies=[Depends(require_token)])
def update_prospect(prospect_id: int, body: UpdateProspectBody) -> dict[str, Any]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM prospects WHERE id = ?", (prospect_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Prospect introuvable")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    statut = body.statut_kanban if body.statut_kanban in KANBAN_STATUSES else row["statut_kanban"]
    notes = body.notes if body.notes is not None else row["notes"]
    date_relance = body.date_relance if body.date_relance is not None else row["date_relance"]
    tutoiement = int(body.tutoiement) if body.tutoiement is not None else row["tutoiement"]

    site_web = row["site_web"]
    site_source = row["site_source"]
    if body.site_web is not None:
        cleaned = clean_website(body.site_web)
        site_web = cleaned
        site_source = "manuel" if cleaned else site_source
    elif body.confirm_no_site:
        site_web = None
        site_source = "verifie"

    tags = compute_tags(row["date_creation"], site_web, site_source, row["audit_score"], json.loads(row["tags"] or "[]"))

    telephone = body.telephone.strip() if body.telephone is not None else row["telephone"]
    email = body.email.strip() if body.email is not None else row["email"]

    conn.execute(
        """
        UPDATE prospects
        SET statut_kanban=?, notes=?, date_relance=?, tutoiement=?, site_web=?, site_source=?, telephone=?, email=?, tags=?, date_maj=?
        WHERE id=?
        """,
        (statut, notes, date_relance, tutoiement, site_web, site_source, telephone, email, json.dumps(tags, ensure_ascii=False), now, prospect_id),
    )
    conn.commit()
    updated = dict(conn.execute("SELECT * FROM prospects WHERE id = ?", (prospect_id,)).fetchone())
    conn.close()
    return updated


@app.get("/api/prospects/{prospect_id}/outreach")
def get_outreach(prospect_id: int, variant: Optional[int] = Query(None)) -> dict[str, Any]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM prospects WHERE id = ?", (prospect_id,)).fetchone()
    raw_template = get_setting(conn, "email_template")
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Prospect introuvable")
    custom = json.loads(raw_template) if raw_template else None
    return generate_outreach(dict(row), variant_idx=variant, custom_template=custom)


class ContactLogBody(BaseModel):
    canal: str
    message: str = ""
    resultat: str = ""


@app.post("/api/prospects/{prospect_id}/contacts", dependencies=[Depends(require_token)])
def add_contact_log(prospect_id: int, body: ContactLogBody) -> dict[str, Any]:
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO contacts_log (prospect_id, date, canal, message, resultat) VALUES (?, ?, ?, ?, ?)",
        (prospect_id, now, body.canal, body.message, body.resultat),
    )
    conn.commit()
    logs = [dict(r) for r in conn.execute("SELECT * FROM contacts_log WHERE prospect_id = ? ORDER BY date DESC", (prospect_id,)).fetchall()]
    conn.close()
    return {"logs": logs}


@app.get("/api/prospects/{prospect_id}/contacts")
def get_contact_logs(prospect_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    logs = [dict(r) for r in conn.execute("SELECT * FROM contacts_log WHERE prospect_id = ? ORDER BY date DESC", (prospect_id,)).fetchall()]
    conn.close()
    return logs


class SendEmailBody(BaseModel):
    to_email: str
    subject: str
    body: str
    idempotency_key: Optional[str] = None


@app.get("/api/prospects/{prospect_id}/mockup")
def get_prospect_mockup(prospect_id: int) -> Response:
    conn = get_connection()
    row = conn.execute("SELECT * FROM prospects WHERE id = ?", (prospect_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Prospect introuvable")
    png_bytes, filename = generate_mockup_png(dict(row))
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@app.post("/api/prospects/{prospect_id}/send-email", dependencies=[Depends(require_token)])
def send_prospect_email(
    prospect_id: int,
    payload: SendEmailBody,
    idempotency_key_header: Optional[str] = Header(None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM prospects WHERE id = ?", (prospect_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Prospect introuvable")
    if row["statut_kanban"] == "NE_PAS_CONTACTER":
        conn.close()
        raise HTTPException(status_code=403, detail="Prospect en statut NE_PAS_CONTACTER")
    # Verrou anti-relais : on n'écrit qu'à l'adresse enregistrée sur la fiche prospect.
    prospect_email = (row["email"] or "").strip()
    if not prospect_email:
        conn.close()
        raise HTTPException(status_code=400, detail="Aucun e-mail enregistré sur la fiche prospect")
    if payload.to_email.strip().lower() != prospect_email.lower():
        conn.close()
        raise HTTPException(status_code=403, detail="Destinataire refusé : l'envoi est verrouillé sur l'e-mail du prospect")

    idem_key = (payload.idempotency_key or idempotency_key_header or "").strip()[:200] or None
    if idem_key:
        already = conn.execute(
            "SELECT id FROM contacts_log WHERE idempotency_key = ?", (idem_key,)
        ).fetchone()
        if already:
            conn.close()
            return {"status": "already_sent", "statut_kanban": row["statut_kanban"],
                    "date_relance": row["date_relance"], "emails_today": None}

    sent_today = emails_sent_today(conn)
    if sent_today >= MAX_DAILY_EMAILS:
        conn.close()
        raise HTTPException(status_code=429, detail=f"Limite quotidienne atteinte ({MAX_DAILY_EMAILS} mails/jour)")

    if not SMTP_EMAIL or not SMTP_APP_PASSWORD:
        conn.close()
        raise HTTPException(status_code=400, detail="SMTP_EMAIL ou SMTP_APP_PASSWORD non configuré dans .env")

    msg = EmailMessage()
    msg["Subject"] = payload.subject
    msg["From"] = f"{SENDER_NAME} <{SMTP_EMAIL}>"
    msg["To"] = prospect_email
    msg["Reply-To"] = REPLY_TO_EMAIL or SMTP_EMAIL
    msg.set_content(payload.body)
    png_bytes, filename = generate_mockup_png(dict(row))
    msg.add_attachment(png_bytes, maintype="image", subtype="png", filename=filename)

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as server:
            server.login(SMTP_EMAIL, SMTP_APP_PASSWORD)
            server.send_message(msg)
    except Exception:
        logger.exception("Échec d'envoi SMTP pour le prospect %s", prospect_id)
        conn.close()
        raise HTTPException(status_code=502, detail="Échec d'envoi SMTP (détail dans les logs serveur)")

    now = datetime.now(timezone.utc)
    now_iso = now.isoformat(timespec="seconds")
    relance_j7 = (datetime.now(PARIS_TZ) + timedelta(days=7)).strftime("%Y-%m-%d")

    try:
        conn.execute(
            "INSERT INTO contacts_log (prospect_id, date, canal, message, resultat, idempotency_key) "
            "VALUES (?, ?, 'email', ?, 'Envoyé via SMTP', ?)",
            (prospect_id, now_iso, payload.body, idem_key),
        )
    except sqlite3.IntegrityError:
        conn.rollback()
        conn.close()
        return {"status": "already_sent", "statut_kanban": "CONTACTE",
                "date_relance": relance_j7, "emails_today": sent_today}
    conn.execute(
        "UPDATE prospects SET statut_kanban = 'CONTACTE', date_relance = ?, date_maj = ? WHERE id = ?",
        (relance_j7, now_iso, prospect_id),
    )
    conn.commit()
    conn.close()
    return {"status": "sent", "statut_kanban": "CONTACTE", "date_relance": relance_j7, "emails_today": sent_today + 1}


@app.post("/api/scan/sirene", dependencies=[Depends(require_token)])
async def trigger_sirene_scan(
    max_pages: Optional[int] = Query(None, ge=1, le=100),
    naf_codes: Optional[str] = Query(None, description="Codes NAF séparés par des virgules (ex: 43.22A,43.21A)"),
) -> dict[str, Any]:
    codes = [c.strip().upper() for c in naf_codes.split(",") if c.strip()] if naf_codes else None
    return await scan_sirene(naf_codes=codes, max_pages_per_naf=max_pages)


@app.post("/api/scan/overpass", dependencies=[Depends(require_token)])
async def trigger_overpass_scan() -> dict[str, Any]:
    return await scan_overpass()


@app.post("/api/audit", dependencies=[Depends(require_token)])
async def trigger_audit(limit: int = Query(20, ge=1, le=200)) -> dict[str, Any]:
    res = await audit_prospects(limit=limit)
    return {"audited": len(res), "results": res}


@app.post("/api/geocode/reverse", dependencies=[Depends(require_token)])
async def reverse_geocode_missing(limit: int = Query(50, ge=1, le=500)) -> dict[str, Any]:
    """Remplit ville et code_postal manquants via api-adresse.data.gouv.fr."""
    import httpx
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, lat, lon FROM prospects WHERE (ville IS NULL OR ville = '') AND lat IS NOT NULL AND lon IS NOT NULL LIMIT ?",
        (limit,),
    ).fetchall()
    updated = 0
    async with httpx.AsyncClient(timeout=10.0) as client:
        for r in rows:
            try:
                resp = await client.get(
                    "https://api-adresse.data.gouv.fr/reverse/",
                    params={"lon": r["lon"], "lat": r["lat"]},
                )
                if resp.status_code == 200:
                    feats = resp.json().get("features") or []
                    if feats:
                        props = feats[0].get("properties") or {}
                        ville = props.get("city")
                        cp = props.get("postcode")
                        if ville:
                            conn.execute(
                                "UPDATE prospects SET ville = ?, code_postal = COALESCE(code_postal, ?) WHERE id = ?",
                                (ville, cp, r["id"]),
                            )
                            updated += 1
            except Exception:
                continue
    conn.commit()
    conn.close()
    return {"checked": len(rows), "updated": updated}


@app.get("/api/relances")
def list_relances_due() -> list[dict[str, Any]]:
    """Relances dues du jour (et en retard), hors statuts clos, triées par priorité."""
    return list_prospects(max_dist=100000.0, naf=None, tag=None, statut=None,
                          has_phone=False, has_email=False, max_audit_score=None,
                          q=None, relances_dues=True, limit=200)


@app.get("/api/prospects/{prospect_id}/audit-history")
def get_audit_history(prospect_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT date, url, score, statut, defauts FROM audit_history WHERE prospect_id = ? ORDER BY date ASC",
        (prospect_id,),
    ).fetchall()
    conn.close()
    return [{**dict(r), "defauts_list": json.loads(r["defauts"] or "[]")} for r in rows]


class EmailTemplateBody(BaseModel):
    subject: str = ""
    body: str


@app.get("/api/settings/email-template")
def get_email_template() -> dict[str, Any]:
    conn = get_connection()
    raw = get_setting(conn, "email_template")
    conn.close()
    return json.loads(raw) if raw else {"subject": "", "body": ""}


@app.put("/api/settings/email-template", dependencies=[Depends(require_token)])
def put_email_template(payload: EmailTemplateBody) -> dict[str, Any]:
    if not payload.body.strip():
        raise HTTPException(status_code=400, detail="Le corps du modèle ne peut pas être vide")
    if len(payload.subject) > 300 or len(payload.body) > 10000:
        raise HTTPException(status_code=400, detail="Modèle trop long (objet 300, corps 10000 caractères max)")
    conn = get_connection()
    set_setting(conn, "email_template", json.dumps(
        {"subject": payload.subject.strip(), "body": payload.body}, ensure_ascii=False))
    conn.commit()
    conn.close()
    return {"status": "saved"}


@app.delete("/api/settings/email-template", dependencies=[Depends(require_token)])
def delete_email_template() -> dict[str, Any]:
    conn = get_connection()
    set_setting(conn, "email_template", None)
    conn.commit()
    conn.close()
    return {"status": "reset"}


@app.get("/api/duplicates")
def list_duplicates() -> list[dict[str, Any]]:
    """Doublons probables : même nom normalisé + ville, même téléphone ou même e-mail."""
    conn = get_connection()
    rows = [dict(r) for r in conn.execute(
        "SELECT id, nom, nom_normalise, ville, telephone, email, statut_kanban FROM prospects"
    ).fetchall()]
    conn.close()
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        keys = []
        if r["nom_normalise"]:
            keys.append(("nom+ville", f"{r['nom_normalise']}|{(r['ville'] or '').strip().lower()}"))
        digits = re.sub(r"\D", "", r["telephone"] or "")
        if len(digits) >= 9:
            keys.append(("téléphone", digits))
        if r["email"]:
            keys.append(("e-mail", r["email"].strip().lower()))
        for key in keys:
            groups.setdefault(key, []).append(r)
    seen: set[tuple[int, ...]] = set()
    result = []
    for (reason, _value), members in groups.items():
        ids = tuple(sorted(m["id"] for m in members))
        if len(members) < 2 or ids in seen:
            continue
        seen.add(ids)
        result.append({"reason": reason, "prospects": [
            {k: m[k] for k in ("id", "nom", "ville", "telephone", "email", "statut_kanban")} for m in members
        ]})
        if len(result) >= 100:
            break
    return result


_IMPORT_ALIASES = {
    "nom": "nom", "name": "nom", "entreprise": "nom", "raison_sociale": "nom",
    "ville": "ville", "city": "ville", "telephone": "telephone", "tel": "telephone",
    "phone": "telephone", "email": "email", "mail": "email", "site_web": "site_web",
    "site": "site_web", "website": "site_web", "secteur": "secteur", "adresse": "adresse",
    "address": "adresse", "code_postal": "code_postal", "cp": "code_postal",
    "siret": "siret", "naf": "naf",
}
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@app.post("/api/import/csv", dependencies=[Depends(require_token)])
async def import_csv(file: UploadFile = File(...)) -> dict[str, Any]:
    """Import CSV de prospects (colonnes reconnues : nom, ville, telephone, email, site_web, secteur, adresse, code_postal, siret, naf)."""
    raw = await file.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Fichier trop volumineux (2 Mo max)")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    first_line = text.splitlines()[0] if text.splitlines() else ""
    delimiter = ";" if first_line.count(";") >= first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV sans en-tête")
    mapping = {}
    for field in reader.fieldnames:
        key = (field or "").strip().lower().replace(" ", "_")
        if key in _IMPORT_ALIASES:
            mapping[field] = _IMPORT_ALIASES[key]
    if "nom" not in mapping.values():
        raise HTTPException(status_code=400, detail="Colonne 'nom' introuvable dans le CSV")

    conn = get_connection()
    imported = 0
    errors: list[str] = []
    for lineno, row in enumerate(reader, start=2):
        if lineno > 5001:
            errors.append("Limite de 5000 lignes atteinte, suite ignorée")
            break
        data = {mapping[k]: (v or "").strip() for k, v in row.items() if k in mapping}
        nom = data.get("nom", "")
        if not nom:
            errors.append(f"Ligne {lineno} : nom vide, ignorée")
            continue
        email = data.get("email") or None
        if email and not _EMAIL_RE.match(email):
            errors.append(f"Ligne {lineno} : e-mail invalide ({email}), ignorée")
            continue
        siret = re.sub(r"\D", "", data.get("siret") or "") or None
        upsert_prospect(conn, {
            "siret": siret,
            "alt_key": None if siret else f"import:{normalize_name(nom)}:{(data.get('ville') or '').strip().lower()}",
            "source": "import",
            "nom": nom,
            "nom_normalise": normalize_name(nom),
            "naf": data.get("naf") or None,
            "secteur": data.get("secteur") or None,
            "adresse": data.get("adresse") or None,
            "code_postal": data.get("code_postal") or None,
            "ville": data.get("ville") or None,
            "site_web": clean_website(data.get("site_web")),
            "site_source": "manuel" if clean_website(data.get("site_web")) else None,
            "telephone": data.get("telephone") or None,
            "email": email,
        })
        imported += 1
    conn.commit()
    conn.close()
    return {"imported": imported, "errors": errors[:20]}


@app.get("/api/backup", dependencies=[Depends(require_token)])
def download_backup() -> Response:
    """Sauvegarde complète de la base SQLite (fichier téléchargeable)."""
    db_path = Path(db_module.DB_PATH)
    tmp_path = db_path.with_suffix(".backup-tmp.db")
    conn = get_connection()
    dest = sqlite3.connect(str(tmp_path))
    try:
        conn.backup(dest)
    finally:
        dest.close()
        conn.close()
    payload = tmp_path.read_bytes()
    tmp_path.unlink(missing_ok=True)
    filename = f"ab_prospects_backup_{paris_today()}.db"
    return Response(content=payload, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.post("/api/restore", dependencies=[Depends(require_token)])
async def restore_backup(file: UploadFile = File(...)) -> dict[str, Any]:
    """Restaure une sauvegarde SQLite après validation ; l'ancienne base est conservée à côté."""
    raw = await file.read(50 * 1024 * 1024 + 1)
    if len(raw) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Fichier trop volumineux (50 Mo max)")
    if not raw.startswith(b"SQLite format 3\x00"):
        raise HTTPException(status_code=400, detail="Ce fichier n'est pas une base SQLite")
    db_path = Path(db_module.DB_PATH)
    tmp_path = db_path.with_suffix(".restore-tmp.db")
    tmp_path.write_bytes(raw)
    try:
        check = sqlite3.connect(f"file:{tmp_path}?mode=ro", uri=True)
        try:
            tables = {r[0] for r in check.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            integrity = check.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            check.close()
    except sqlite3.Error:
        tmp_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Base SQLite illisible")
    if "prospects" not in tables or integrity != "ok":
        tmp_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Sauvegarde invalide (table prospects absente ou intégrité KO)")

    safety = None
    if db_path.exists():
        stamp = datetime.now(PARIS_TZ).strftime("%Y%m%d-%H%M%S")
        safety = db_path.with_name(f"backup-before-restore-{stamp}.db")
        conn = get_connection()
        dest = sqlite3.connect(str(safety))
        try:
            conn.backup(dest)
        finally:
            dest.close()
            conn.close()
    os.replace(tmp_path, db_path)
    for suffix in ("-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    init_db()
    conn = get_connection()
    total = conn.execute("SELECT COUNT(*) FROM prospects").fetchone()[0]
    conn.close()
    return {"status": "restored", "prospects": total,
            "safety_backup": safety.name if safety else None}



def csv_safe(value: Any) -> Any:
    """Neutralise l'injection de formule CSV (cellules commençant par =, +, -, @)."""
    if isinstance(value, str) and value.lstrip()[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


@app.get("/api/export/csv")
def export_csv(
    max_dist: float = Query(30.0),
    naf: Optional[str] = Query(None),
    tag: Optional[str] = Query(None),
    statut: Optional[str] = Query(None),
    has_phone: bool = Query(False),
    has_email: bool = Query(False),
    max_audit_score: Optional[int] = Query(None),
    q: Optional[str] = Query(None),
    relances_dues: bool = Query(False),
    limit: int = Query(500, ge=1, le=2000),
) -> StreamingResponse:
    """Exporte en CSV les prospects correspondant aux filtres courants (mêmes paramètres que /api/prospects)."""
    items = list_prospects(
        max_dist=max_dist,
        naf=naf,
        tag=tag,
        statut=statut,
        has_phone=has_phone,
        has_email=has_email,
        max_audit_score=max_audit_score,
        q=q,
        relances_dues=relances_dues,
        limit=limit,
    )
    output = io.StringIO()
    output.write("\ufeff")  # UTF-8 BOM pour Excel FR
    writer = csv.writer(output, delimiter=";")
    writer.writerow(["ID", "SIRET", "Nom", "Secteur", "Ville", "Distance_km", "Telephone", "Email", "Site_Web", "Score_Audit", "Tags", "Statut"])
    for r in items:
        writer.writerow([csv_safe(v) for v in [
            r["id"], r["siret"] or "", r["nom"], r["secteur"] or "", r["ville"] or "",
            r["distance_km"] if r["distance_km"] is not None else "", r["telephone"] or "", r["email"] or "",
            r["site_web"] or "", r["audit_score"] if r["audit_score"] is not None else "",
            r["tags"], r["statut_kanban"],
        ]])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=ab_prospects.csv"},
    )


@app.get("/api/export/json")
def export_json(
    max_dist: float = Query(30.0),
    naf: Optional[str] = Query(None),
    tag: Optional[str] = Query(None),
    statut: Optional[str] = Query(None),
    has_phone: bool = Query(False),
    has_email: bool = Query(False),
    max_audit_score: Optional[int] = Query(None),
    q: Optional[str] = Query(None),
    relances_dues: bool = Query(False),
    limit: int = Query(500, ge=1, le=2000),
) -> Response:
    """Exporte les prospects filtrés au format JSON téléchargeable."""
    items = list_prospects(
        max_dist=max_dist,
        naf=naf,
        tag=tag,
        statut=statut,
        has_phone=has_phone,
        has_email=has_email,
        max_audit_score=max_audit_score,
        q=q,
        relances_dues=relances_dues,
        limit=limit,
    )
    payload = json.dumps({"count": len(items), "prospects": items}, ensure_ascii=False, indent=2)
    return Response(
        content=payload,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=ab_prospects.json"},
    )
