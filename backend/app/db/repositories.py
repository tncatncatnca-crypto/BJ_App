"""Repository CRUD operations for SQLite entities."""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.db.database import get_conn, utc_now_iso


def _row_to_rule_preset(row: Any) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "decks": row["decks"],
        "penetration_pct": row["penetration_pct"],
        "h17": bool(row["h17"]),
        "das": bool(row["das"]),
        "late_surrender": bool(row["late_surrender"]),
        "bj_payout": row["bj_payout"],
        "peek_rule": row["peek_rule"],
        "rsa": bool(row["rsa"]),
        "max_split_hands": row["max_split_hands"],
        "counting_system": row["counting_system"],
        "bankroll": row["bankroll"],
        "unit_size": row["unit_size"],
        "hands_per_hour": row["hands_per_hour"],
        "wong_out_enabled": bool(row["wong_out_enabled"]),
        "wong_out_threshold": row["wong_out_threshold"],
        "player_nickname": row["player_nickname"],
        "bet_spread_id": row["bet_spread_id"],
        "side_bet_paytable_id": row["side_bet_paytable_id"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_rule_presets(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM rule_presets ORDER BY updated_at DESC").fetchall()
        return [_row_to_rule_preset(r) for r in rows]


def get_rule_preset(preset_id: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM rule_presets WHERE id = ?", (preset_id,)).fetchone()
        return _row_to_rule_preset(row) if row else None


def upsert_rule_preset(data: Dict[str, Any], preset_id: Optional[str] = None, db_path: Optional[Path] = None) -> Dict[str, Any]:
    now = utc_now_iso()
    pid = preset_id or data.get("id") or f"preset-{uuid.uuid4().hex[:8]}"
    with get_conn(db_path) as conn:
        existing = conn.execute("SELECT created_at FROM rule_presets WHERE id = ?", (pid,)).fetchone()
        created_at = existing["created_at"] if existing else now
        conn.execute(
            """
            INSERT INTO rule_presets (
                id, name, decks, penetration_pct, h17, das, late_surrender, bj_payout,
                peek_rule, rsa, max_split_hands, counting_system, bankroll, unit_size,
                hands_per_hour, wong_out_enabled, wong_out_threshold, player_nickname,
                bet_spread_id, side_bet_paytable_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name,
                decks=excluded.decks,
                penetration_pct=excluded.penetration_pct,
                h17=excluded.h17,
                das=excluded.das,
                late_surrender=excluded.late_surrender,
                bj_payout=excluded.bj_payout,
                peek_rule=excluded.peek_rule,
                rsa=excluded.rsa,
                max_split_hands=excluded.max_split_hands,
                counting_system=excluded.counting_system,
                bankroll=excluded.bankroll,
                unit_size=excluded.unit_size,
                hands_per_hour=excluded.hands_per_hour,
                wong_out_enabled=excluded.wong_out_enabled,
                wong_out_threshold=excluded.wong_out_threshold,
                player_nickname=excluded.player_nickname,
                bet_spread_id=excluded.bet_spread_id,
                side_bet_paytable_id=excluded.side_bet_paytable_id,
                updated_at=excluded.updated_at
            """,
            (
                pid,
                data["name"],
                int(data["decks"]),
                float(data["penetration_pct"]),
                int(bool(data.get("h17", False))),
                int(bool(data.get("das", True))),
                int(bool(data.get("late_surrender", False))),
                data.get("bj_payout", "3:2"),
                data.get("peek_rule", "us_peek"),
                int(bool(data.get("rsa", False))),
                int(data.get("max_split_hands", 4)),
                data.get("counting_system", "hi_lo"),
                float(data.get("bankroll", 10000.0)),
                float(data.get("unit_size", 25.0)),
                int(data.get("hands_per_hour", 100)),
                int(bool(data.get("wong_out_enabled", True))),
                float(data.get("wong_out_threshold", -2.0)),
                data.get("player_nickname", ""),
                data.get("bet_spread_id"),
                data.get("side_bet_paytable_id"),
                created_at,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM rule_presets WHERE id = ?", (pid,)).fetchone()
        return _row_to_rule_preset(row)


def delete_rule_preset(preset_id: str, db_path: Optional[Path] = None) -> bool:
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM rule_presets WHERE id = ?", (preset_id,))
        return cur.rowcount > 0


# --- Bet Spreads ---

def _row_to_spread(row: Any) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "count_mode": row["count_mode"],
        "ramp": json.loads(row["ramp_json"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_bet_spreads(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM bet_spread_profiles ORDER BY updated_at DESC").fetchall()
        return [_row_to_spread(r) for r in rows]


def get_bet_spread(spread_id: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM bet_spread_profiles WHERE id = ?", (spread_id,)).fetchone()
        return _row_to_spread(row) if row else None


def upsert_bet_spread(data: Dict[str, Any], spread_id: Optional[str] = None, db_path: Optional[Path] = None) -> Dict[str, Any]:
    now = utc_now_iso()
    sid = spread_id or data.get("id") or f"spread-{uuid.uuid4().hex[:8]}"
    ramp_sorted = sorted(data["ramp"], key=lambda x: float(x["min_count"]))
    with get_conn(db_path) as conn:
        existing = conn.execute("SELECT created_at FROM bet_spread_profiles WHERE id = ?", (sid,)).fetchone()
        created_at = existing["created_at"] if existing else now
        conn.execute(
            """
            INSERT INTO bet_spread_profiles (id, name, count_mode, ramp_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name,
                count_mode=excluded.count_mode,
                ramp_json=excluded.ramp_json,
                updated_at=excluded.updated_at
            """,
            (sid, data["name"], data["count_mode"], json.dumps(ramp_sorted), created_at, now),
        )
        row = conn.execute("SELECT * FROM bet_spread_profiles WHERE id = ?", (sid,)).fetchone()
        return _row_to_spread(row)


def delete_bet_spread(spread_id: str, db_path: Optional[Path] = None) -> bool:
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM bet_spread_profiles WHERE id = ?", (spread_id,))
        return cur.rowcount > 0


# --- Side-Bet Paytables ---

def _row_to_paytable(row: Any) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "studio_preset": row["studio_preset"],
        "perfect_pairs": json.loads(row["perfect_pairs_json"]),
        "twenty_one_plus_three": json.loads(row["twenty_one_plus_three_json"]),
        "insurance_enabled": bool(row["insurance_enabled"]),
        "is_default": bool(row["is_default"]),
        "updated_at": row["updated_at"],
    }


def list_side_bet_paytables(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM side_bet_paytables ORDER BY is_default DESC, updated_at DESC").fetchall()
        return [_row_to_paytable(r) for r in rows]


def get_side_bet_paytable(paytable_id: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM side_bet_paytables WHERE id = ?", (paytable_id,)).fetchone()
        return _row_to_paytable(row) if row else None


def upsert_side_bet_paytable(data: Dict[str, Any], paytable_id: Optional[str] = None, db_path: Optional[Path] = None) -> Dict[str, Any]:
    now = utc_now_iso()
    pid = paytable_id or data.get("id") or f"sb-{uuid.uuid4().hex[:8]}"
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO side_bet_paytables
            (id, name, studio_preset, perfect_pairs_json, twenty_one_plus_three_json, insurance_enabled, is_default, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name,
                studio_preset=excluded.studio_preset,
                perfect_pairs_json=excluded.perfect_pairs_json,
                twenty_one_plus_three_json=excluded.twenty_one_plus_three_json,
                insurance_enabled=excluded.insurance_enabled,
                is_default=excluded.is_default,
                updated_at=excluded.updated_at
            """,
            (
                pid,
                data["name"],
                data.get("studio_preset", "custom"),
                json.dumps(data["perfect_pairs"]),
                json.dumps(data["twenty_one_plus_three"]),
                int(bool(data.get("insurance_enabled", True))),
                int(bool(data.get("is_default", False))),
                now,
            ),
        )
        row = conn.execute("SELECT * FROM side_bet_paytables WHERE id = ?", (pid,)).fetchone()
        return _row_to_paytable(row)


def delete_side_bet_paytable(paytable_id: str, db_path: Optional[Path] = None) -> bool:
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM side_bet_paytables WHERE id = ?", (paytable_id,))
        return cur.rowcount > 0


# --- ROI Calibrations ---

_CAL_META_KEYS = ("viewport", "dealer_digital_roi", "detection_confidence")


def _row_to_calibration(row: Any) -> Dict[str, Any]:
    try:
        meta = json.loads(row["meta_json"]) if row["meta_json"] else {}
    except (KeyError, IndexError, ValueError):
        meta = {}
    return {
        "id": row["id"],
        "name": row["name"],
        "studio": row["studio"],
        "ref_width": row["ref_width"],
        "ref_height": row["ref_height"],
        "dealer_roi": json.loads(row["dealer_roi_json"]),
        "seats_roi": json.loads(row["seats_roi_json"]),
        "is_default": bool(row["is_default"]),
        "updated_at": row["updated_at"],
        "viewport": meta.get("viewport"),
        "dealer_digital_roi": meta.get("dealer_digital_roi"),
        "detection_confidence": meta.get("detection_confidence"),
        "auto_detected": bool(meta.get("auto_detected", False)),
        "locked": bool(meta.get("locked", False)),
    }


def list_calibrations(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM roi_calibrations ORDER BY is_default DESC, updated_at DESC").fetchall()
        return [_row_to_calibration(r) for r in rows]


def get_calibration(cal_id: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM roi_calibrations WHERE id = ?", (cal_id,)).fetchone()
        return _row_to_calibration(row) if row else None


def upsert_calibration(data: Dict[str, Any], cal_id: Optional[str] = None, db_path: Optional[Path] = None) -> Dict[str, Any]:
    now = utc_now_iso()
    cid = cal_id or data.get("id") or f"cal-{uuid.uuid4().hex[:8]}"
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO roi_calibrations
            (id, name, studio, ref_width, ref_height, dealer_roi_json, seats_roi_json, is_default, updated_at, meta_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name,
                studio=excluded.studio,
                ref_width=excluded.ref_width,
                ref_height=excluded.ref_height,
                dealer_roi_json=excluded.dealer_roi_json,
                seats_roi_json=excluded.seats_roi_json,
                is_default=excluded.is_default,
                updated_at=excluded.updated_at,
                meta_json=excluded.meta_json
            """,
            (
                cid,
                data["name"],
                data.get("studio", "custom"),
                int(data.get("ref_width", 1920)),
                int(data.get("ref_height", 1080)),
                json.dumps(data["dealer_roi"]),
                json.dumps(data["seats_roi"]),
                int(bool(data.get("is_default", False))),
                now,
                json.dumps({
                    **{k: data.get(k) for k in _CAL_META_KEYS},
                    "auto_detected": bool(data.get("auto_detected", False)),
                    "locked": bool(data.get("locked", False)),
                }),
            ),
        )
        row = conn.execute("SELECT * FROM roi_calibrations WHERE id = ?", (cid,)).fetchone()
        return _row_to_calibration(row)


def delete_calibration(cal_id: str, db_path: Optional[Path] = None) -> bool:
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM roi_calibrations WHERE id = ?", (cal_id,))
        return cur.rowcount > 0


# --- Session Logs ---

def list_session_logs(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM session_logs ORDER BY ended_at DESC").fetchall()
        return [dict(r) for r in rows]


def create_session_log(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    sid = data.get("id") or f"sess-{uuid.uuid4().hex[:8]}"
    now = utc_now_iso()
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO session_logs
            (id, started_at, ended_at, ruleset_summary, counting_system, hands_played, theoretical_ev, actual_net_pnl, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                data.get("started_at", now),
                data.get("ended_at", now),
                data["ruleset_summary"],
                data["counting_system"],
                int(data.get("hands_played", 0)),
                float(data.get("theoretical_ev", 0.0)),
                data.get("actual_net_pnl"),
                data.get("notes"),
            ),
        )
        row = conn.execute("SELECT * FROM session_logs WHERE id = ?", (sid,)).fetchone()
        return dict(row)


def delete_session_log(session_id: str, db_path: Optional[Path] = None) -> bool:
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM session_logs WHERE id = ?", (session_id,))
        return cur.rowcount > 0


# --- App Settings ---

def get_all_settings(db_path: Optional[Path] = None) -> Dict[str, Any]:
    with get_conn(db_path) as conn:
        rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
        return {r["key"]: json.loads(r["value"]) for r in rows}


def get_setting(key: str, default: Any = None, db_path: Optional[Path] = None) -> Any:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default


def set_setting(key: str, value: Any, db_path: Optional[Path] = None) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
            """,
            (key, json.dumps(value)),
        )
