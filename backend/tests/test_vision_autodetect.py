"""Tests for Task 8.1: zero-draw viewport/seat auto-detection, multi-card white segmentation,
hybrid template + RapidOCR rank recognition, anti-duplicate hand-state tracking, and colored nickname OCR.
"""
from __future__ import annotations

import json

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.vision.card_recognizer import TemplateCardRecognizer, segment_cards
from app.vision.layouts import get_layout, map_layout_to_frame
from app.vision.nickname_ocr import NicknameDetector, enhance_nickname_variants
from app.vision.pipeline import RamOnlyVisionPipeline
from app.vision.table_detector import auto_detect_table


def _draw_card_face(
    canvas: np.ndarray,
    x0: int,
    y0: int,
    w: int,
    h: int,
    rank: str,
    color: str = "black",
    font: int = cv2.FONT_HERSHEY_DUPLEX,
) -> None:
    """Draw a white playing card with a crisp top-left rank corner and suit pip."""
    cv2.rectangle(canvas, (x0, y0), (x0 + w, y0 + h), (248, 248, 248), -1)
    cv2.rectangle(canvas, (x0, y0), (x0 + w, y0 + h), (185, 185, 185), 1)
    ink = (25, 25, 220) if color == "red" else (18, 18, 18)
    scale = 0.62 if rank == "10" else 0.78
    (tw, th), _ = cv2.getTextSize(rank, font, scale, 2)
    gx = x0 + 5
    gy = y0 + th + 6
    cv2.putText(canvas, rank, (gx, gy), font, scale, ink, 2, cv2.LINE_AA)
    # Small suit pip below the rank corner
    pip_y = gy + 10
    if pip_y + 6 < y0 + h:
        cv2.circle(canvas, (gx + max(4, tw // 2), pip_y + 3), 4, ink, -1)


def _make_windowed_youtube_evo_stream(
    vp_rect=(40, 90, 1280, 720),
    nicknames=None,
    seat4_cards=None,
    digital_dealer_cards=None,
) -> bytes:
    """
    Render a 1920x1080 desktop/browser capture containing:
      - Top browser bar (y=0..90) + right YouTube sidebar (x=1320..1920) + bottom page strip
      - Embedded 1280x720 Evolution table viewport at `vp_rect`
      - Green felt, dark bottom 'BALANCE   TOTAL BET' HUD bar, optional digital dealer cards,
        and colored nickname plates.
    """
    nicknames = nicknames or {}
    seat4_cards = seat4_cards or []
    digital_dealer_cards = digital_dealer_cards or []

    frame = np.full((1080, 1920, 3), (24, 24, 26), dtype=np.uint8)
    vx, vy, vw, vh = vp_rect
    # Browser top bar + right YouTube recommendation sidebar (neutral gray/white)
    cv2.rectangle(frame, (0, 0), (1920, vy), (42, 43, 46), -1)
    cv2.rectangle(frame, (vx + vw, vy), (1920, 1080), (238, 238, 240), -1)
    for row_idx in range(5):
        ry = vy + 30 + row_idx * 120
        cv2.rectangle(frame, (vx + vw + 24, ry), (1890, ry + 85), (210, 210, 214), -1)

    # Active 16:9 game viewport: studio upper backdrop + green table felt + bottom HUD bar
    cv2.rectangle(frame, (vx, vy), (vx + vw, vy + vh), (32, 42, 36), -1)
    felt_y0 = vy + int(0.14 * vh)
    hud_y0 = vy + int(0.91 * vh)
    cv2.rectangle(frame, (vx, felt_y0), (vx + vw, hud_y0), (34, 88, 52), -1)

    # Bottom Evolution HUD bar: dark strip with bright gold/white BALANCE & TOTAL BET labels
    cv2.rectangle(frame, (vx, hud_y0), (vx + vw, vy + vh), (16, 18, 20), -1)
    cv2.putText(
        frame,
        "BALANCE $10,000    TOTAL BET $100",
        (vx + 28, hud_y0 + int(0.06 * vh)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (90, 215, 245),
        2,
        cv2.LINE_AA,
    )

    vp_norm = {"x": vx / 1920.0, "y": vy / 1080.0, "w": vw / 1920.0, "h": vh / 1080.0}
    mapped = map_layout_to_frame(get_layout("evolution"), vp_norm)

    # Optional top-right digital dealer card overlay
    for idx, (rk, col) in enumerate(digital_dealer_cards):
        dx = vx + int(0.68 * vw) + idx * 54
        dy = vy + int(0.06 * vh)
        _draw_card_face(frame, dx, dy, 48, 68, rk, col)

    # Seat 4 cards
    if seat4_cards:
        s4 = next(s for s in mapped["seats_roi"] if s["seat_id"] == "seat_4")["cards_roi"]
        sx = int(s4["x"] * 1920) + 8
        sy = int(s4["y"] * 1080) + 8
        for idx, (rk, col) in enumerate(seat4_cards):
            _draw_card_face(frame, sx + idx * 28, sy, 46, 66, rk, col)

    # Nickname plates (thin colored gold/yellow or white text on dark plate)
    for seat in mapped["seats_roi"]:
        sid = seat["seat_id"]
        if sid not in nicknames:
            continue
        text, bgr_color = nicknames[sid]
        nr = seat["nickname_roi"]
        nx0, ny0 = int(nr["x"] * 1920), int(nr["y"] * 1080)
        nx1, ny1 = int((nr["x"] + nr["w"]) * 1920), int((nr["y"] + nr["h"]) * 1080)
        cv2.rectangle(frame, (nx0, ny0), (nx1, ny1), (22, 26, 24), -1)
        cv2.putText(
            frame,
            text,
            (nx0 + 4, ny0 + max(14, (ny1 - ny0) * 2 // 3)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            bgr_color,
            1,
            cv2.LINE_AA,
        )

    ok, enc = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 94])
    assert ok
    return enc.tobytes()


def test_viewport_and_seat_autodetect_ignores_youtube_sidebar_and_discovers_nickname():
    frame_bytes = _make_windowed_youtube_evo_stream(
        vp_rect=(40, 90, 1280, 720),
        nicknames={"seat_4": ("RosieMaeYTB", (35, 210, 245))},
        seat4_cards=[("A", "black")],
        digital_dealer_cards=[("10", "black")],
    )
    det = auto_detect_table(frame_bytes, studio_hint="evolution", target_nickname="")
    vp = det["viewport"]

    # Expected normalized viewport: x=40/1920=0.0208, y=90/1080=0.0833, w=1280/1920=0.6667, h=720/1080=0.6667
    assert abs(vp["x"] - (40 / 1920.0)) < 0.03
    assert abs(vp["y"] - (90 / 1080.0)) < 0.03
    assert abs(vp["w"] - (1280 / 1920.0)) < 0.03
    assert abs(vp["h"] - (720 / 1080.0)) < 0.03
    assert "table_felt" in det["anchors"]
    assert "bottom_hud_bar" in det["anchors"]
    assert "top_right_digital_hand" in det["anchors"]

    # Seat 4 is occupied and thin yellow nickname RosieMaeYTB is auto-discovered without typing
    assert "seat_4" in det["occupied_seats"]
    assert "seat_4" in det["matched_my_seats"]
    assert "rosiemaeytb" in det["detected_nickname"].lower().replace(" ", "")


def test_empty_felt_with_chips_and_arcs_never_triggers_false_low_confidence_pause(tmp_path):
    rec = TemplateCardRecognizer(templates_root=tmp_path / "templates")
    pipe = RamOnlyVisionPipeline(recognizer=rec, confidence_threshold=0.82, stability_frames=2)

    # Render green felt with non-card visual clutter: gold betting circles, colored chips, and 'SIT HERE' text
    frame = np.full((1080, 1920, 3), (32, 82, 46), dtype=np.uint8)
    cal = map_layout_to_frame(get_layout("evolution"), {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0})
    for seat in cal["seats_roi"]:
        cr = seat["cards_roi"]
        cx = int((cr["x"] + cr["w"] * 0.5) * 1920)
        cy = int((cr["y"] + cr["h"] * 0.6) * 1080)
        cv2.circle(frame, (cx, cy), 34, (70, 185, 220), 2)
        cv2.circle(frame, (cx, cy), 18, (40, 40, 210), -1)
        cv2.putText(frame, "SIT HERE", (cx - 35, cy + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (215, 215, 215), 1)

    ok, enc = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    assert ok
    raw = enc.tobytes()

    for _ in range(4):
        res = pipe.process_frame_bytes(raw, cal)
        assert pipe.paused is False
        assert res.low_confidence_alert is None
        assert res.confirmed_cards == []


def test_multicard_fanned_hand_segmentation_and_ocr_fallback(tmp_path):
    rec = TemplateCardRecognizer(templates_root=tmp_path / "templates", enable_ocr=True)

    # 4 overlapped/fanned cards inside a single seat ROI (including Red 7 and '10')
    roi = np.full((150, 240, 3), (30, 78, 44), dtype=np.uint8)
    hand = [("A", "black"), ("7", "red"), ("10", "black"), ("K", "red")]
    for idx, (rk, col) in enumerate(hand):
        _draw_card_face(roi, 14 + idx * 36, 24, 62, 92, rk, col)

    cands = segment_cards(roi)
    assert len(cands) == 4
    detected, lowest = rec.recognize_cards_in_roi(roi, studio="evolution")
    assert [(d.rank, d.color) for d in detected] == hand
    assert lowest is not None and lowest >= 0.80

    # Non-template font fallback via RapidOCR (corrupting template for '8' so OCR must carry it)
    rec._templates["evolution"]["8"] = np.zeros((40, 28), dtype=np.uint8)
    roi_single = np.full((140, 140, 3), (30, 78, 44), dtype=np.uint8)
    _draw_card_face(roi_single, 28, 20, 66, 96, "8", "black", font=cv2.FONT_HERSHEY_TRIPLEX)
    det_ocr, _ = rec.recognize_cards_in_roi(roi_single, studio="evolution")
    assert len(det_ocr) == 1
    assert det_ocr[0].rank == "8"


def test_hand_state_transitions_count_each_dealt_card_once_and_reset_on_clear(tmp_path):
    rec = TemplateCardRecognizer(templates_root=tmp_path / "templates")
    pipe = RamOnlyVisionPipeline(recognizer=rec, confidence_threshold=0.75, stability_frames=2, clear_frames=2)
    cal = {
        "studio": "evolution",
        "dealer_roi": {"x": 0.42, "y": 0.20, "w": 0.16, "h": 0.15},
        "seats_roi": [
            {
                "seat_index": 4,
                "seat_id": "seat_4",
                "cards_roi": {"x": 0.42, "y": 0.65, "w": 0.16, "h": 0.16},
                "nickname_roi": {"x": 0.44, "y": 0.82, "w": 0.10, "h": 0.04},
            }
        ],
    }

    def render_state(dealer_cards, seat_cards) -> bytes:
        frame = np.full((1080, 1920, 3), (30, 75, 42), dtype=np.uint8)
        for i, (rk, col) in enumerate(dealer_cards):
            _draw_card_face(frame, 830 + i * 36, 235, 62, 92, rk, col)
        for i, (rk, col) in enumerate(seat_cards):
            _draw_card_face(frame, 830 + i * 36, 720, 62, 92, rk, col)
        ok, enc = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        assert ok
        return enc.tobytes()

    # Initial deal: Seat 4 gets 5 + 6, Dealer gets K
    f_deal = render_state([("K", "black")], [("5", "black"), ("6", "black")])
    assert pipe.process_frame_bytes(f_deal, cal).confirmed_cards == []
    r2 = pipe.process_frame_bytes(f_deal, cal)
    s4_initial = [c["rank"] for c in r2.confirmed_cards if c["seat_id"] == "seat_4"]
    dl_initial = [c["rank"] for c in r2.confirmed_cards if c["seat_id"] == "dealer"]
    assert s4_initial == ["5", "6"]
    assert dl_initial == ["K"]

    # Static frames do not double-count
    assert pipe.process_frame_bytes(f_deal, cal).confirmed_cards == []
    assert pipe.process_frame_bytes(f_deal, cal).confirmed_cards == []

    # Player hits and receives a '10' -> ONLY '10' is emitted, not 5 or 6 again
    f_hit = render_state([("K", "black")], [("5", "black"), ("6", "black"), ("10", "black")])
    assert pipe.process_frame_bytes(f_hit, cal).confirmed_cards == []
    r_hit = pipe.process_frame_bytes(f_hit, cal)
    assert [(c["seat_id"], c["rank"]) for c in r_hit.confirmed_cards] == [("seat_4", "10")]

    # Table clears between rounds -> resets cleanly without pause
    f_empty = render_state([], [])
    r_c1 = pipe.process_frame_bytes(f_empty, cal)
    assert r_c1.round_cleared is False
    r_c2 = pipe.process_frame_bytes(f_empty, cal)
    assert r_c2.round_cleared is True
    assert pipe.paused is False

    # Next round dealing the same 5 + 6 counts them freshly for the new round
    pipe.process_frame_bytes(f_deal, cal)
    r_next = pipe.process_frame_bytes(f_deal, cal)
    assert [c["rank"] for c in r_next.confirmed_cards if c["seat_id"] == "seat_4"] == ["5", "6"]


def test_high_contrast_colored_nickname_ocr_and_autodetect_endpoint():
    # Thin yellow/gold font on dark plate ('RosieMaeYTB')
    plate = np.full((34, 170, 3), (24, 28, 26), dtype=np.uint8)
    cv2.putText(plate, "RosieMaeYTB", (6, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (30, 200, 235), 1, cv2.LINE_AA)

    variants = enhance_nickname_variants(plate)
    assert len(variants) >= 3  # 2x bicubic + luminance/yellow/max contrast variants

    detector = NicknameDetector()
    seat_map, matched = detector.match_player_seats({"seat_4": plate}, "RosieMaeYTB")
    assert "seat_4" in matched
    assert "rosiemae" in seat_map["seat_4"].lower().replace(" ", "")

    # Verify REST POST /api/vision/auto-detect + locked calibration persistence
    stream_bytes = _make_windowed_youtube_evo_stream(
        vp_rect=(60, 80, 1280, 720),
        nicknames={"seat_2": ("RosieMaeYTB", (30, 205, 240))},
        digital_dealer_cards=[("A", "red")],
    )
    with TestClient(app) as client:
        resp = client.post(
            "/api/vision/auto-detect",
            files={"frame": ("frame.jpg", stream_bytes, "image/jpeg")},
            data={"studio": "evolution", "nickname": "RosieMaeYTB"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["auto_detected"] is True
        assert "seat_2" in body["matched_my_seats"]
        assert "seat_2" in body["occupied_seats"]

        # Persist fine-tuned locked override and confirm `locked` round-trips cleanly
        save_resp = client.post(
            "/api/presets/calibrations",
            json={
                "name": "Test Locked Override",
                "studio": "evolution",
                "ref_width": 1920,
                "ref_height": 1080,
                "viewport": body["viewport"],
                "dealer_roi": body["dealer_roi"],
                "dealer_digital_roi": body["dealer_digital_roi"],
                "seats_roi": body["seats_roi"],
                "is_default": False,
                "auto_detected": False,
                "locked": True,
            },
        )
        assert save_resp.status_code == 200, save_resp.text
        saved_cal = save_resp.json()
        assert saved_cal["locked"] is True
        client.delete(f"/api/presets/calibrations/{saved_cal['id']}")
