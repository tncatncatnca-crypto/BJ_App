"""Task 4 tests: POST /api/math/baseline (<50ms), 422 validation, TC/RC ramps, and Wong-Out vs 1-Unit Floor."""
from __future__ import annotations

import math
import time

from fastapi.testclient import TestClient

from app.main import app

BASE_PAYLOAD = {
    "decks": 6,
    "penetration_pct": 80.0,
    "h17": False,
    "das": True,
    "late_surrender": False,
    "bj_payout": "3:2",
    "peek_rule": "us_peek",
    "rsa": False,
    "max_split_hands": 4,
    "counting_system": "hi_lo",
    "bankroll": 10000.0,
    "unit_size": 25.0,
    "hands_per_hour": 100,
    "wong_out_enabled": True,
    "wong_out_threshold": -2.0,
    "bet_ramp": [
        {"min_count": -99, "units": 1},
        {"min_count": 1, "units": 2},
        {"min_count": 2, "units": 4},
        {"min_count": 3, "units": 6},
        {"min_count": 4, "units": 8},
        {"min_count": 5, "units": 12},
    ],
}


def test_post_baseline_math_latency_and_rule_penetration_sensitivity():
    with TestClient(app) as client:
        t0 = time.perf_counter()
        r_good = client.post("/api/math/baseline", json=BASE_PAYLOAD)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        assert r_good.status_code == 200
        assert dt_ms < 50.0, f"Baseline REST took {dt_ms:.1f}ms (expected < 50ms)"

        good = r_good.json()
        assert good["ev_per_hour"] > 0.0
        assert 0.0 < good["ror_pct"] < 50.0
        assert good["count_mode"] == "true_count"
        for k in ("base_house_edge_pct", "ev_per_hour", "ror_pct", "avg_bet", "play_rate_pct"):
            assert not math.isnan(good[k])

        # S17 -> H17 lowers EV/hr and raises RoR
        h17 = client.post("/api/math/baseline", json={**BASE_PAYLOAD, "h17": True}).json()
        assert h17["ev_per_hour"] < good["ev_per_hour"]
        assert h17["ror_pct"] > good["ror_pct"]

        # Penetration 80% -> 65% lowers EV/hr and raises RoR
        pen65 = client.post("/api/math/baseline", json={**BASE_PAYLOAD, "penetration_pct": 65.0}).json()
        assert pen65["ev_per_hour"] < good["ev_per_hour"]
        assert pen65["ror_pct"] > good["ror_pct"]

        # 3:2 -> 6:5 destroys edge -> negative EV/hr and 100% RoR
        bj65 = client.post("/api/math/baseline", json={**BASE_PAYLOAD, "bj_payout": "6:5"}).json()
        assert bj65["ev_per_hour"] < 0.0
        assert bj65["ror_pct"] == 100.0

        # KO Running Count ramp returns running_count mode and positive EV/hr
        ko_payload = {
            **BASE_PAYLOAD,
            "counting_system": "ko",
            "wong_out_threshold": -18.0,
            "bet_ramp": [
                {"min_count": -99, "units": 1},
                {"min_count": -4, "units": 2},
                {"min_count": -2, "units": 4},
                {"min_count": 0, "units": 6},
                {"min_count": 2, "units": 8},
                {"min_count": 4, "units": 12},
            ],
        }
        r_ko = client.post("/api/math/baseline", json=ko_payload)
        assert r_ko.status_code == 200
        assert r_ko.json()["count_mode"] == "running_count"
        assert r_ko.json()["ev_per_hour"] > 0.0


def test_post_baseline_math_422_validation_for_invalid_inputs_and_non_monotonic_ramp():
    with TestClient(app) as client:
        # Invalid bankroll (0 and -100) -> 422
        assert client.post("/api/math/baseline", json={**BASE_PAYLOAD, "bankroll": 0}).status_code == 422
        assert client.post("/api/math/baseline", json={**BASE_PAYLOAD, "bankroll": -100}).status_code == 422

        # Invalid penetration outside 50..85 -> 422
        assert client.post("/api/math/baseline", json={**BASE_PAYLOAD, "penetration_pct": 45.0}).status_code == 422
        assert client.post("/api/math/baseline", json={**BASE_PAYLOAD, "penetration_pct": 90.0}).status_code == 422

        # Non-monotonic bet ramp (units decrease from 6 at TC+2 to 2 at TC+3) -> 422
        non_monotonic = [
            {"min_count": -99, "units": 1},
            {"min_count": 1, "units": 4},
            {"min_count": 2, "units": 6},
            {"min_count": 3, "units": 2},
        ]
        res_nm = client.post("/api/math/baseline", json={**BASE_PAYLOAD, "bet_ramp": non_monotonic})
        assert res_nm.status_code == 422
        assert "monotonic" in res_nm.text.lower()

        # Non-ascending min_count thresholds -> 422
        dup_thresholds = [
            {"min_count": -99, "units": 1},
            {"min_count": 2, "units": 4},
            {"min_count": 2, "units": 6},
        ]
        assert client.post("/api/math/baseline", json={**BASE_PAYLOAD, "bet_ramp": dup_thresholds}).status_code == 422


def test_live_wong_out_vs_one_unit_minimum_floor_guardrail():
    with TestClient(app) as client:
        # 1. Wong Out <= -2.0 -> dropping TC to -2.5 triggers SIT_OUT and 0 units
        client.post(
            "/api/shoe/start",
            json={
                "decks": 6,
                "penetration_pct": 75.0,
                "counting_system": "hi_lo",
                "unit_size": 25.0,
                "wong_out_enabled": True,
                "wong_out_threshold": -2.0,
                "incognito": True,
            },
        )
        with client.websocket_connect("/ws/session") as ws:
            _ = ws.receive_json()
            # Deal 15 tens across 8 rounds -> RC = -15, ~5.7 decks left -> TC ~ -2.63 <= -2.0
            for _ in range(8):
                ws.send_json({"type": "manual_card", "seat_id": "seat_1", "rank": "10"})
                _ = ws.receive_json()
                ws.send_json({"type": "manual_card", "seat_id": "seat_1", "rank": "K"})
                snap = ws.receive_json()
                ws.send_json({"type": "new_round"})
                snap = ws.receive_json()

            assert snap["true_count"] <= -2.0
            assert snap["wong_action"] == "SIT_OUT"
            assert snap["recommended_units"] == 0.0
            assert snap["recommended_bet"] == 0.0

        # 2. Play All / 1-Unit Minimum Floor -> at TC <= -2.5, locks strictly at 1 unit ($25), never 0
        client.post(
            "/api/shoe/start",
            json={
                "decks": 6,
                "penetration_pct": 75.0,
                "counting_system": "hi_lo",
                "unit_size": 25.0,
                "wong_out_enabled": False,
                "wong_out_threshold": -2.0,
                "bet_ramp": [{"min_count": -99, "units": 0}, {"min_count": 1, "units": 2}],
                "incognito": True,
            },
        )
        with client.websocket_connect("/ws/session") as ws:
            _ = ws.receive_json()
            for _ in range(8):
                ws.send_json({"type": "manual_card", "seat_id": "seat_1", "rank": "10"})
                _ = ws.receive_json()
                ws.send_json({"type": "manual_card", "seat_id": "seat_1", "rank": "K"})
                snap_floor = ws.receive_json()
                ws.send_json({"type": "new_round"})
                snap_floor = ws.receive_json()

            assert snap_floor["true_count"] <= -2.0
            assert snap_floor["wong_action"] == "PLAY"
            assert snap_floor["recommended_units"] == 1.0
            assert snap_floor["recommended_bet"] == 25.0
