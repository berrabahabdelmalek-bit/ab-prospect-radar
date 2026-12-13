"""Auditeur web asynchrone (httpx + selectolax/BeautifulSoup) avec cache 7 jours."""

import asyncio
import json
import re
import statistics
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from backend.config import (
    AUDIT_CACHE_DAYS,
    AUDIT_CONCURRENCY,
    AUDIT_TIMEOUT_SEC,
    AUDIT_WEIGHTS,
)
from backend.database import compute_tags, get_connection


async def audit_single_url(client: httpx.AsyncClient, url: str) -> dict[str, Any]:
    """Audite une URL avec 2 mesures de temps de réponse et vérifications SEO/mobile/HTTPS."""
    defauts: list[str] = []
    score = 0
    timings: list[float] = []
    resp_final: Optional[httpx.Response] = None

    for _ in range(2):
        t0 = time.perf_counter()
        try:
            r = await client.get(url, follow_redirects=True, timeout=AUDIT_TIMEOUT_SEC)
            elapsed = time.perf_counter() - t0
            timings.append(elapsed)
            resp_final = r
        except Exception:
            if not resp_final:
                return {
                    "audit_statut": "SITE_INJOIGNABLE",
                    "audit_score": None,
                    "audit_defauts": ["Site injoignable (DNS ou timeout > 8s)"],
                }

    if not resp_final or resp_final.status_code >= 400:
        return {
            "audit_statut": f"HTTP_{resp_final.status_code if resp_final else 'ERR'}",
            "audit_score": 0,
            "audit_defauts": [f"Erreur HTTP {resp_final.status_code if resp_final else 'inconnue'}"],
        }

    # 1. HTTPS (25 pts)
    if str(resp_final.url).startswith("https://"):
        score += AUDIT_WEIGHTS["https"]
    else:
        defauts.append("Site non sécurisé (pas de HTTPS)")

    # 2. Vitesse médiane (20 pts)
    median_time = statistics.median(timings) if timings else 9.9
    if median_time <= 1.5:
        score += AUDIT_WEIGHTS["speed"]
    elif median_time <= 3.0:
        score += AUDIT_WEIGHTS["speed"] // 2
        defauts.append(f"Temps de chargement moyen ({median_time:.1f}s)")
    else:
        defauts.append(f"Site lent ({median_time:.1f}s)")

    html = resp_final.text or ""
    tree = HTMLParser(html)

    # 3. Viewport mobile (25 pts)
    vp = tree.css_first('meta[name="viewport"]')
    if vp and vp.attributes.get("content"):
        score += AUDIT_WEIGHTS["viewport"]
    else:
        defauts.append("Pas adapté mobile (balise viewport absente)")

    # 4. Title (10 pts)
    title_node = tree.css_first("title")
    if title_node and title_node.text(strip=True):
        score += AUDIT_WEIGHTS["title"]
    else:
        defauts.append("Balise <title> absente ou vide")

    # 5. Meta description (10 pts)
    meta_desc = tree.css_first('meta[name="description"]')
    if meta_desc and (meta_desc.attributes.get("content") or "").strip():
        score += AUDIT_WEIGHTS["meta_description"]
    else:
        defauts.append("Meta description absente")

    # 6. Copyright récent (10 pts, fallback inconnu sans pénalité)
    years = re.findall(r"(?:©|copyright)\s*(20\d{2})", html, flags=re.IGNORECASE)
    if years:
        max_year = max(int(y) for y in years)
        current_year = datetime.now(timezone.utc).year
        if current_year - max_year <= 2:
            score += AUDIT_WEIGHTS["copyright"]
        else:
            defauts.append(f"Copyright ancien ({max_year})")
    else:
        # Fallback sans pénalité
        score += AUDIT_WEIGHTS["copyright"]

    return {
        "audit_statut": "OK",
        "audit_score": min(100, score),
        "audit_defauts": defauts,
        "median_time_s": round(median_time, 2),
        "size_kb": round(len(resp_final.content) / 1024, 1),
    }


async def audit_prospects(limit: int = 50, force: bool = False) -> list[dict[str, Any]]:
    """Audite les prospects ayant un site_web (avec cache 7 jours)."""
    conn = get_connection()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=AUDIT_CACHE_DAYS)).isoformat()

    if force:
        rows = conn.execute(
            "SELECT * FROM prospects WHERE site_web IS NOT NULL AND site_web != '' LIMIT ?",
            (limit,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM prospects
            WHERE site_web IS NOT NULL AND site_web != ''
              AND (audit_date IS NULL OR audit_date < ?)
            LIMIT ?
            """,
            (cutoff, limit),
        ).fetchall()

    sem = asyncio.Semaphore(AUDIT_CONCURRENCY)
    results: list[dict[str, Any]] = []

    async with httpx.AsyncClient(headers={"User-Agent": "Mozilla/5.0 (compatible; AB_Prospect_Radar/1.0)"}) as client:
        async def _worker(row: Any) -> None:
            async with sem:
                res = await audit_single_url(client, row["site_web"])
                now = datetime.now(timezone.utc).isoformat(timespec="seconds")
                existing_tags = json.loads(row["tags"] or "[]")
                new_tags = compute_tags(
                    row["date_creation"],
                    row["site_web"],
                    row["site_source"],
                    res["audit_score"],
                    existing_tags,
                )
                conn.execute(
                    """
                    UPDATE prospects
                    SET audit_score = ?, audit_defauts = ?, audit_date = ?, audit_statut = ?, tags = ?, date_maj = ?
                    WHERE id = ?
                    """,
                    (
                        res["audit_score"],
                        json.dumps(res["audit_defauts"], ensure_ascii=False),
                        now,
                        res["audit_statut"],
                        json.dumps(new_tags, ensure_ascii=False),
                        now,
                        row["id"],
                    ),
                )
                results.append({"id": row["id"], "nom": row["nom"], "url": row["site_web"], **res})

        await asyncio.gather(*[_worker(r) for r in rows])

    conn.commit()
    conn.close()
    return results
