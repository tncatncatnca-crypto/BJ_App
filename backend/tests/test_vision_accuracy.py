"""Automated OCR accuracy, Red/Black 7 color, glare pause, and Grab Card Template tests."""
from __future__ import annotations

import cv2
import numpy as np

from app.math.counting import VALID_RANKS
from app.vision.card_recognizer import TemplateCardRecognizer
from app.vision.pipeline import RamOnlyVisionPipeline


def _make_synthetic_1080p_table(
    dealer_cards: list,
    seat4_cards: list,
    studio: str = "evolution",
    glare_seat4: bool = False,
) -> bytes:
    """Render a realistic 1080p synthetic casino table frame with crisp digital card overlays."""
    frame = np.full((1080, 1920, 3), (28, 52, 34), dtype=np.uint8)  # dark green felt
    font = cv2.FONT_HERSHEY_DUPLEX if studio == "evolution" else cv2.FONT_HERSHEY_SIMPLEX

    def draw_cards(cards, base_x: int, base_y: int, glare: bool = False):
        for idx, (rank, color) in enumerate(cards):
            x0 = base_x + idx * 62
            y0 = base_y
            x1 = x0 + 52
            y1 = y0 + 78
            if glare:
                # Washed-out glare / occlusion rectangle with near-zero contrast
                cv2.rectangle(frame, (x0, y0), (x1, y1), (242, 242, 242), -1)
                cv2.rectangle(frame, (x0 + 6, y0 + 8), (x1 - 6, y1 - 8), (236, 236, 236), -1)
                continue
            cv2.rectangle(frame, (x0, y0), (x1, y1), (250, 250, 250), -1)
            ink = (25, 25, 220) if color == "red" else (20, 20, 20)
            scale = 0.85 if rank == "10" else 1.05
            (tw, th), _ = cv2.getTextSize(rank, font, scale, 2)
            ox = x0 + max(3, (52 - tw) // 2)
            oy = y0 + max(th + 6, 44)
            cv2.putText(frame, rank, (ox, oy), font, scale, ink, 2, cv2.LINE_AA)

    draw_cards(dealer_cards, base_x=845, base_y=275)
    draw_cards(seat4_cards, base_x=885, base_y=755, glare=glare_seat4)

    ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    assert ok
    return encoded.tobytes()


TEST_CALIBRATION = {
    "studio": "evolution",
    "dealer_roi": {"x": 0.43, "y": 0.24, "w": 0.14, "h": 0.13},
    "seats_roi": [
        {
            "seat_index": 4,
            "seat_id": "seat_4",
            "cards_roi": {"x": 0.45, "y": 0.68, "w": 0.12, "h": 0.13},
            "nickname_roi": {"x": 0.45, "y": 0.815, "w": 0.10, "h": 0.04},
        }
    ],
}


def test_ocr_achieves_98_pct_plus_accuracy_across_all_ranks_and_red7(tmp_path):
    rec = TemplateCardRecognizer(templates_root=tmp_path / "templates")
    pipe = RamOnlyVisionPipeline(recognizer=rec, confidence_threshold=0.75, stability_frames=2)

    correct = 0
    total = 0

    for rank in VALID_RANKS:
        colors = ("red", "black") if rank == "7" else ("black",)
        for col in colors:
            pipe.reset_round_tracking()
            frame_bytes = _make_synthetic_1080p_table(
                dealer_cards=[("A", "black")],
                seat4_cards=[(rank, col)],
                studio="evolution",
            )
            # Frame 1 -> builds stability streak
            r1 = pipe.process_frame_bytes(frame_bytes, TEST_CALIBRATION)
            assert r1.confirmed_cards == []
            # Frame 2 -> confirms cards
            r2 = pipe.process_frame_bytes(frame_bytes, TEST_CALIBRATION)
            # Frame 3 -> must NOT duplicate already committed cards
            r3 = pipe.process_frame_bytes(frame_bytes, TEST_CALIBRATION)
            assert r3.confirmed_cards == []

            seat4_hits = [c for c in r2.confirmed_cards if c["seat_id"] == "seat_4"]
            total += 1
            if seat4_hits and seat4_hits[0]["rank"] == rank:
                if rank != "7" or seat4_hits[0]["color"] == col:
                    correct += 1

    accuracy = correct / float(total)
    assert accuracy >= 0.98, f"OCR accuracy {accuracy:.1%} below 98% ({correct}/{total})"


def test_glare_occlusion_triggers_low_confidence_pause_guardrail(tmp_path):
    rec = TemplateCardRecognizer(templates_root=tmp_path / "templates")
    pipe = RamOnlyVisionPipeline(
        recognizer=rec,
        confidence_threshold=0.80,
        stability_frames=2,
        uncertain_alert_frames=4,
    )

    glare_bytes = _make_synthetic_1080p_table(
        dealer_cards=[("10", "black")],
        seat4_cards=[("6", "black")],
        glare_seat4=True,
    )
    # Transient glare holds only seat_4 without pausing the table; dealer still counts
    r1 = pipe.process_frame_bytes(glare_bytes, TEST_CALIBRATION)
    assert pipe.paused is False
    assert "seat_4" in r1.uncertain_seats
    assert r1.low_confidence_alert is None

    r2 = pipe.process_frame_bytes(glare_bytes, TEST_CALIBRATION)
    assert pipe.paused is False
    assert any(c["seat_id"] == "dealer" and c["rank"] == "10" for c in r2.confirmed_cards)
    assert not any(c["seat_id"] == "seat_4" for c in r2.confirmed_cards)

    # Sustained glare/occlusion emits per-seat SEAT_UNCERTAIN without table-wide pause
    alert = None
    for _ in range(4):
        res = pipe.process_frame_bytes(glare_bytes, TEST_CALIBRATION)
        if res.low_confidence_alert is not None:
            alert = res.low_confidence_alert
    assert pipe.paused is False
    assert alert is not None
    assert alert["code"] == "SEAT_UNCERTAIN"
    assert alert["seat_id"] == "seat_4"

    # Manual clear / resume resets uncertain state cleanly
    pipe.clear_seat_uncertain("seat_4")
    pipe.resume()
    assert pipe.paused is False


def test_grab_card_template_from_roi_helper(tmp_path):
    rec = TemplateCardRecognizer(templates_root=tmp_path / "templates")
    frame_bytes = _make_synthetic_1080p_table(dealer_cards=[], seat4_cards=[("K", "red")], studio="pragmatic")
    result = rec.capture_template_from_frame(
        frame_bytes=frame_bytes,
        roi_norm=TEST_CALIBRATION["seats_roi"][0]["cards_roi"],
        studio="pragmatic",
        rank="K",
    )
    assert result["saved"] is True
    assert result["studio"] == "pragmatic"
    assert result["rank"] == "K"
    assert (tmp_path / "templates" / "pragmatic" / "K.png").exists()
