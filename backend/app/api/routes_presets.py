"""REST CRUD routes for presets, spreads, side-bet paytables, ROI calibrations, and template capture."""
from __future__ import annotations

import asyncio
import json
import sqlite3
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.api.auth_deps import require_lan_auth, require_localhost_only
from app.db import repositories as repo
from app.math.counting import get_system_metadata
from app.session.ws_hub import hub
from app.vision.table_detector import auto_detect_table

router = APIRouter(prefix="/api", tags=["presets"])


# --- Pydantic Schemas (Python 3.8+ safe typing) ---

class BetRampStep(BaseModel):
    min_count: float
    units: float = Field(..., ge=0.0, le=500.0)


class BetSpreadPayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    count_mode: Literal["true_count", "running_count"]
    ramp: List[BetRampStep] = Field(..., min_length=1)


class PerfectPairsPaytable(BaseModel):
    perfect: float = Field(..., ge=0.0, le=500.0)
    colored: float = Field(..., ge=0.0, le=500.0)
    mixed: float = Field(..., ge=0.0, le=500.0)


class TwentyOnePlusThreePaytable(BaseModel):
    suited_trips: float = Field(..., ge=0.0, le=1000.0)
    straight_flush: float = Field(..., ge=0.0, le=500.0)
    three_of_a_kind: float = Field(..., ge=0.0, le=500.0)
    straight: float = Field(..., ge=0.0, le=200.0)
    flush: float = Field(..., ge=0.0, le=100.0)


class SideBetPaytablePayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    studio_preset: Literal["evolution", "pragmatic", "custom"] = "custom"
    perfect_pairs: PerfectPairsPaytable
    twenty_one_plus_three: TwentyOnePlusThreePaytable
    insurance_enabled: bool = True
    is_default: bool = False


class RulePresetPayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    decks: Literal[4, 6, 8] = 8
    penetration_pct: float = Field(..., ge=50.0, le=85.0)
    h17: bool = False
    das: bool = True
    late_surrender: bool = False
    bj_payout: Literal["3:2", "6:5"] = "3:2"
    peek_rule: Literal["us_peek", "enhc"] = "us_peek"
    rsa: bool = False
    max_split_hands: int = Field(4, ge=2, le=4)
    counting_system: Literal["hi_lo", "wong_halves", "zen", "ko", "tko", "red_7"] = "hi_lo"
    bankroll: float = Field(10000.0, gt=0.0)
    unit_size: float = Field(25.0, gt=0.0)
    hands_per_hour: int = Field(100, ge=10, le=500)
    wong_out_enabled: bool = True
    wong_out_threshold: float = -2.0
    player_nickname: str = Field("", max_length=64)
    bet_spread_id: Optional[str] = None
    side_bet_paytable_id: Optional[str] = None


class RoiBox(BaseModel):
    x: float = Field(..., ge=0.0, le=1.0)
    y: float = Field(..., ge=0.0, le=1.0)
    w: float = Field(..., gt=0.0, le=1.0)
    h: float = Field(..., gt=0.0, le=1.0)


class SeatRoiItem(BaseModel):
    seat_index: int = Field(..., ge=1, le=7)
    seat_id: str
    cards_roi: RoiBox
    nickname_roi: RoiBox


class CalibrationPayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    studio: Literal["evolution", "pragmatic", "custom"] = "evolution"
    ref_width: int = Field(1920, ge=320, le=7680)
    ref_height: int = Field(1080, ge=240, le=4320)
    dealer_roi: RoiBox
    dealer_digital_roi: Optional[RoiBox] = None
    viewport: Optional[RoiBox] = None
    seats_roi: List[SeatRoiItem] = Field(..., min_length=1, max_length=7)
    is_default: bool = False
    auto_detected: bool = False
    locked: bool = False
    detection_confidence: Optional[float] = None


def _handle_db_error(exc: Exception) -> None:
    if isinstance(exc, sqlite3.IntegrityError):
        raise HTTPException(status_code=409, detail=f"Duplicate or invalid reference: {exc}")
    if isinstance(exc, sqlite3.OperationalError):
        raise HTTPException(status_code=503, detail="Local database busy or unavailable—live tracking unaffected.")
    raise HTTPException(status_code=500, detail=str(exc))


# --- Counting Systems Metadata ---

@router.get("/systems", dependencies=[Depends(require_lan_auth)])
def get_counting_systems():
    return {"systems": get_system_metadata()}


# --- Rule Presets ---

@router.get("/presets/rules", dependencies=[Depends(require_lan_auth)])
def list_rules():
    return {"items": repo.list_rule_presets()}


@router.post("/presets/rules", dependencies=[Depends(require_lan_auth)])
def create_rule(payload: RulePresetPayload):
    try:
        return repo.upsert_rule_preset(payload.model_dump())
    except Exception as exc:
        _handle_db_error(exc)


@router.put("/presets/rules/{preset_id}", dependencies=[Depends(require_lan_auth)])
def update_rule(preset_id: str, payload: RulePresetPayload):
    try:
        return repo.upsert_rule_preset(payload.model_dump(), preset_id=preset_id)
    except Exception as exc:
        _handle_db_error(exc)


@router.delete("/presets/rules/{preset_id}", dependencies=[Depends(require_lan_auth)])
def delete_rule(preset_id: str):
    if not repo.delete_rule_preset(preset_id):
        raise HTTPException(status_code=404, detail="Rule preset not found.")
    return {"deleted": True, "id": preset_id}


# --- Bet Spreads ---

@router.get("/presets/spreads", dependencies=[Depends(require_lan_auth)])
def list_spreads():
    return {"items": repo.list_bet_spreads()}


@router.post("/presets/spreads", dependencies=[Depends(require_lan_auth)])
def create_spread(payload: BetSpreadPayload):
    try:
        return repo.upsert_bet_spread(payload.model_dump())
    except Exception as exc:
        _handle_db_error(exc)


@router.put("/presets/spreads/{spread_id}", dependencies=[Depends(require_lan_auth)])
def update_spread(spread_id: str, payload: BetSpreadPayload):
    try:
        return repo.upsert_bet_spread(payload.model_dump(), spread_id=spread_id)
    except Exception as exc:
        _handle_db_error(exc)


@router.delete("/presets/spreads/{spread_id}", dependencies=[Depends(require_lan_auth)])
def delete_spread(spread_id: str):
    if not repo.delete_bet_spread(spread_id):
        raise HTTPException(status_code=404, detail="Bet spread not found.")
    return {"deleted": True, "id": spread_id}


# --- Side-Bet Paytables ---

@router.get("/presets/side-bets", dependencies=[Depends(require_lan_auth)])
def list_side_bets():
    return {"items": repo.list_side_bet_paytables()}


@router.post("/presets/side-bets", dependencies=[Depends(require_lan_auth)])
def create_side_bet(payload: SideBetPaytablePayload):
    try:
        return repo.upsert_side_bet_paytable(payload.model_dump())
    except Exception as exc:
        _handle_db_error(exc)


@router.put("/presets/side-bets/{paytable_id}", dependencies=[Depends(require_lan_auth)])
def update_side_bet(paytable_id: str, payload: SideBetPaytablePayload):
    try:
        return repo.upsert_side_bet_paytable(payload.model_dump(), paytable_id=paytable_id)
    except Exception as exc:
        _handle_db_error(exc)


@router.delete("/presets/side-bets/{paytable_id}", dependencies=[Depends(require_lan_auth)])
def delete_side_bet(paytable_id: str):
    if not repo.delete_side_bet_paytable(paytable_id):
        raise HTTPException(status_code=404, detail="Side-bet paytable not found.")
    return {"deleted": True, "id": paytable_id}


# --- ROI Calibrations ---

@router.get("/presets/calibrations", dependencies=[Depends(require_lan_auth)])
def list_calibrations():
    return {"items": repo.list_calibrations()}


@router.post("/presets/calibrations", dependencies=[Depends(require_lan_auth)])
def create_calibration(payload: CalibrationPayload):
    try:
        return repo.upsert_calibration(payload.model_dump())
    except Exception as exc:
        _handle_db_error(exc)


@router.put("/presets/calibrations/{cal_id}", dependencies=[Depends(require_lan_auth)])
def update_calibration(cal_id: str, payload: CalibrationPayload):
    try:
        return repo.upsert_calibration(payload.model_dump(), cal_id=cal_id)
    except Exception as exc:
        _handle_db_error(exc)


@router.delete("/presets/calibrations/{cal_id}", dependencies=[Depends(require_lan_auth)])
def delete_calibration(cal_id: str):
    if not repo.delete_calibration(cal_id):
        raise HTTPException(status_code=404, detail="ROI calibration not found.")
    return {"deleted": True, "id": cal_id}


# --- Card Template Bootstrapping & 'Grab Card Template from ROI' Helper ---

@router.get("/vision/templates", dependencies=[Depends(require_lan_auth)])
def get_loaded_templates():
    return {"templates": hub.vision.recognizer.list_templates()}


@router.post("/vision/capture-template", dependencies=[Depends(require_localhost_only)])
async def capture_card_template_from_roi(
    frame: UploadFile = File(...),
    studio: str = Form("evolution"),
    rank: str = Form(...),
    roi_json: str = Form(...),
):
    """
    User-initiated calibration helper: extracts ONLY a normalized 28x40 rank glyph
    template from a live calibration frame in RAM and discards the raw frame immediately.
    """
    try:
        roi_dict = json.loads(roi_json)
        RoiBox(**roi_dict)  # Validate normalized coordinates
        raw_bytes = await frame.read()
        result = hub.vision.recognizer.capture_template_from_frame(
            frame_bytes=raw_bytes,
            roi_norm=roi_dict,
            studio=studio,
            rank=rank,
        )
        return result
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Template capture failed: {exc}")


@router.post("/vision/auto-detect", dependencies=[Depends(require_localhost_only)])
async def auto_detect_table_and_seats(
    frame: UploadFile = File(...),
    studio: str = Form("evolution"),
    nickname: str = Form(""),
):
    """
    Zero-draw calibration endpoint: decodes a live frame strictly in RAM, detects the active
    game viewport + UI anchors, maps normalized dealer + 7 seat ROIs, and detects active seats
    and player nickname.
    """
    try:
        raw_bytes = await frame.read()
        target_nick = nickname.strip() or hub.shoe.config.player_nickname
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            None,
            auto_detect_table,
            raw_bytes,
            studio,
            target_nick,
            hub.vision.nickname_detector,
            True,
        )
        del raw_bytes
        if await hub.apply_auto_detection(result):
            await hub.broadcast_state()
        return result
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Auto-detect failed: {exc}")
