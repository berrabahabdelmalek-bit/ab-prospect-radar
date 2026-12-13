"""API FastAPI principale de AB_Prospect_Radar (port 8001)."""

import csv
import hmac
import io
import json
import logging
import smtplib
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, time, timedelta, timezone
from email.message import EmailMessage
from typing import Any, AsyncIterator, Optional
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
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
from backend.database import compute_tags, get_connection, init_db
from backend.human_outreach import generate_outreach
from backend.mockup_generator import generate_mockup_png
from backend.prospect_scanner import clean_website, scan_overpass, scan_sirene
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
    conn.close()
    return {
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
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Prospect introuvable")
    return generate_outreach(dict(row), variant_idx=variant)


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
        limit=limit,
    )
    payload = json.dumps({"count": len(items), "prospects": items}, ensure_ascii=False, indent=2)
    return Response(
        content=payload,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=ab_prospects.json"},
    )
