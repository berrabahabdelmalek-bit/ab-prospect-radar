"""Auditeur web asynchrone (httpx + selectolax) avec cache 7 jours et garde SSRF."""

import asyncio
import ipaddress
import json
import re
import socket
import statistics
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from backend.config import (
    AUDIT_CACHE_DAYS,
    AUDIT_CONCURRENCY,
    AUDIT_TIMEOUT_SEC,
    AUDIT_WEIGHTS,
)
from backend.database import compute_tags, get_connection

MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # plafond de lecture du corps de réponse
MAX_REDIRECTS = 5
ALLOWED_CONTENT_TYPES = ("text/html", "application/xhtml+xml")


class BlockedUrlError(ValueError):
    """URL refusée par la garde SSRF (schéma, hôte ou adresse IP non publique)."""


def is_public_ip(value: str) -> bool:
    """Vrai uniquement pour une adresse IP globalement routable (ni privée, ni loopback, ni réservée)."""
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    return ip.is_global and not ip.is_multicast


async def validate_public_url(url: str) -> None:
    """Refuse toute URL dont le schéma n'est pas http(s) ou dont un IP résolu n'est pas public.

    Appelée avant la requête initiale et à chaque redirection. Limite connue :
    entre la résolution de contrôle et la connexion, un DNS malveillant pourrait
    changer sa réponse (rebinding) ; l'épinglage d'IP casserait TLS/SNI, ce risque
    résiduel est documenté dans le README.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise BlockedUrlError(f"Schéma refusé : {parsed.scheme or '(aucun)'}")
    host = parsed.hostname
    if not host:
        raise BlockedUrlError("URL sans hôte")
    try:
        ipaddress.ip_address(host)
        ips = [host]
    except ValueError:
        try:
            infos = await asyncio.to_thread(socket.getaddrinfo, host, None, proto=socket.IPPROTO_TCP)
        except OSError as exc:
            raise BlockedUrlError(f"Résolution DNS impossible pour {host}") from exc
        ips = sorted({info[4][0] for info in infos})
    if not ips or not all(is_public_ip(ip) for ip in ips):
        raise BlockedUrlError(f"Adresse non publique refusée pour {host}")


async def _fetch_capped(client: httpx.AsyncClient, url: str) -> dict[str, Any]:
    """GET avec validation SSRF à chaque redirection, taille plafonnée et types contrôlés."""
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        await validate_public_url(current)
        async with client.stream("GET", current, follow_redirects=False, timeout=AUDIT_TIMEOUT_SEC) as resp:
            if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                current = urljoin(current, resp.headers["location"])
                continue
            content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            chunks: list[bytes] = []
            total = 0
            async for chunk in resp.aiter_bytes():
                total += len(chunk)
                if total > MAX_RESPONSE_BYTES:
                    chunks.append(chunk[: MAX_RESPONSE_BYTES - (total - len(chunk))])
                    break
                chunks.append(chunk)
            body = b"".join(chunks)
            return {
                "status_code": resp.status_code,
                "url": current,
                "content_type": content_type,
                "text": body.decode(resp.encoding or "utf-8", errors="replace"),
                "size_bytes": len(body),
            }
    raise BlockedUrlError("Trop de redirections")


async def audit_single_url(client: httpx.AsyncClient, url: str) -> dict[str, Any]:
    """Audite une URL avec 2 mesures de temps de réponse et vérifications SEO/mobile/HTTPS."""
    defauts: list[str] = []
    score = 0
    timings: list[float] = []
    resp_final: Optional[dict[str, Any]] = None

    for _ in range(2):
        t0 = time.perf_counter()
        try:
            r = await _fetch_capped(client, url)
            elapsed = time.perf_counter() - t0
            timings.append(elapsed)
            resp_final = r
        except BlockedUrlError as exc:
            return {
                "audit_statut": "URL_REFUSEE",
                "audit_score": None,
                "audit_defauts": [f"URL refusée par la garde SSRF ({exc})"],
            }
        except Exception:
            if not resp_final:
                return {
                    "audit_statut": "SITE_INJOIGNABLE",
                    "audit_score": None,
                    "audit_defauts": ["Site injoignable (DNS ou timeout > 8s)"],
                }

    if not resp_final or resp_final["status_code"] >= 400:
        code = resp_final["status_code"] if resp_final else "ERR"
        return {
            "audit_statut": f"HTTP_{code}",
            "audit_score": 0,
            "audit_defauts": [f"Erreur HTTP {code if resp_final else 'inconnue'}"],
        }

    if resp_final["content_type"] and resp_final["content_type"] not in ALLOWED_CONTENT_TYPES:
        return {
            "audit_statut": "TYPE_NON_SUPPORTE",
            "audit_score": 0,
            "audit_defauts": [f"Type de contenu non HTML ({resp_final['content_type']})"],
        }

    # 1. HTTPS (25 pts)
    if resp_final["url"].startswith("https://"):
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

    html = resp_final["text"] or ""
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
        "size_kb": round(resp_final["size_bytes"] / 1024, 1),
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

    async with httpx.AsyncClient(headers={"User-Agent": "Mozilla/5.0 (compatible; AB_Prospect_Radar/0.2)"}, trust_env=False) as client:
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
                conn.execute(
                    "INSERT INTO audit_history (prospect_id, date, url, score, statut, defauts) VALUES (?, ?, ?, ?, ?, ?)",
                    (row["id"], now, row["site_web"], res["audit_score"], res["audit_statut"],
                     json.dumps(res["audit_defauts"], ensure_ascii=False)),
                )
                results.append({"id": row["id"], "nom": row["nom"], "url": row["site_web"], **res})

        await asyncio.gather(*[_worker(r) for r in rows])

    conn.commit()
    conn.close()
    return results
