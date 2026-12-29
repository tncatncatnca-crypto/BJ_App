"""REST routes for baseline EV/RoR math, shoe lifecycle, and session history/wipe."""
from __future__ import annotations

from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.api.auth_deps import require_lan_auth, require_localhost_only
from app.db import repositories as repo
from app.db.database import wipe_history
from app.math.baseline import compute_baseline_metrics
from app.math.side_bets import (
    DEFAULT_21_PLUS_3,
    DEFAULT_PERFECT_PAIRS,
    estimate_side_bet_thresholds,
)
from app.session.shoe_manager import ShoeConfig
from app.session.ws_hub import hub

router = APIRouter(prefix="/api", tags=["shoe-and-math"])


class RampStepIn(BaseModel):
    min_count: float = Field(..., allow_inf_nan=False)
    units: float = Field(..., ge=0.0, le=500.0, allow_inf_nan=False)


def _validate_monotonic_bet_ramp(steps: List[RampStepIn]) -> List[RampStepIn]:
    if not steps:
        raise ValueError("Bet ramp must contain at least one step.")
    for idx in range(1, len(steps)):
        prev = steps[idx - 1]
        curr = steps[idx]
        if curr.min_count <= prev.min_count:
            raise ValueError(
                f"Bet ramp count thresholds must be strictly increasing "
                f"(step {idx + 1}: {curr.min_count} <= {prev.min_count})."
            )
        if curr.units < prev.units:
            raise ValueError(
                f"Bet ramp units must be monotonically non-decreasing "
                f"(step {idx + 1}: {curr.units}u < {prev.units}u at count {curr.min_count})."
            )
    return steps


class BaselineMathRequest(BaseModel):
    decks: Literal[4, 6, 8] = 8
    penetration_pct: float = Field(..., ge=50.0, le=85.0, allow_inf_nan=False)
    h17: bool = False
    das: bool = True
    late_surrender: bool = False
    bj_payout: Literal["3:2", "6:5"] = "3:2"
    peek_rule: Literal["us_peek", "enhc"] = "us_peek"
    rsa: bool = False
    max_split_hands: int = Field(4, ge=2, le=4)
    counting_system: Literal["hi_lo", "wong_halves", "zen", "ko", "tko", "red_7"] = "hi_lo"
    bankroll: float = Field(..., gt=0.0, allow_inf_nan=False)
    unit_size: float = Field(..., gt=0.0, allow_inf_nan=False)
    hands_per_hour: int = Field(100, ge=10, le=500)
    wong_out_enabled: bool = True
    wong_out_threshold: float = Field(-2.0, allow_inf_nan=False)
    bet_ramp: List[RampStepIn] = Field(..., min_length=1)

    @field_validator("bet_ramp")
    @classmethod
    def check_monotonic_ramp(cls, v: List[RampStepIn]) -> List[RampStepIn]:
        return _validate_monotonic_bet_ramp(v)


class SideBetThresholdRequest(BaseModel):
    decks: Literal[4, 6, 8] = 8
    perfect_pairs: Dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_PERFECT_PAIRS))
    twenty_one_plus_three: Dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_21_PLUS_3))


class StartShoeRequest(BaseModel):
    rule_preset_id: Optional[str] = None
    calibration_id: Optional[str] = "cal-evo-1080p"
    incognito: bool = False
    # Optional full inline config overrides so unsaved Pre-Shoe Setup edits start directly
    decks: Optional[Literal[4, 6, 8]] = None
    penetration_pct: Optional[float] = Field(None, ge=50.0, le=85.0)
    h17: Optional[bool] = None
    das: Optional[bool] = None
    late_surrender: Optional[bool] = None
    bj_payout: Optional[Literal["3:2", "6:5"]] = None
    peek_rule: Optional[Literal["us_peek", "enhc"]] = None
    rsa: Optional[bool] = None
    max_split_hands: Optional[int] = Field(None, ge=2, le=4)
    counting_system: Optional[Literal["hi_lo", "wong_halves", "zen", "ko", "tko", "red_7"]] = None
    bankroll: Optional[float] = Field(None, gt=0.0)
    unit_size: Optional[float] = Field(None, gt=0.0)
    hands_per_hour: Optional[int] = Field(None, ge=10, le=500)
    wong_out_enabled: Optional[bool] = None
    wong_out_threshold: Optional[float] = None
    player_nickname: Optional[str] = None
    bet_ramp: Optional[List[RampStepIn]] = None
    perfect_pairs: Optional[Dict[str, float]] = None
    twenty_one_plus_three: Optional[Dict[str, float]] = None
    insurance_enabled: Optional[bool] = None
    ruleset_name: Optional[str] = None
    active_seats: Optional[List[str]] = None
    my_seats: Optional[List[str]] = None

    @field_validator("bet_ramp")
    @classmethod
    def check_optional_monotonic_ramp(cls, v: Optional[List[RampStepIn]]) -> Optional[List[RampStepIn]]:
        if v is None:
            return None
        return _validate_monotonic_bet_ramp(v)


class EndShoeRequest(BaseModel):
    shoe_id: Optional[str] = None
    actual_net_pnl: Optional[float] = None
    notes: Optional[str] = Field(None, max_length=300)


@router.post("/math/baseline", dependencies=[Depends(require_lan_auth)])
def post_baseline_math(req: BaselineMathRequest):
    return compute_baseline_metrics(
        decks=req.decks,
        penetration_pct=req.penetration_pct,
        h17=req.h17,
        das=req.das,
        late_surrender=req.late_surrender,
        bj_payout=req.bj_payout,
        peek_rule=req.peek_rule,
        rsa=req.rsa,
        max_split_hands=req.max_split_hands,
        counting_system=req.counting_system,
        bankroll=req.bankroll,
        unit_size=req.unit_size,
        hands_per_hour=req.hands_per_hour,
        wong_out_enabled=req.wong_out_enabled,
        wong_out_threshold=req.wong_out_threshold,
        bet_ramp=[s.model_dump() for s in req.bet_ramp],
    )


@router.post("/math/side-bet-thresholds", dependencies=[Depends(require_lan_auth)])
def post_side_bet_thresholds(req: SideBetThresholdRequest):
    return estimate_side_bet_thresholds(
        decks=req.decks,
        perfect_pairs_paytable=req.perfect_pairs,
        twenty_one_plus_three_paytable=req.twenty_one_plus_three,
    )


@router.get("/shoe/state", dependencies=[Depends(require_lan_auth)])
def get_shoe_state():
    return hub.shoe.build_snapshot()


@router.post("/shoe/start", dependencies=[Depends(require_lan_auth)])
async def start_shoe(req: StartShoeRequest):
    preset = repo.get_rule_preset(req.rule_preset_id) if req.rule_preset_id else None
    cfg = ShoeConfig()

    if preset:
        cfg.decks = int(preset["decks"])
        cfg.penetration_pct = float(preset["penetration_pct"])
        cfg.h17 = bool(preset["h17"])
        cfg.das = bool(preset["das"])
        cfg.late_surrender = bool(preset["late_surrender"])
        cfg.bj_payout = preset["bj_payout"]
        cfg.peek_rule = preset["peek_rule"]
        cfg.rsa = bool(preset["rsa"])
        cfg.max_split_hands = int(preset["max_split_hands"])
        cfg.counting_system = preset["counting_system"]
        cfg.bankroll = float(preset["bankroll"])
        cfg.unit_size = float(preset["unit_size"])
        cfg.hands_per_hour = int(preset["hands_per_hour"])
        cfg.wong_out_enabled = bool(preset["wong_out_enabled"])
        cfg.wong_out_threshold = float(preset["wong_out_threshold"])
        cfg.player_nickname = preset["player_nickname"]
        cfg.ruleset_name = preset["name"]

        if preset.get("bet_spread_id"):
            spread = repo.get_bet_spread(preset["bet_spread_id"])
            if spread:
                cfg.bet_ramp = spread["ramp"]
        if preset.get("side_bet_paytable_id"):
            pt = repo.get_side_bet_paytable(preset["side_bet_paytable_id"])
            if pt:
                cfg.perfect_pairs_paytable = pt["perfect_pairs"]
                cfg.twenty_one_plus_three_paytable = pt["twenty_one_plus_three"]
                cfg.insurance_enabled = bool(pt["insurance_enabled"])

    # Apply explicit inline overrides from Pre-Shoe Setup UI
    if req.decks is not None:
        cfg.decks = req.decks
    if req.penetration_pct is not None:
        cfg.penetration_pct = req.penetration_pct
    if req.h17 is not None:
        cfg.h17 = req.h17
    if req.das is not None:
        cfg.das = req.das
    if req.late_surrender is not None:
        cfg.late_surrender = req.late_surrender
    if req.bj_payout is not None:
        cfg.bj_payout = req.bj_payout
    if req.peek_rule is not None:
        cfg.peek_rule = req.peek_rule
    if req.rsa is not None:
        cfg.rsa = req.rsa
    if req.max_split_hands is not None:
        cfg.max_split_hands = req.max_split_hands
    if req.counting_system is not None:
        cfg.counting_system = req.counting_system
    if req.bankroll is not None:
        cfg.bankroll = req.bankroll
    if req.unit_size is not None:
        cfg.unit_size = req.unit_size
    if req.hands_per_hour is not None:
        cfg.hands_per_hour = req.hands_per_hour
    if req.wong_out_enabled is not None:
        cfg.wong_out_enabled = req.wong_out_enabled
    if req.wong_out_threshold is not None:
        cfg.wong_out_threshold = req.wong_out_threshold
    if req.player_nickname is not None:
        cfg.player_nickname = req.player_nickname
    if req.bet_ramp is not None:
        cfg.bet_ramp = [s.model_dump() for s in req.bet_ramp]
    if req.perfect_pairs is not None:
        cfg.perfect_pairs_paytable = req.perfect_pairs
    if req.twenty_one_plus_three is not None:
        cfg.twenty_one_plus_three_paytable = req.twenty_one_plus_three
    if req.insurance_enabled is not None:
        cfg.insurance_enabled = req.insurance_enabled
    if req.calibration_id:
        cfg.calibration_id = req.calibration_id
    if req.ruleset_name:
        cfg.ruleset_name = req.ruleset_name

    hub.vision.reset_all()
    ocr_min = repo.get_setting("ocr_confidence_min", 0.82)
    hub.vision.confidence_threshold = float(ocr_min)
    snap = hub.shoe.start_new_shoe(
        config=cfg,
        incognito=req.incognito,
        active_seats=req.active_seats,
        my_seats=req.my_seats,
    )
    await hub.broadcast_state()
    return {
        "shoe_id": snap["shoe_id"],
        "version": snap["version"],
        "starting_cards": snap["total_cards"],
        "initial_running_count": snap["running_count"],
        "incognito": snap["incognito"],
        "snapshot": snap,
    }


@router.post("/shoe/end", dependencies=[Depends(require_lan_auth)])
async def end_shoe(req: EndShoeRequest):
    snap = hub.shoe.build_snapshot()
    if hub.shoe.incognito:
        return {
            "logged": False,
            "reason": "incognito_enabled",
            "session_id": None,
            "theoretical_ev": snap["cumulative_theoretical_ev"],
        }

    # Include final active round if cards were dealt in it
    hands = snap["hands_played"]
    if hands == 0 and len(hub.shoe.card_events) > 0:
        hands = 1

    log_row = repo.create_session_log({
        "started_at": snap["started_at"],
        "ruleset_summary": snap["ruleset_summary"],
        "counting_system": snap["counting_system"],
        "hands_played": hands,
        "theoretical_ev": snap["cumulative_theoretical_ev"],
        "actual_net_pnl": req.actual_net_pnl,
        "notes": req.notes,
    })
    return {
        "logged": True,
        "session_id": log_row["id"],
        "theoretical_ev": log_row["theoretical_ev"],
        "session": log_row,
    }


@router.get("/sessions", dependencies=[Depends(require_lan_auth)])
def list_sessions():
    rows = repo.list_session_logs()
    total_hands = sum(r["hands_played"] for r in rows)
    total_theo_ev = round(sum(float(r["theoretical_ev"] or 0.0) for r in rows), 2)
    total_net = round(sum(float(r["actual_net_pnl"] or 0.0) for r in rows), 2)
    return {
        "items": rows,
        "summary": {
            "total_sessions": len(rows),
            "total_hands": total_hands,
            "total_theoretical_ev": total_theo_ev,
            "total_actual_net": total_net,
        },
    }


@router.delete("/sessions/{session_id}", dependencies=[Depends(require_localhost_only)])
def delete_single_session(session_id: str):
    if not repo.delete_session_log(session_id):
        raise HTTPException(status_code=404, detail="Session log not found.")
    return {"deleted": True, "id": session_id}


@router.delete("/sessions", dependencies=[Depends(require_localhost_only)])
def wipe_all_sessions(include_presets: bool = Query(False)):
    return wipe_history(include_presets=include_presets)
