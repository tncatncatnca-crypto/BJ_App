"""Manual-mode guard: a rank with 0 copies left cannot be added; Undo still works."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_rank_exhaustion_blocks_card_but_undo_works():
    decks = 4
    with TestClient(app) as client:
        client.post("/api/shoe/start", json={"decks": decks, "incognito": True})
        with client.websocket_connect("/ws/session") as ws:
            ws.receive_json()
            seats = ["seat_1", "seat_2", "seat_3", "seat_4", "seat_5", "seat_6", "seat_7"]
            snap = None
            for i in range(4 * decks + 3):  # 3 extra attempts beyond the 16 aces
                ws.send_json({"type": "manual_card", "seat_id": "dealer" if i % 2 else seats[i % 7], "rank": "A"})
                snap = ws.receive_json()
                if i % 5 == 4:
                    ws.send_json({"type": "new_round"})
                    snap = ws.receive_json()
            assert snap["rank_counts"]["A"] == 0
            assert snap["cards_remaining"] == decks * 52 - 4 * decks
            ws.send_json({"type": "undo_card"})
            snap = ws.receive_json()
            assert snap["rank_counts"]["A"] == 1
