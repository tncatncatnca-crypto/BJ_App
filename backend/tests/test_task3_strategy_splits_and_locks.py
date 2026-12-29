"""Task 3 tests: Basic Strategy, deviations across 6 systems, splits, RSA, ENHC, multi-box, and Bust lock."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import STRATEGY_TABLES_DIR
from app.main import app
from app.math.strategy import compute_turn_decision, ensure_strategy_tables_json


def test_strategy_json_tables_exist_and_cover_all_six_systems():
    bs_data, dev_data = ensure_strategy_tables_json()
    assert (STRATEGY_TABLES_DIR / "basic_strategy.json").exists()
    assert (STRATEGY_TABLES_DIR / "deviations.json").exists()
    assert set(dev_data.keys()) == {"hi_lo", "wong_halves", "zen", "ko", "tko", "red_7"}
    assert "s17_das_us_peek_nols" in bs_data
    assert "s17_das_enhc_nols" in bs_data

    # Every counting system flips 16 vs 10 from HIT to STAND at high count (no surrender)
    for sys_id in ("hi_lo", "wong_halves", "zen", "ko", "tko", "red_7"):
        dec = compute_turn_decision(
            cards=["10", "6"],
            dealer_upcard="10",
            counting_system=sys_id,
            running_count=6.0,
            true_count=3.0,
            late_surrender=False,
        )
        assert dec["basic_strategy"] == "HIT"
        assert dec["deviation_active"] is True
        assert dec["final_decision"] == "STAND"


def test_bust_lock_blocks_extra_cards_while_preserving_undo_and_edit():
    with TestClient(app) as client:
        client.post("/api/shoe/start", json={"decks": 6, "counting_system": "hi_lo", "incognito": True})
        with client.websocket_connect("/ws/session") as ws:
            _ = ws.receive_json()

            # Deal Dealer 10, Seat 4: 10 + 6 + 9 = 25 (BUST)
            ws.send_json({"type": "manual_card", "seat_id": "dealer", "rank": "10"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "10"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "6"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "9"})
            busted = ws.receive_json()

            hand = busted["table"]["seats"]["seat_4"]["hands"][0]
            assert hand["total"] == 25
            assert hand["is_busted"] is True
            assert hand["is_locked"] is True
            assert busted["decision"]["final_decision"] == "BUST"
            cards_before = busted["cards_remaining"]
            rc_before = busted["running_count"]

            # Attempt to deal another card ('5') to busted Seat 4 -> ignored cleanly!
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "5"})
            after_locked = ws.receive_json()
            assert after_locked["cards_remaining"] == cards_before
            assert after_locked["running_count"] == rc_before
            assert len(after_locked["table"]["seats"]["seat_4"]["hands"][0]["cards"]) == 3

            # Edit the bust card ('9' -> '4') in place -> total 20, unlocked!
            nine_id = hand["cards"][2]["id"]
            ws.send_json({"type": "edit_card", "card_event_id": nine_id, "new_rank": "4"})
            edited = ws.receive_json()
            assert edited["table"]["seats"]["seat_4"]["hands"][0]["total"] == 20
            assert edited["table"]["seats"]["seat_4"]["hands"][0]["is_busted"] is False
            assert edited["decision"]["final_decision"] == "STAND"

            # Undo pops the last card ('4'), restoring [10, 6] = 16
            ws.send_json({"type": "undo_card"})
            undone = ws.receive_json()
            assert undone["table"]["seats"]["seat_4"]["hands"][0]["total"] == 16
            assert undone["table"]["seats"]["seat_4"]["hands"][0]["is_locked"] is False


def test_multi_box_selection_and_focus_switching():
    with TestClient(app) as client:
        client.post("/api/shoe/start", json={"decks": 6, "counting_system": "hi_lo", "incognito": True})
        with client.websocket_connect("/ws/session") as ws:
            s0 = ws.receive_json()
            assert s0["table"]["my_seats"] == ["seat_4"]

            # Mark Seat 2 AND Seat 6 simultaneously alongside Seat 4
            ws.send_json({"type": "toggle_my_box", "seat_id": "seat_2"})
            _ = ws.receive_json()
            ws.send_json({"type": "toggle_my_box", "seat_id": "seat_6"})
            s_multi = ws.receive_json()
            assert s_multi["table"]["my_seats"] == ["seat_2", "seat_4", "seat_6"]

            # Deal Dealer 10, Seat 2 -> 11 (DOUBLE), Seat 6 -> 16 (HIT at TC 0? No, TC=0 -> STAND!)
            ws.send_json({"type": "manual_card", "seat_id": "dealer", "rank": "10"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_2", "rank": "6"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_2", "rank": "5"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_6", "rank": "9"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_6", "rank": "8"})
            s_dealt = ws.receive_json()

            # Focus Seat 2 -> Decision is DOUBLE (11 vs 10 under US Peek)
            ws.send_json({"type": "select_hand", "seat_id": "seat_2", "hand_index": 0})
            s_focus2 = ws.receive_json()
            assert s_focus2["decision"]["seat_id"] == "seat_2"
            assert s_focus2["decision"]["final_decision"] == "DOUBLE"

            # Focus Seat 6 -> Decision is STAND (17 vs 10)
            ws.send_json({"type": "select_hand", "seat_id": "seat_6", "hand_index": 0})
            s_focus6 = ws.receive_json()
            assert s_focus6["decision"]["seat_id"] == "seat_6"
            assert s_focus6["decision"]["final_decision"] == "STAND"


def test_split_hands_sequential_highlight_split_aces_and_enhc():
    with TestClient(app) as client:
        # 1. US Peek 8,8 vs 10 -> SPLIT -> Hand 1/2 then Hand 2/2
        client.post(
            "/api/shoe/start",
            json={
                "decks": 6,
                "counting_system": "hi_lo",
                "peek_rule": "us_peek",
                "max_split_hands": 3,
                "rsa": False,
                "incognito": True,
            },
        )
        with client.websocket_connect("/ws/session") as ws:
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "dealer", "rank": "10"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "8"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "8"})
            s_pair = ws.receive_json()
            assert s_pair["decision"]["final_decision"] == "SPLIT"
            assert s_pair["table"]["seats"]["seat_4"]["hands"][0]["can_split"] is True

            # Click + Add Split -> creates Hand 1/2 (active) and Hand 2/2
            ws.send_json({"type": "add_split_hand", "seat_id": "seat_4"})
            s_split = ws.receive_json()
            hands = s_split["table"]["seats"]["seat_4"]["hands"]
            assert len(hands) == 2
            assert hands[0]["cards"][0]["rank"] == "8" and hands[0]["is_active"] is True
            assert hands[1]["cards"][0]["rank"] == "8" and hands[1]["is_active"] is False

            # Deal 3 + 10 = 21 to Hand 1/2 -> auto-advances active highlight to Hand 2/2!
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "3"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "10"})
            s_adv = ws.receive_json()
            assert s_adv["table"]["active_hand_index"] == 1
            assert s_adv["table"]["seats"]["seat_4"]["hands"][1]["is_active"] is True

            # New round -> test Split Aces 1-card lock (rsa=False)
            ws.send_json({"type": "new_round"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "dealer", "rank": "6"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "A"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "A"})
            _ = ws.receive_json()
            ws.send_json({"type": "add_split_hand", "seat_id": "seat_4"})
            _ = ws.receive_json()

            # Draw 1 card ('5') to Hand 1/2 -> locks Hand 1/2 & auto-advances to Hand 2/2!
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "5"})
            s_ace1 = ws.receive_json()
            assert s_ace1["table"]["seats"]["seat_4"]["hands"][0]["is_locked"] is True
            assert s_ace1["table"]["active_hand_index"] == 1

            # Draw 1 card ('4') to Hand 2/2 -> locks Hand 2/2 with Split Aces 1-card STAND
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "4"})
            s_ace2 = ws.receive_json()
            assert s_ace2["table"]["seats"]["seat_4"]["hands"][1]["is_locked"] is True
            assert s_ace2["decision"]["final_decision"] == "STAND"
            assert "1-card" in (s_ace2["decision"]["deviation_rule"] or "")

            # Attempting a 3rd card on Split Aces Hand 2/2 is blocked!
            rem_before = s_ace2["cards_remaining"]
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "2"})
            s_ace_blocked = ws.receive_json()
            assert s_ace_blocked["cards_remaining"] == rem_before

        # 2. ENHC suppresses 8,8 split vs 10 and 11 double vs 10/A
        client.post(
            "/api/shoe/start",
            json={
                "decks": 6,
                "counting_system": "hi_lo",
                "peek_rule": "enhc",
                "late_surrender": False,
                "incognito": True,
            },
        )
        with client.websocket_connect("/ws/session") as ws:
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "dealer", "rank": "10"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "8"})
            _ = ws.receive_json()
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "8"})
            s_enhc = ws.receive_json()
            assert s_enhc["decision"]["final_decision"] == "HIT"
