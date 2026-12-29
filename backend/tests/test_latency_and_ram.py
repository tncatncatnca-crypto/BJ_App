"""Latency benchmarks (< 300-500 ms) and RAM-only zero-disk-write verification tests."""
from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import DATA_DIR
from app.main import app
from tests.test_vision_accuracy import _make_synthetic_1080p_table


def test_ws_manual_card_latency_under_500ms():
    latencies_ms = []
    with TestClient(app) as client:
        client.post("/api/shoe/start", json={"decks": 6, "counting_system": "hi_lo", "incognito": True})
        with client.websocket_connect("/ws/session") as ws:
            _ = ws.receive_json()  # initial snapshot
            ranks = ["2", "3", "4", "5", "6", "10", "K", "A", "9", "7"] * 5
            for idx, r in enumerate(ranks):
                t0 = time.perf_counter()
                ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": r})
                snap = ws.receive_json()
                dt = (time.perf_counter() - t0) * 1000.0
                latencies_ms.append(dt)
                assert snap["type"] == "shoe_state"
                if idx % 2 == 1:
                    ws.send_json({"type": "new_round"})
                    _ = ws.receive_json()

    latencies_ms.sort()
    p95 = latencies_ms[int(len(latencies_ms) * 0.95)]
    p99 = latencies_ms[-1]
    assert p95 < 300.0, f"p95 manual card latency {p95:.1f}ms exceeded 300ms"
    assert p99 < 500.0, f"p99 manual card latency {p99:.1f}ms exceeded 500ms"


def test_ws_vision_frame_latency_and_zero_disk_writes():
    frame_bytes = _make_synthetic_1080p_table(dealer_cards=[("10", "black")], seat4_cards=[("6", "black")])
    image_exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

    def list_images(root: Path) -> set:
        if not root.exists():
            return set()
        return {
            str(p)
            for p in root.rglob("*")
            if p.is_file() and p.suffix.lower() in image_exts
        }

    before_data = list_images(DATA_DIR)
    before_tmp = {str(p) for p in Path("/tmp").glob("*") if p.is_file() and p.suffix.lower() in image_exts}

    latencies_ms = []
    with TestClient(app) as client:
        client.post("/api/shoe/start", json={"decks": 8, "counting_system": "hi_lo", "incognito": True})
        with client.websocket_connect("/ws/vision?calibration_id=cal-evo-1080p") as ws:
            for _ in range(15):
                t0 = time.perf_counter()
                ws.send_bytes(frame_bytes)
                ack = ws.receive_json()
                dt = (time.perf_counter() - t0) * 1000.0
                latencies_ms.append(dt)
                assert ack["type"] == "frame_ack"

    after_data = list_images(DATA_DIR)
    after_tmp = {str(p) for p in Path("/tmp").glob("*") if p.is_file() and p.suffix.lower() in image_exts}

    assert after_data == before_data, f"Unexpected image files written under data/: {after_data - before_data}"
    assert after_tmp == before_tmp, f"Unexpected image files written under /tmp: {after_tmp - before_tmp}"

    latencies_ms.sort()
    p95 = latencies_ms[int(len(latencies_ms) * 0.95)]
    assert p95 < 300.0, f"p95 vision frame latency {p95:.1f}ms exceeded 300ms"
