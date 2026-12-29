"""Benchmark and regression tests for < 150 ms 7-seat frame processing, nickname scan throttling,
adaptive 1-frame high-confidence confirmation, and live ShoeManager card mutation.
"""
from __future__ import annotations

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.session.ws_hub import hub
from app.vision.layouts import get_layout, map_layout_to_frame
from app.vision.ocr_engine import warmup_ocr
from app.vision.pipeline import RamOnlyVisionPipeline


def _draw_card(frame: np.ndarray, x0: int, y0: int, w: int, h: int, rank: str, color: str = "black") -> None:
    cv2.rectangle(frame, (x0, y0), (x0 + w, y0 + h), (248, 248, 248), -1)
    cv2.rectangle(frame, (x0, y0), (x0 + w, y0 + h), (180, 180, 180), 1)
    ink = (25, 25, 220) if color == "red" else (18, 18, 18)
    scale = 0.70 if rank == "10" else 0.75
    (tw, th), _ = cv2.getTextSize(rank, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    gx, gy = x0 + 5, y0 + th + 6
    cv2.putText(frame, rank, (gx, gy), cv2.FONT_HERSHEY_SIMPLEX, scale, ink, 1, cv2.LINE_AA)
    if gy + 22 < y0 + h:
        cv2.circle(frame, (gx + max(4, tw // 2), gy + 18), 4, ink, -1)


def _make_full_7_seat_1080p_frame(
    dealer_cards=None,
    seat4_cards=None,
    hero_nick: str = "RosieMaeYTB",
) -> bytes:
    """Render a full 1080p 7-seat Evolution table with textured plates on all 7 seats & staggered cards."""
    dealer_cards = dealer_cards or [("10", "black")]
    seat4_cards = seat4_cards or [("A", "black"), ("9", "red")]

    frame = np.full((1080, 1920, 3), (32, 82, 46), dtype=np.uint8)
    # Bottom HUD bar
    cv2.rectangle(frame, (0, 985), (1920, 1080), (16, 18, 20), -1)
    cv2.putText(frame, "BALANCE $5,000   TOTAL BET $50", (40, 1042), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (90, 215, 245), 2)

    cal = map_layout_to_frame(get_layout("evolution"), {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0})

    # Dealer cards
    dr = cal["dealer_roi"]
    dx, dy = int(dr["x"] * 1920) + 18, int(dr["y"] * 1080) + 16
    for idx, (rk, col) in enumerate(dealer_cards):
        _draw_card(frame, dx + idx * 58, dy, 54, 82, rk, col)

    # All 7 seat plates rendered with borders/labels (real stream texture on every plate)
    for seat in cal["seats_roi"]:
        sid = seat["seat_id"]
        nr = seat["nickname_roi"]
        nx0, ny0 = int(nr["x"] * 1920), int(nr["y"] * 1080)
        nx1, ny1 = int((nr["x"] + nr["w"]) * 1920), int((nr["y"] + nr["h"]) * 1080)
        cv2.rectangle(frame, (nx0, ny0), (nx1, ny1), (22, 26, 24), -1)
        cv2.rectangle(frame, (nx0, ny0), (nx1, ny1), (65, 75, 70), 1)
        label = hero_nick if sid == "seat_4" else "SIT HERE"
        color = (35, 210, 245) if sid == "seat_4" else (140, 145, 140)
        cv2.putText(frame, label, (nx0 + 6, ny0 + 26), cv2.FONT_HERSHEY_SIMPLEX, 0.48, color, 1, cv2.LINE_AA)

    # Seat 4 diagonally staggered 2-card Evolution deal (Card 2 shifted right and UP)
    s4 = next(s for s in cal["seats_roi"] if s["seat_id"] == "seat_4")["cards_roi"]
    sx, sy = int(s4["x"] * 1920) + 14, int(s4["y"] * 1080) + 34
    for idx, (rk, col) in enumerate(seat4_cards):
        _draw_card(frame, sx + idx * 34, sy - idx * 18, 54, 82, rk, col)

    ok, enc = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    assert ok
    return enc.tobytes()


def test_7_seat_1080p_frame_under_150ms_and_mutates_live_shoe_immediately():
    warmup_ocr()
    frame_bytes = _make_full_7_seat_1080p_frame(
        dealer_cards=[("10", "black")],
        seat4_cards=[("A", "black"), ("9", "red")],
        hero_nick="RosieMaeYTB",
    )

    with TestClient(app) as client:
        start_resp = client.post(
            "/api/shoe/start",
            json={
                "decks": 8,
                "counting_system": "hi_lo",
                "player_nickname": "RosieMaeYTB",
                "incognito": True,
            },
        )
        assert start_resp.status_code == 200
        hub.vision.reset_all()

        with client.websocket_connect("/ws/vision?calibration_id=cal-evo-1080p") as ws:
            # Frame 1 includes pre-scan + card recognition; subsequent frames are steady-state tracking
            ws.send_bytes(frame_bytes)
            ack1 = ws.receive_json()
            assert ack1["type"] == "frame_ack"
            assert ack1["paused"] is False

            # Steady-state frame latency across 7 seats must be well under 150 ms (target < 80 ms)
            steady_times = []
            for _ in range(5):
                ws.send_bytes(frame_bytes)
                ack = ws.receive_json()
                steady_times.append(ack["process_ms"])
            assert max(steady_times) < 150.0, f"7-seat frame took {max(steady_times):.1f} ms (>= 150 ms)"

        snap = hub.shoe.build_snapshot()
        cards_dealt = snap["total_cards"] - snap["cards_remaining"]
        # High-confidence cards (>= 0.85) confirmed immediately on Frame 1 without duplicate counts on Frames 2..6
        assert cards_dealt == 3, f"Expected 3 dealt cards (10, A, 9), got {cards_dealt}"
        assert [c["rank"] for c in snap["table"]["dealer_cards"]] == ["10"]
        seat4 = snap["table"]["seats"]["seat_4"]
        assert [c["rank"] for c in seat4["hands"][0]["cards"]] == ["A", "9"]
        assert seat4["is_my_box"] is True


def test_nickname_detector_throttled_to_30_frames_and_skipped_once_matched():
    warmup_ocr()
    pipe = RamOnlyVisionPipeline()  # default adaptive mode + 30-frame nickname interval
    cal = map_layout_to_frame(get_layout("evolution"), {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0})
    frame_bytes = _make_full_7_seat_1080p_frame(hero_nick="RosieMaeYTB")

    # Frame 1 scans nicknames once and matches RosieMaeYTB -> locks out further nickname OCR
    r1 = pipe.process_frame_bytes(frame_bytes, cal, target_nickname="RosieMaeYTB")
    assert r1.nickname_checked is True
    assert "seat_4" in r1.matched_my_seats

    # Next 40 frames must NOT run nickname OCR at all (0 checks) and must run fast (< 150 ms)
    for _ in range(40):
        res = pipe.process_frame_bytes(frame_bytes, cal, target_nickname="RosieMaeYTB")
        assert res.nickname_checked is False
        assert res.process_ms < 150.0

    # Even with an unmatched nickname, scans happen at most once every 30 frames
    pipe.reset_all()
    checks = [
        pipe.process_frame_bytes(frame_bytes, cal, target_nickname="MissingPlayer99").nickname_checked
        for _ in range(35)
    ]
    assert sum(checks) == 2  # Frame 1 and Frame 31 only
