"""FastAPI application entrypoint: REST API, /ws/session broadcast room, and RAM-only /ws/vision."""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth_deps import ws_is_loopback
from app.api.routes_auth import router as auth_router
from app.api.routes_chat import router as chat_router
from app.api.routes_presets import router as presets_router
from app.api.routes_shoe import router as shoe_router
from app.config import validate_lan_token
from app.db import repositories as repo
from app.db.database import init_db
from app.session.ws_hub import hub
from app.vision.ocr_engine import warmup_ocr
from app.vision.table_detector import auto_detect_table


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize SQLite schema + Evolution/Pragmatic defaults + baseline card templates + ONNX warmup
    init_db()
    hub.vision.recognizer.reload_templates()
    warmup_ocr()
    ocr_min = float(repo.get_setting("ocr_confidence_min", 0.60))
    hub.vision.confidence_threshold = 0.60 if ocr_min in (0.82, 0.65, 0.55) else ocr_min
    hub.shoe.companion_read_only = bool(repo.get_setting("companion_read_only", False))
    yield


app = FastAPI(
    title="Online Blackjack Advantage Play Assistant",
    version="0.1.0",
    lifespan=lifespan,
)

# Localhost, LAN companion, and Render Static Site CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_origin_regex=r"https://.*\.onrender\.com",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(presets_router)
app.include_router(shoe_router)
app.include_router(auth_router)
app.include_router(chat_router)


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "shoe_id": hub.shoe.shoe_id,
        "version": hub.shoe.version,
        "ocr_state": hub.shoe.ocr_state,
    }


@app.websocket("/ws/session")
async def ws_session_endpoint(ws: WebSocket):
    """Bidirectional real-time shoe sync shared by desktop and LAN mobile/tablet companions."""
    is_local = ws_is_loopback(ws)
    pin_enabled = bool(repo.get_setting("lan_pin_enabled", False))
    token = ws.query_params.get("token")
    client_role = ws.query_params.get("role", "desktop" if is_local else "companion")
    is_companion = (not is_local) or (client_role == "companion")

    if not is_local and pin_enabled and not validate_lan_token(token):
        await ws.close(code=4401, reason="LAN PIN authentication required")
        return

    await hub.connect(ws, is_companion=is_companion)
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(msg, dict):
                await hub.handle_session_message(msg, is_companion=is_companion)
    except WebSocketDisconnect:
        await hub.disconnect(ws)
    except Exception:
        await hub.disconnect(ws)


@app.websocket("/ws/vision")
async def ws_vision_endpoint(ws: WebSocket):
    """
    Desktop-only RAM-only binary frame pipeline with 1-in-flight frame_ack backpressure.
    Raw JPEG/WebP frames stay strictly in memory and are discarded immediately after OCR.
    """
    if not ws_is_loopback(ws):
        await ws.close(code=4403, reason="Vision stream is restricted to local desktop loopback")
        return

    await ws.accept()
    calibration_id = ws.query_params.get("calibration_id") or hub.shoe.config.calibration_id
    calibration = repo.get_calibration(calibration_id)
    if calibration is None:
        all_cals = repo.list_calibrations()
        calibration = all_cals[0] if all_cals else {"studio": "evolution", "dealer_roi": {}, "seats_roi": []}

    auto_prescanned = bool(calibration.get("locked", False))
    include_debug = ws.query_params.get("debug", "0").lower() in ("1", "true", "yes")
    # Start every vision stream un-paused with fresh per-seat consensus state (no stale pause across reconnects)
    hub.vision.reset_all()
    hub.shoe.ocr_state = "RUNNING"
    await hub.broadcast_state()

    try:
        while True:
            message = await ws.receive()
            if message.get("type") == "websocket.disconnect":
                break
            # Optional JSON control message on /ws/vision (e.g., switch calibration, toggle debug, force nickname scan)
            if "text" in message and message["text"]:
                try:
                    ctrl = json.loads(message["text"])
                    if ctrl.get("type") == "set_calibration" and ctrl.get("calibration_id"):
                        loaded = repo.get_calibration(str(ctrl["calibration_id"]))
                        if loaded:
                            calibration = loaded
                            hub.shoe.config.calibration_id = str(ctrl["calibration_id"])
                            auto_prescanned = bool(calibration.get("locked", False))
                            hub.vision._adapted_zones.clear()
                            hub.vision._seat_crop_cache.clear()
                    elif ctrl.get("type") == "auto_detect":
                        auto_prescanned = False
                    elif ctrl.get("type") == "set_debug":
                        include_debug = bool(ctrl.get("enabled", False))
                    elif ctrl.get("type") == "force_nickname_scan":
                        hub.vision._nickname_matched = False
                        hub.vision._frames_since_nickname_scan = hub.vision.nickname_interval_frames
                except Exception:
                    pass
                continue

            frame_bytes = message.get("bytes")
            if not frame_bytes:
                continue

            auto_det = None
            if not auto_prescanned:
                auto_prescanned = True
                try:
                    loop = asyncio.get_running_loop()
                    auto_det = await loop.run_in_executor(
                        hub.vision_executor,
                        auto_detect_table,
                        frame_bytes,
                        str(calibration.get("studio", "evolution")),
                        hub.shoe.config.player_nickname,
                        hub.vision.nickname_detector,
                        False,
                    )
                    hub.vision.mark_nickname_scan_result(list(auto_det.get("matched_my_seats", [])))
                    calibration = {
                        **calibration,
                        "viewport": auto_det["viewport"],
                        "dealer_roi": auto_det["dealer_roi"],
                        "dealer_digital_roi": auto_det["dealer_digital_roi"],
                        "player_digital_roi": auto_det.get("player_digital_roi"),
                        "seats_roi": auto_det["seats_roi"],
                        "auto_detected": True,
                    }
                    if await hub.apply_auto_detection(auto_det):
                        await hub.broadcast_state()
                except Exception:
                    auto_det = None

            try:
                ack = await hub.process_vision_frame(frame_bytes, calibration, include_debug=include_debug)
                updated_cal = ack.pop("_updated_calibration", None)
                if updated_cal is not None:
                    calibration = updated_cal
                    ack["auto_calibration"] = updated_cal
                elif auto_det is not None:
                    ack["auto_calibration"] = auto_det
                await ws.send_json(ack)
            except WebSocketDisconnect:
                break
            except Exception:
                # Never crash the vision socket on a transient fullscreen resize or malformed frame
                try:
                    await ws.send_json({
                        "type": "frame_ack",
                        "seq": hub.vision._seq,
                        "process_ms": 0.0,
                        "confirmed_cards": [],
                        "nickname_seat_map": {},
                        "paused": hub.vision.paused,
                        "uncertain_seats": [],
                    })
                except Exception:
                    break
    except WebSocketDisconnect:
        pass
    finally:
        hub.shoe.ocr_state = "MANUAL"
        await hub.broadcast_state()
