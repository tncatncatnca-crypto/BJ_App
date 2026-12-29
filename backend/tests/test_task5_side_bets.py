"""Task 5 tests: live side-bet PASS / +EV BET badges and custom paytable overrides."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.math.side_bets import (
    DEFAULT_21_PLUS_3,
    DEFAULT_PERFECT_PAIRS,
    compute_insurance_edge,
    compute_perfect_pairs_edge,
)

START = {
    "decks": 6,
    "penetration_pct": 75.0,
    "counting_system": "hi_lo",
    "unit_size": 25.0,
    "incognito": True,
}


def test_default_paytables_match_spec():
    assert DEFAULT_PERFECT_PAIRS == {"perfect": 25.0, "colored": 12.0, "mixed": 6.0}
    assert DEFAULT_21_PLUS_3 == {
        "suited_trips": 100.0,
        "straight_flush": 40.0,
        "three_of_a_kind": 30.0,
        "straight": 10.0,
        "flush": 5.0,
    }


def test_insurance_flips_when_tens_exceed_one_third():
    fresh = {r: 24 for r in ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]}
    assert compute_insurance_edge(fresh)["status"] == "PASS"
    rich = dict(fresh)
    for r in ["2", "3", "4", "5", "6"]:
        rich[r] = 0
    assert compute_insurance_edge(rich)["status"] == "+EV BET"


def test_custom_perfect_pairs_payouts_lower_threshold():
    fresh = {r: 24 for r in ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]}
    assert compute_perfect_pairs_edge(fresh, DEFAULT_PERFECT_PAIRS)["status"] == "PASS"
    boosted = {"perfect": 60.0, "colored": 25.0, "mixed": 12.0}
    assert compute_perfect_pairs_edge(fresh, boosted)["status"] == "+EV BET"


def test_live_snapshot_side_bets_start_pass_and_custom_paytable_applies():
    with TestClient(app) as client:
        client.post("/api/shoe/start", json=START)
        with client.websocket_connect("/ws/session") as ws:
            snap = ws.receive_json()
            for key in ("insurance", "twenty_one_plus_three", "perfect_pairs"):
                assert snap["side_bets"][key]["status"] == "PASS"

        client.post(
            "/api/shoe/start",
            json={**START, "perfect_pairs": {"perfect": 60.0, "colored": 25.0, "mixed": 12.0}},
        )
        with client.websocket_connect("/ws/session") as ws:
            snap = ws.receive_json()
            assert snap["side_bets"]["perfect_pairs"]["status"] == "+EV BET"


def test_live_insurance_flips_after_low_cards_leave_shoe():
    with TestClient(app) as client:
        client.post("/api/shoe/start", json=START)
        with client.websocket_connect("/ws/session") as ws:
            snap = ws.receive_json()
            # Two low cards per round keeps the box live (no bust/terminal lock)
            for i in range(35):
                for rank in (["2", "3"], ["4", "5"], ["6", "2"], ["3", "4"], ["5", "6"])[i % 5]:
                    ws.send_json({"type": "manual_card", "seat_id": "seat_1", "rank": rank})
                    snap = ws.receive_json()
                ws.send_json({"type": "new_round"})
                snap = ws.receive_json()
            assert snap["true_count"] >= 3.0
            assert snap["side_bets"]["insurance"]["status"] == "+EV BET"
