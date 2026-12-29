"""Tests for Task 8.2: suit (♠♥♦♣) + rank + color detection, CLAHE glare recovery,
per-seat 5-frame consensus & non-blocking SEAT_UNCERTAIN alerts, HUD-only & resize-adaptive
viewport tracking, padded-zone card catchment, and metadata-only PiP debug overlays.
"""
from __future__ import annotations

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.session.ws_hub import hub
from app.vision.card_recognizer import TemplateCardRecognizer, draw_suit, preprocess_card_crop
from app.vision.layouts import get_layout, map_layout_to_frame
from app.vision.pipeline import RamOnlyVisionPipeline
from app.vision.table_detector import detect_game_viewport


def _draw_suited_card(
    canvas: np.ndarray,
    x0: int,
    y0: int,
    w: int,
    h: int,
    rank: str,
    suit: str,
    glare_alpha: float = 0.0,
) -> None:
    """Draw a playing card with top-left rank + real suit symbol (S/H/D/C) and optional glare wash."""
    color = "red" if suit in ("H", "D") else "black"
    face = (248, 248, 248)
    ink = (25, 25, 220) if color == "red" else (18, 18, 18)
    if glare_alpha > 0.0:
        # Simulate specular glare washing out ink contrast toward white
        ink = tuple(int(round(c + (248 - c) * glare_alpha)) for c in ink)
    cv2.rectangle(canvas, (x0, y0), (x0 + w, y0 + h), face, -1)
    cv2.rectangle(canvas, (x0, y0), (x0 + w, y0 + h), (180, 180, 180), 1)
    scale = 0.65 if rank == "10" else 0.78
    (tw, th), _ = cv2.getTextSize(rank, cv2.FONT_HERSHEY_DUPLEX, scale, 2)
    gx, gy = x0 + 5, y0 + th + 6
    cv2.putText(canvas, rank, (gx, gy), cv2.FONT_HERSHEY_DUPLEX, scale, ink, 2, cv2.LINE_AA)
    pip_cx = gx + max(6, tw // 2)
    pip_cy = gy + 15
    if pip_cy + 9 < y0 + h:
        draw_suit(canvas, pip_cx, pip_cy, 16, suit, ink)


def test_full_rank_suit_and_color_detection(tmp_path):
    rec = TemplateCardRecognizer(templates_root=tmp_path / "templates")
    cases = [("K", "S", "black"), ("A", "H", "red"), ("7", "D", "red"), ("10", "C", "black")]
    for rank, suit, expected_color in cases:
        roi = np.full((150, 140, 3), (30, 80, 44), dtype=np.uint8)
        _draw_suited_card(roi, 24, 18, 66, 98, rank, suit)
        reads, lowest = rec.recognize_reads_in_roi(roi, studio="evolution")
        assert len(reads) == 1
        rd = reads[0]
        assert rd.rank == rank
        assert rd.suit == suit
        assert rd.color == expected_color
        assert rd.confidence >= 0.75
        assert rd.suit_confidence >= 0.60
        assert lowest is not None and lowest >= 0.75


def test_clahe_glare_preprocessing_recovers_washed_out_card(tmp_path):
    rec = TemplateCardRecognizer(templates_root=tmp_path / "templates")
    roi = np.full((150, 140, 3), (30, 80, 44), dtype=np.uint8)
    # Heavy glare washes ink from 18 -> ~185 (normal <155 threshold misses it without CLAHE recovery)
    _draw_suited_card(roi, 24, 18, 66, 98, "K", "S", glare_alpha=0.72)

    enh, _ = preprocess_card_crop(roi[18:70, 24:60])
    assert float(enh.std()) > 10.0

    reads, _ = rec.recognize_reads_in_roi(roi, studio="evolution")
    assert len(reads) == 1
    assert reads[0].glare is True
    assert reads[0].rank == "K"


def test_transient_occlusion_does_not_pause_and_sustained_only_flags_that_seat(tmp_path):
    rec = TemplateCardRecognizer(templates_root=tmp_path / "templates")
    pipe = RamOnlyVisionPipeline(
        recognizer=rec,
        confidence_threshold=0.60,
        uncertain_alert_frames=5,
        uncertain_timeout_sec=10.0,
    )
    cal = map_layout_to_frame(get_layout("evolution"), {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0})

    def render(occlude_s4: bool) -> bytes:
        frame = np.full((1080, 1920, 3), (30, 80, 44), dtype=np.uint8)
        dr = cal["dealer_roi"]
        _draw_suited_card(frame, int(dr["x"] * 1920) + 18, int(dr["y"] * 1080) + 16, 60, 90, "A", "H")
        s4 = next(s for s in cal["seats_roi"] if s["seat_id"] == "seat_4")["cards_roi"]
        sx, sy = int(s4["x"] * 1920) + 16, int(s4["y"] * 1080) + 16
        if occlude_s4:
            cv2.rectangle(frame, (sx, sy), (sx + 60, sy + 90), (242, 242, 242), -1)
        else:
            _draw_suited_card(frame, sx, sy, 60, 90, "K", "S")
        ok, enc = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        assert ok
        return enc.tobytes()

    f_occ = render(occlude_s4=True)
    f_clean = render(occlude_s4=False)

    # 2 frames of transient occlusion on Seat 4 -> dealer counts, Seat 4 held without alert or pause
    r1 = pipe.process_frame_bytes(f_occ, cal)
    r2 = pipe.process_frame_bytes(f_occ, cal)
    assert pipe.paused is False
    assert "seat_4" in r1.uncertain_seats
    assert r1.low_confidence_alert is None and r2.low_confidence_alert is None
    assert any(c["seat_id"] == "dealer" and c["rank"] == "A" and c["suit"] == "H" for c in (r1.confirmed_cards + r2.confirmed_cards))

    # Clean frames arrive -> Seat 4 commits K♠ cleanly, counted once
    r3 = pipe.process_frame_bytes(f_clean, cal)
    r4 = pipe.process_frame_bytes(f_clean, cal)
    r5 = pipe.process_frame_bytes(f_clean, cal)
    s4_conf = [c for c in (r3.confirmed_cards + r4.confirmed_cards + r5.confirmed_cards) if c["seat_id"] == "seat_4"]
    assert len(s4_conf) == 1
    assert s4_conf[0]["rank"] == "K" and s4_conf[0]["suit"] == "S"
    assert pipe.paused is False


def test_hud_only_viewport_detection_on_non_green_felt_and_resize_redetection(tmp_path):
    # Burgundy/red felt table (no green/blue felt pixels!) with dark bottom HUD bar inside 1280x720 player
    frame = np.full((1080, 1920, 3), (235, 235, 238), dtype=np.uint8)
    vx, vy, vw, vh = 60, 80, 1280, 720
    cv2.rectangle(frame, (vx, vy), (vx + vw, vy + vh), (32, 24, 92), -1)  # burgundy felt
    hud_y0 = vy + int(0.91 * vh)
    cv2.rectangle(frame, (vx, hud_y0), (vx + vw, vy + vh), (16, 18, 20), -1)
    cv2.putText(frame, "BALANCE $5,000   TOTAL BET $100", (vx + 28, hud_y0 + 40), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (90, 215, 245), 2)

    vp, conf, anchors = detect_game_viewport(frame, use_ocr=False)
    assert "bottom_hud_bar" in anchors
    assert conf >= 0.75
    assert abs(vp["x"] - vx / 1920.0) < 0.04
    assert abs(vp["w"] - vw / 1920.0) < 0.04

    # Window resize triggers adaptive viewport re-detection inside RamOnlyVisionPipeline
    rec = TemplateCardRecognizer(templates_root=tmp_path / "templates")
    pipe = RamOnlyVisionPipeline(recognizer=rec)
    cal = map_layout_to_frame(get_layout("evolution"), {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0})

    f1 = np.full((1080, 1920, 3), (30, 82, 46), dtype=np.uint8)
    f2 = np.full((720, 1280, 3), (30, 82, 46), dtype=np.uint8)
    _, e1 = cv2.imencode(".jpg", f1)
    _, e2 = cv2.imencode(".jpg", f2)
    r1 = pipe.process_frame_bytes(e1.tobytes(), cal)
    assert r1.updated_calibration is None
    r2 = pipe.process_frame_bytes(e2.tobytes(), cal)
    assert r2.updated_calibration is not None
    assert r2.updated_calibration["ref_width"] == 1280
    assert r2.updated_calibration["ref_height"] == 720


def test_ws_vision_debug_overlay_metadata_only():
    cal = map_layout_to_frame(get_layout("evolution"), {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0})
    frame = np.full((1080, 1920, 3), (30, 82, 46), dtype=np.uint8)
    cv2.rectangle(frame, (0, 985), (1920, 1080), (16, 18, 20), -1)
    cv2.putText(frame, "BALANCE $5,000   TOTAL BET $50", (40, 1042), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (90, 215, 245), 2)
    s4 = next(s for s in cal["seats_roi"] if s["seat_id"] == "seat_4")["cards_roi"]
    _draw_suited_card(frame, int(s4["x"] * 1920) + 18, int(s4["y"] * 1080) + 16, 60, 90, "K", "S")
    ok, enc = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    assert ok

    with TestClient(app) as client:
        client.post("/api/shoe/start", json={"decks": 8, "counting_system": "hi_lo", "incognito": True})
        with client.websocket_connect("/ws/vision?calibration_id=cal-evo-1080p&debug=1") as ws:
            ws.send_bytes(enc.tobytes())
            ack = ws.receive_json()
            assert ack["type"] == "frame_ack"
            assert ack["paused"] is False
            dbg = ack["debug"]
            assert dbg["frame_w"] == 1920 and dbg["frame_h"] == 1080
            assert "viewport" in dbg and len(dbg["zones"]) == 8
            s4_cards = [c for c in dbg["cards"] if c["seat_id"] == "seat_4"]
            assert len(s4_cards) == 1
            assert s4_cards[0]["rank"] == "K"
            assert s4_cards[0]["suit"] == "S"
            assert s4_cards[0]["color"] == "black"
            assert s4_cards[0]["confidence"] >= 0.70
            # Verify no raw image bytes leaked in debug payload
            assert len(str(dbg)) < 4000


def test_dark_youtube_sidebar_isolated_and_fullscreen_transition_never_crashes():
    # Dark-mode YouTube page (#141820 bluish-dark chrome + right sidebar video thumbnails)
    frame = np.full((1080, 1920, 3), (32, 24, 20), dtype=np.uint8)
    vx, vy, vw, vh = 40, 80, 1280, 720
    cv2.rectangle(frame, (vx, vy), (vx + vw, vy + vh), (32, 86, 48), -1)  # green casino felt
    hud_y0 = vy + int(0.91 * vh)
    cv2.rectangle(frame, (vx, hud_y0), (vx + vw, vy + vh), (16, 18, 20), -1)
    cv2.putText(frame, "BALANCE $5,000   TOTAL BET $100", (vx + 24, hud_y0 + 38), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (90, 215, 245), 2)
    # Bright 16:9 YouTube thumbnails on the right sidebar (x = 1360..1860)
    for idx in range(5):
        ty = 90 + idx * 170
        cv2.rectangle(frame, (1380, ty), (1680, ty + 140), (242, 242, 242), -1)
        cv2.putText(frame, "BLACKJACK 7Q", (1395, ty + 45), cv2.FONT_HERSHEY_DUPLEX, 0.8, (20, 20, 20), 2)

    vp, conf, _ = detect_game_viewport(frame, use_ocr=False)
    # Viewport must isolate the 1280x720 player and NOT wrap the right YouTube sidebar
    assert vp["w"] < 0.72, f"Viewport wrapped YouTube sidebar: {vp}"
    assert conf >= 0.75

    # Fullscreen jump + corrupt frame on /ws/vision must never crash the socket
    ok, e_win = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    fs_frame = np.full((720, 1280, 3), (32, 86, 48), dtype=np.uint8)
    ok2, e_fs = cv2.imencode(".jpg", fs_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    assert ok and ok2

    with TestClient(app) as client:
        client.post("/api/shoe/start", json={"decks": 8, "counting_system": "hi_lo", "incognito": True})
        with client.websocket_connect("/ws/vision?calibration_id=cal-evo-1080p&debug=1") as ws:
            ws.send_bytes(e_win.tobytes())
            ack1 = ws.receive_json()
            assert ack1["type"] == "frame_ack"
            assert ack1["debug"]["viewport"]["w"] < 0.72

            # Corrupt/truncated bytes during transition -> graceful ack, socket stays open
            ws.send_bytes(b"\xff\xd8\xff\x00broken")
            ack_bad = ws.receive_json()
            assert ack_bad["type"] == "frame_ack"

            # Fullscreen frame arrives cleanly and fast
            ws.send_bytes(e_fs.tobytes())
            ack_fs = ws.receive_json()
            assert ack_fs["type"] == "frame_ack"
            assert ack_fs["process_ms"] < 200.0


def test_secondary_hud_cross_validation_and_discard_tray_rejection(tmp_path):
    rec = TemplateCardRecognizer(templates_root=tmp_path / "templates")
    pipe = RamOnlyVisionPipeline(recognizer=rec, confidence_threshold=0.60)
    vp = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}
    cal = map_layout_to_frame(get_layout("evolution"), vp)
    cal["dealer_digital_roi"] = {"x": 0.64, "y": 0.04, "w": 0.24, "h": 0.15}
    cal["player_digital_roi"] = {"x": 0.64, "y": 0.19, "w": 0.24, "h": 0.15}

    frame = np.full((1080, 1920, 3), (32, 86, 48), dtype=np.uint8)
    # Physical seat_2 has 9♣ (NOT shown in top-right HUD -> proves physical felt remains primary)
    s2 = next(s for s in cal["seats_roi"] if s["seat_id"] == "seat_2")["cards_roi"]
    _draw_suited_card(frame, int(s2["x"] * 1920) + 14, int(s2["y"] * 1080) + 12, 58, 86, "9", "C")

    # Physical seat_4 (My Box) is occluded by glare, while top-right Your Hand HUD shows 4♥
    s4 = next(s for s in cal["seats_roi"] if s["seat_id"] == "seat_4")["cards_roi"]
    sx, sy = int(s4["x"] * 1920) + 14, int(s4["y"] * 1080) + 12
    cv2.rectangle(frame, (sx, sy), (sx + 58, sy + 86), (242, 242, 242), -1)
    _draw_suited_card(frame, int(0.66 * 1920), int(0.21 * 1080), 58, 86, "4", "H")

    # Top-right Dealer's Hand HUD shows 4♦
    _draw_suited_card(frame, int(0.66 * 1920), int(0.06 * 1080), 58, 86, "4", "D")

    # Seat 1 has a fake stacked discard-tray block (dense alternating horizontal card edges)
    s1 = next(s for s in cal["seats_roi"] if s["seat_id"] == "seat_1")["cards_roi"]
    tx, ty = int(s1["x"] * 1920) + 14, int(s1["y"] * 1080) + 12
    cv2.rectangle(frame, (tx, ty), (tx + 54, ty + 84), (245, 245, 245), -1)
    for row in range(ty + 4, ty + 80, 4):
        cv2.line(frame, (tx + 2, row), (tx + 52, row), (80, 80, 80), 1)

    ok, enc = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    assert ok
    fb = enc.tobytes()

    all_confirmed = []
    steady_ms = []
    for i in range(4):
        res = pipe.process_frame_bytes(fb, cal, active_my_seat="seat_4")
        all_confirmed.extend(res.confirmed_cards)
        if i >= 1:
            steady_ms.append(res.process_ms)

    # All 3 hands confirmed: physical seat_2 (9♣) + HUD cross-validated dealer (4♦) & seat_4 (4♥)
    by_seat = {c["seat_id"]: (c["rank"], c["suit"]) for c in all_confirmed}
    assert by_seat.get("seat_2") == ("9", "C")
    assert by_seat.get("dealer") == ("4", "D")
    assert by_seat.get("seat_4") == ("4", "H")
    # Discard tray on seat_1 must NOT produce a false card
    assert "seat_1" not in by_seat
    # Per-seat ROI diff cache keeps steady-state frames super fast (< 50 ms)
    assert max(steady_ms) < 50.0, f"Steady-state cached frame took {max(steady_ms):.1f} ms"


