"""Single-file SQLite connection, schema initialization, seed data, and VACUUM wipe."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator, Optional

from app.config import DB_PATH, ensure_data_dirs
from app.vision.layouts import DEALER_ROI, default_evolution_seats_roi, default_pragmatic_seats_roi


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db_path(override_path: Optional[Path] = None) -> Path:
    return override_path if override_path is not None else DB_PATH


@contextmanager
def get_conn(db_path: Optional[Path] = None) -> Generator[sqlite3.Connection, None, None]:
    path = get_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS bet_spread_profiles (
    id TEXT PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    count_mode TEXT NOT NULL CHECK(count_mode IN ('true_count', 'running_count')),
    ramp_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS side_bet_paytables (
    id TEXT PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    studio_preset TEXT NOT NULL CHECK(studio_preset IN ('evolution', 'pragmatic', 'custom')),
    perfect_pairs_json TEXT NOT NULL,
    twenty_one_plus_three_json TEXT NOT NULL,
    insurance_enabled INTEGER NOT NULL DEFAULT 1,
    is_default INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rule_presets (
    id TEXT PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    decks INTEGER NOT NULL CHECK(decks IN (4, 6, 8)),
    penetration_pct REAL NOT NULL CHECK(penetration_pct >= 50.0 AND penetration_pct <= 85.0),
    h17 INTEGER NOT NULL DEFAULT 0,
    das INTEGER NOT NULL DEFAULT 1,
    late_surrender INTEGER NOT NULL DEFAULT 0,
    bj_payout TEXT NOT NULL CHECK(bj_payout IN ('3:2', '6:5')),
    peek_rule TEXT NOT NULL CHECK(peek_rule IN ('us_peek', 'enhc')),
    rsa INTEGER NOT NULL DEFAULT 0,
    max_split_hands INTEGER NOT NULL DEFAULT 4 CHECK(max_split_hands >= 2 AND max_split_hands <= 4),
    counting_system TEXT NOT NULL CHECK(counting_system IN ('hi_lo', 'wong_halves', 'zen', 'ko', 'tko', 'red_7')),
    bankroll REAL NOT NULL DEFAULT 10000.0,
    unit_size REAL NOT NULL DEFAULT 25.0,
    hands_per_hour INTEGER NOT NULL DEFAULT 100,
    wong_out_enabled INTEGER NOT NULL DEFAULT 1,
    wong_out_threshold REAL NOT NULL DEFAULT -2.0,
    player_nickname TEXT NOT NULL DEFAULT '',
    bet_spread_id TEXT,
    side_bet_paytable_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (bet_spread_id) REFERENCES bet_spread_profiles(id) ON DELETE SET NULL,
    FOREIGN KEY (side_bet_paytable_id) REFERENCES side_bet_paytables(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS roi_calibrations (
    id TEXT PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    studio TEXT NOT NULL CHECK(studio IN ('evolution', 'pragmatic', 'custom')),
    ref_width INTEGER NOT NULL DEFAULT 1920,
    ref_height INTEGER NOT NULL DEFAULT 1080,
    dealer_roi_json TEXT NOT NULL,
    seats_roi_json TEXT NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    meta_json TEXT
);

CREATE TABLE IF NOT EXISTS session_logs (
    id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    ruleset_summary TEXT NOT NULL,
    counting_system TEXT NOT NULL,
    hands_played INTEGER NOT NULL DEFAULT 0,
    theoretical_ev REAL NOT NULL DEFAULT 0.0,
    actual_net_pnl REAL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


# Studio seat layouts live in app.vision.layouts so the table auto-detector shares the same geometry.
_default_evolution_seats_roi = default_evolution_seats_roi
_default_pragmatic_seats_roi = default_pragmatic_seats_roi


def seed_defaults(conn: sqlite3.Connection) -> None:
    """Seed standard Evolution & Pragmatic presets, paytables, spreads, and settings."""
    now = utc_now_iso()

    # 1. Bet spreads
    spreads = [
        (
            "spread-tc-1-12",
            "Standard TC 1-12 Spread",
            "true_count",
            json.dumps([
                {"min_count": -99, "units": 1},
                {"min_count": 1, "units": 2},
                {"min_count": 2, "units": 4},
                {"min_count": 3, "units": 6},
                {"min_count": 4, "units": 8},
                {"min_count": 5, "units": 12},
            ]),
        ),
        (
            "spread-rc-ko-8d",
            "KO / Red 7 Running Count 1-10",
            "running_count",
            json.dumps([
                {"min_count": -99, "units": 1},
                {"min_count": -4, "units": 2},
                {"min_count": 0, "units": 4},
                {"min_count": 4, "units": 6},
                {"min_count": 8, "units": 10},
            ]),
        ),
    ]
    for sid, name, mode, ramp in spreads:
        conn.execute(
            """
            INSERT OR IGNORE INTO bet_spread_profiles (id, name, count_mode, ramp_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (sid, name, mode, ramp, now, now),
        )

    # 2. Side-bet paytables (standard Evolution / Pragmatic Play defaults from PRD)
    default_pp = json.dumps({"perfect": 25, "colored": 12, "mixed": 6})
    default_213 = json.dumps({
        "suited_trips": 100,
        "straight_flush": 40,
        "three_of_a_kind": 30,
        "straight": 10,
        "flush": 5,
    })
    paytables = [
        ("sb-evolution-default", "Evolution Default (25/12/6 & 100/40/30/10/5)", "evolution", default_pp, default_213, 1, 1),
        ("sb-pragmatic-default", "Pragmatic Play Default (25/12/6 & 100/40/30/10/5)", "pragmatic", default_pp, default_213, 1, 0),
    ]
    for pid, name, studio, pp, t213, ins, is_def in paytables:
        conn.execute(
            """
            INSERT OR IGNORE INTO side_bet_paytables
            (id, name, studio_preset, perfect_pairs_json, twenty_one_plus_three_json, insurance_enabled, is_default, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (pid, name, studio, pp, t213, ins, is_def, now),
        )

    # 3. Rule presets
    rule_presets = [
        (
            "preset-evo-8d-s17",
            "Evolution 8D S17 DAS 3:2 (75%)",
            8, 75.0, 0, 1, 0, "3:2", "us_peek", 0, 4, "hi_lo",
            10000.0, 25.0, 100, 1, -2.0, "", "spread-tc-1-12", "sb-evolution-default",
        ),
        (
            "preset-prag-8d-enhc",
            "Pragmatic 8D S17 DAS ENHC (70%)",
            8, 70.0, 0, 1, 0, "3:2", "enhc", 0, 4, "hi_lo",
            10000.0, 25.0, 95, 1, -2.0, "", "spread-tc-1-12", "sb-pragmatic-default",
        ),
        (
            "preset-6d-h17-ls",
            "6D H17 DAS LS 3:2 (80%)",
            6, 80.0, 1, 1, 1, "3:2", "us_peek", 1, 4, "hi_lo",
            10000.0, 25.0, 100, 1, -2.0, "", "spread-tc-1-12", "sb-evolution-default",
        ),
    ]
    for rp in rule_presets:
        conn.execute(
            """
            INSERT OR IGNORE INTO rule_presets (
                id, name, decks, penetration_pct, h17, das, late_surrender, bj_payout,
                peek_rule, rsa, max_split_hands, counting_system, bankroll, unit_size,
                hands_per_hour, wong_out_enabled, wong_out_threshold, player_nickname,
                bet_spread_id, side_bet_paytable_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*rp, now, now),
        )

    # 4. ROI Calibrations
    calibrations = [
        (
            "cal-evo-1080p",
            "Evolution 7-Seat 1080p Default",
            "evolution",
            1920,
            1080,
            json.dumps(DEALER_ROI["evolution"]),
            json.dumps(_default_evolution_seats_roi()),
            1,
        ),
        (
            "cal-prag-1080p",
            "Pragmatic Play 7-Seat 1080p Default",
            "pragmatic",
            1920,
            1080,
            json.dumps(DEALER_ROI["pragmatic"]),
            json.dumps(_default_pragmatic_seats_roi()),
            0,
        ),
    ]
    for cid, name, studio, rw, rh, dealer_j, seats_j, is_def in calibrations:
        conn.execute(
            """
            INSERT OR IGNORE INTO roi_calibrations
            (id, name, studio, ref_width, ref_height, dealer_roi_json, seats_roi_json, is_default, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (cid, name, studio, rw, rh, dealer_j, seats_j, is_def, now),
        )
        # Keep un-customized built-in default presets aligned with updated studio geometry
        conn.execute(
            """
            UPDATE roi_calibrations
            SET dealer_roi_json = ?, seats_roi_json = ?
            WHERE id = ? AND meta_json IS NULL
            """,
            (dealer_j, seats_j, cid),
        )

    # 5. App settings defaults
    default_settings = {
        "lan_pin_enabled": False,
        "lan_pin_hash": "",
        "ocr_confidence_min": 0.82,
        "audio_alerts_enabled": True,
        "incognito_default": False,
        "companion_read_only": False,
    }
    for k, v in default_settings.items():
        conn.execute(
            "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)",
            (k, json.dumps(v)),
        )


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Additive, idempotent migrations for databases created by earlier versions."""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(roi_calibrations)").fetchall()}
    if "meta_json" not in cols:
        conn.execute("ALTER TABLE roi_calibrations ADD COLUMN meta_json TEXT")


def init_db(db_path: Optional[Path] = None) -> None:
    """Create tables and seed default studio presets if missing."""
    ensure_data_dirs()
    with get_conn(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        _migrate_schema(conn)
        seed_defaults(conn)


def wipe_history(include_presets: bool = False, db_path: Optional[Path] = None) -> dict:
    """Permanently delete session logs (and optionally presets) and VACUUM SQLite."""
    path = get_db_path(db_path)
    with get_conn(path) as conn:
        cur = conn.execute("DELETE FROM session_logs")
        deleted_sessions = cur.rowcount
        deleted_presets = 0
        if include_presets:
            deleted_presets += conn.execute("DELETE FROM rule_presets").rowcount
            deleted_presets += conn.execute("DELETE FROM bet_spread_profiles").rowcount
            deleted_presets += conn.execute("DELETE FROM side_bet_paytables").rowcount
            deleted_presets += conn.execute("DELETE FROM roi_calibrations").rowcount
            seed_defaults(conn)
    # Run VACUUM outside transaction so deleted pages are purged from disk
    conn2 = sqlite3.connect(str(path), isolation_level=None)
    try:
        conn2.execute("VACUUM;")
    finally:
        conn2.close()
    return {
        "deleted_sessions": deleted_sessions,
        "deleted_presets": deleted_presets,
        "vacuumed": True,
    }
