"""Task 2 tests: 4/6/8 deck counts, 6 counting systems, Red/Black 7, manual boxes, Undo, edit, and New Shoe."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.mark.parametrize(
    "decks,expected_cards",
    [(4, 208), (6, 312), (8, 416)],
)
def test_deck_selection_sets_starting_cards(decks: int, expected_cards: int):
    with TestClient(app) as client:
        resp = client.post(
            "/api/shoe/start",
            json={"decks": decks, "counting_system": "hi_lo", "incognito": True},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["starting_cards"] == expected_cards
        assert body["snapshot"]["total_cards"] == expected_cards
        assert body["snapshot"]["cards_remaining"] == expected_cards
        assert body["snapshot"]["decks_remaining"] == float(decks)


def test_systems_endpoint_exposes_all_six_systems_modes_and_ircs():
    with TestClient(app) as client:
        resp = client.get("/api/systems")
        assert resp.status_code == 200
        systems = {s["id"]: s for s in resp.json()["systems"]}
        assert set(systems.keys()) == {"hi_lo", "wong_halves", "zen", "ko", "tko", "red_7"}

        # True count vs Running count modes (PRD View 1 AC #3)
        for tc_sys in ("hi_lo", "wong_halves", "zen", "tko"):
            assert systems[tc_sys]["count_mode"] == "true_count"
        for rc_sys in ("ko", "red_7"):
            assert systems[rc_sys]["count_mode"] == "running_count"

        # Red 7 color split requirement
        assert systems["red_7"]["requires_red_7_color"] is True
        assert systems["red_7"]["red_7_tag"] == 1.0
        assert systems["red_7"]["black_7_tag"] == 0.0
        for non_red7 in ("hi_lo", "wong_halves", "zen", "ko", "tko"):
            assert systems[non_red7]["requires_red_7_color"] is False

        # Initial Running Counts on 6 decks
        assert systems["hi_lo"]["irc_by_decks"]["6"] == 0.0
        assert systems["ko"]["irc_by_decks"]["6"] == -20.0
        assert systems["tko"]["irc_by_decks"]["6"] == -24.0
        assert systems["red_7"]["irc_by_decks"]["6"] == -12.0


def test_manual_live_shoe_workflow_and_red7_reset():
    with TestClient(app) as client:
        # 1. Start 6D Hi-Lo shoe: 312/312 left (6.00 decks), RC 0, TC 0.0
        start = client.post(
            "/api/shoe/start",
            json={"decks": 6, "counting_system": "hi_lo", "incognito": True},
        )
        assert start.status_code == 200

        with client.websocket_connect("/ws/session") as ws:
            s0 = ws.receive_json()
            assert s0["cards_remaining"] == 312
            assert s0["decks_remaining"] == 6.0
            assert s0["running_count"] == 0
            assert s0["true_count"] == 0.0

            # Toggle Seat 2 as additional My Box and deal cards to Dealer, Seat 4, and Seat 1
            ws.send_json({"type": "toggle_my_box", "seat_id": "seat_2"})
            s_box = ws.receive_json()
            assert "seat_2" in s_box["table"]["my_seats"]

            ws.send_json({"type": "manual_card", "seat_id": "dealer", "rank": "10"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "10"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "6"})
            s3 = ws.receive_json()

            # 309/312 left, RC = -1 (-1 -1 +1)
            assert s3["cards_remaining"] == 309
            assert s3["running_count"] == -1
            assert s3["true_count"] < 0.0

            # Undo reverts the '6' -> 310 left, RC = -2
            ws.send_json({"type": "undo_card"})
            s_undo = ws.receive_json()
            assert s_undo["cards_remaining"] == 310
            assert s_undo["running_count"] == -2
            assert len(s_undo["table"]["seats"]["seat_4"]["hands"][0]["cards"]) == 1

            # Replace Seat 4's '10' (-1) in place with '5' (+1) -> RC goes from -2 to 0
            ten_id = s_undo["table"]["seats"]["seat_4"]["hands"][0]["cards"][0]["id"]
            ws.send_json({"type": "edit_card", "card_event_id": ten_id, "new_rank": "5"})
            s_edit = ws.receive_json()
            assert s_edit["cards_remaining"] == 310
            assert s_edit["running_count"] == 0
            assert s_edit["table"]["seats"]["seat_4"]["hands"][0]["cards"][0]["rank"] == "5"

            # Clear round preserves remaining cards (310) & RC (0) while emptying current boxes
            ws.send_json({"type": "new_round"})
            s_round = ws.receive_json()
            assert s_round["cards_remaining"] == 310
            assert s_round["running_count"] == 0
            assert s_round["table"]["dealer_cards"] == []
            assert s_round["table"]["seats"]["seat_4"]["hands"][0]["cards"] == []

        # 2. Switch to Red 7 on 6 decks (IRC = -12)
        red7_start = client.post(
            "/api/shoe/start",
            json={"decks": 6, "counting_system": "red_7", "incognito": True},
        )
        assert red7_start.status_code == 200
        assert red7_start.json()["initial_running_count"] == -12

        with client.websocket_connect("/ws/session") as ws:
            r0 = ws.receive_json()
            assert r0["requires_red_7_color"] is True
            assert r0["running_count"] == -12
            assert r0["cards_remaining"] == 312

            # Red 7 (+1) -> RC = -11; Black 7 (0) -> RC stays -11
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "7", "color": "red"})
            r1 = ws.receive_json()
            assert r1["running_count"] == -11
            assert r1["cards_remaining"] == 311

            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "7", "color": "black"})
            r2 = ws.receive_json()
            assert r2["running_count"] == -11
            assert r2["cards_remaining"] == 310

            # New Shoe / Reset (Shift+R) -> full 312 cards and Red 7 IRC (-12)
            ws.send_json({"type": "new_shoe"})
            r_reset = ws.receive_json()
            assert r_reset["cards_remaining"] == 312
            assert r_reset["decks_remaining"] == 6.0
            assert r_reset["running_count"] == -12
            assert r_reset["table"]["seats"]["seat_4"]["hands"][0]["cards"] == []
