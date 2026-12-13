"""Base de données SQLite (mode WAL) pour AB_Prospect_Radar."""

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Optional

from backend.config import DB_PATH


def get_connection() -> sqlite3.Connection:
    """Retourne une connexion SQLite configurée en mode WAL."""
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db() -> None:
    """Initialise les tables et index si absents."""
    conn = get_connection()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS prospects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                siret TEXT UNIQUE,
                siren TEXT,
                alt_key TEXT UNIQUE,
                source TEXT NOT NULL, -- 'sirene', 'osm', 'les deux'
                nom TEXT NOT NULL,
                nom_normalise TEXT NOT NULL,
                dirigeant TEXT,
                naf TEXT,
                secteur TEXT,
                adresse TEXT,
                code_postal TEXT,
                ville TEXT,
                lat REAL,
                lon REAL,
                distance_km REAL,
                date_creation TEXT,
                site_web TEXT,
                site_source TEXT, -- 'osm', 'manuel', 'verifie'
                audit_score INTEGER,
                audit_defauts TEXT, -- JSON list
                audit_date TEXT,
                audit_statut TEXT, -- 'OK', 'SITE_INJOIGNABLE', etc.
                telephone TEXT,
                email TEXT,
                tags TEXT DEFAULT '[]', -- JSON list
                statut_kanban TEXT DEFAULT 'A_CONTACTER',
                canal_prefere TEXT DEFAULT 'telephone',
                tutoiement INTEGER DEFAULT 0,
                match_score REAL,
                match_a_confirmer INTEGER DEFAULT 0,
                notes TEXT DEFAULT '',
                date_relance TEXT,
                date_creation_fiche TEXT NOT NULL,
                date_maj TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS contacts_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prospect_id INTEGER NOT NULL,
                date TEXT NOT NULL,
                canal TEXT NOT NULL, -- 'email', 'tel', 'visite', 'courrier'
                message TEXT,
                resultat TEXT,
                FOREIGN KEY (prospect_id) REFERENCES prospects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS scan_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_type TEXT NOT NULL, -- 'sirene', 'osm'
                naf_ou_cat TEXT NOT NULL,
                last_page INTEGER DEFAULT 0,
                total_results INTEGER DEFAULT 0,
                fetched_count INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending', -- 'pending', 'running', 'done', 'error'
                error_msg TEXT,
                updated_at TEXT NOT NULL,
                UNIQUE(run_type, naf_ou_cat)
            );

            CREATE TABLE IF NOT EXISTS audit_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prospect_id INTEGER NOT NULL,
                date TEXT NOT NULL,
                url TEXT,
                score INTEGER,
                statut TEXT,
                defauts TEXT, -- JSON list
                FOREIGN KEY (prospect_id) REFERENCES prospects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_audit_history_prospect ON audit_history(prospect_id, date);
            CREATE INDEX IF NOT EXISTS idx_prospects_siret ON prospects(siret);
            CREATE INDEX IF NOT EXISTS idx_prospects_nom_norm ON prospects(nom_normalise);
            CREATE INDEX IF NOT EXISTS idx_prospects_distance ON prospects(distance_km);
            CREATE INDEX IF NOT EXISTS idx_prospects_tags ON prospects(tags);
            CREATE INDEX IF NOT EXISTS idx_prospects_statut ON prospects(statut_kanban);
            """
        )
        # Migration douce : clé d'idempotence des envois e-mail (anti double-envoi)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(contacts_log)").fetchall()]
        if "idempotency_key" not in cols:
            conn.execute("ALTER TABLE contacts_log ADD COLUMN idempotency_key TEXT")
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_contacts_idempotency "
            "ON contacts_log(idempotency_key) WHERE idempotency_key IS NOT NULL"
        )
        conn.commit()
    finally:
        conn.close()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def compute_tags(
    date_creation: Optional[str],
    site_web: Optional[str],
    site_source: Optional[str],
    audit_score: Optional[int],
    existing_tags: Optional[list[str]] = None,
) -> list[str]:
    """Calcule les 4 tags autorisés : NOUVELLE_CREATION, SANS_SITE_VERIFIE, SANS_SITE_PROBABLE, SITE_A_AMELIORER."""
    tags: list[str] = []
    if date_creation:
        try:
            dt = datetime.strptime(date_creation[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            if (datetime.now(timezone.utc) - dt).days < 60:
                tags.append("NOUVELLE_CREATION")
        except ValueError:
            pass

    if not site_web:
        if site_source == "verifie" or (existing_tags and "SANS_SITE_VERIFIE" in existing_tags):
            tags.append("SANS_SITE_VERIFIE")
        else:
            tags.append("SANS_SITE_PROBABLE")
    else:
        if audit_score is not None and audit_score < 60:
            tags.append("SITE_A_AMELIORER")

    return tags


def upsert_prospect(conn: sqlite3.Connection, data: dict[str, Any]) -> int:
    """Insère ou met à jour un prospect sans écraser les champs manuels ni NE_PAS_CONTACTER."""
    now = _now_iso()
    siret = data.get("siret")
    alt_key = data.get("alt_key")

    existing = None
    if siret:
        existing = conn.execute("SELECT * FROM prospects WHERE siret = ?", (siret,)).fetchone()
    if not existing and alt_key:
        existing = conn.execute("SELECT * FROM prospects WHERE alt_key = ?", (alt_key,)).fetchone()

    if existing:
        # Ne jamais écraser un site saisi manuellement ou vérifié sans site
        site_web = existing["site_web"] if existing["site_source"] in ("manuel", "verifie") else (data.get("site_web") or existing["site_web"])
        site_source = existing["site_source"] if existing["site_source"] in ("manuel", "verifie") else (data.get("site_source") or existing["site_source"])
        existing_tags = json.loads(existing["tags"] or "[]")
        tags = compute_tags(
            data.get("date_creation") or existing["date_creation"],
            site_web,
            site_source,
            existing["audit_score"],
            existing_tags,
        )
        source = existing["source"]
        if data.get("source") and data["source"] != source:
            source = "les deux"

        conn.execute(
            """
            UPDATE prospects SET
                source = ?,
                nom = COALESCE(?, nom),
                nom_normalise = COALESCE(?, nom_normalise),
                dirigeant = COALESCE(?, dirigeant),
                naf = COALESCE(?, naf),
                secteur = COALESCE(?, secteur),
                adresse = COALESCE(?, adresse),
                code_postal = COALESCE(?, code_postal),
                ville = COALESCE(?, ville),
                lat = COALESCE(?, lat),
                lon = COALESCE(?, lon),
                distance_km = COALESCE(?, distance_km),
                date_creation = COALESCE(?, date_creation),
                site_web = ?,
                site_source = ?,
                telephone = COALESCE(?, telephone),
                email = COALESCE(?, email),
                tags = ?,
                match_score = COALESCE(?, match_score),
                match_a_confirmer = COALESCE(?, match_a_confirmer),
                date_maj = ?
            WHERE id = ?
            """,
            (
                source,
                data.get("nom"),
                data.get("nom_normalise"),
                data.get("dirigeant"),
                data.get("naf"),
                data.get("secteur"),
                data.get("adresse"),
                data.get("code_postal"),
                data.get("ville"),
                data.get("lat"),
                data.get("lon"),
                data.get("distance_km"),
                data.get("date_creation"),
                site_web,
                site_source,
                data.get("telephone"),
                data.get("email"),
                json.dumps(tags, ensure_ascii=False),
                data.get("match_score"),
                data.get("match_a_confirmer"),
                now,
                existing["id"],
            ),
        )
        return int(existing["id"])

    tags = compute_tags(
        data.get("date_creation"),
        data.get("site_web"),
        data.get("site_source"),
        None,
        None,
    )
    cur = conn.execute(
        """
        INSERT INTO prospects (
            siret, siren, alt_key, source, nom, nom_normalise, dirigeant,
            naf, secteur, adresse, code_postal, ville, lat, lon, distance_km,
            date_creation, site_web, site_source, telephone, email, tags,
            statut_kanban, match_score, match_a_confirmer, date_creation_fiche, date_maj
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'A_CONTACTER', ?, ?, ?, ?)
        """,
        (
            siret,
            data.get("siren"),
            alt_key,
            data.get("source", "sirene"),
            data["nom"],
            data["nom_normalise"],
            data.get("dirigeant"),
            data.get("naf"),
            data.get("secteur"),
            data.get("adresse"),
            data.get("code_postal"),
            data.get("ville"),
            data.get("lat"),
            data.get("lon"),
            data.get("distance_km"),
            data.get("date_creation"),
            data.get("site_web"),
            data.get("site_source"),
            data.get("telephone"),
            data.get("email"),
            json.dumps(tags, ensure_ascii=False),
            data.get("match_score"),
            data.get("match_a_confirmer", 0),
            now,
            now,
        ),
    )
    return int(cur.lastrowid)


def get_setting(conn: sqlite3.Connection, key: str) -> Optional[str]:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def set_setting(conn: sqlite3.Connection, key: str, value: Optional[str]) -> None:
    if value is None:
        conn.execute("DELETE FROM settings WHERE key = ?", (key,))
    else:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
