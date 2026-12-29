"""Task 6 tests: preset/spread/paytable persistence across restarts and optional preset wipe."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

RULE = {
    "name": "T6 Preset",
    "decks": 6,
    "penetration_pct": 70.0,
    "h17": True,
    "bj_payout": "6:5",
    "counting_system": "ko",
}
SPREAD = {
    "name": "T6 spread",
    "count_mode": "running_count",
    "ramp": [{"min_count": -99, "units": 1}, {"min_count": 4, "units": 8}],
}
PAYTABLE = {
    "name": "T6 paytable",
    "studio_preset": "custom",
    "perfect_pairs": {"perfect": 40, "colored": 15, "mixed": 8},
    "twenty_one_plus_three": {
        "suited_trips": 100,
        "straight_flush": 40,
        "three_of_a_kind": 30,
        "straight": 10,
        "flush": 5,
    },
    "insurance_enabled": True,
}


def test_presets_persist_across_app_restart_and_wipe_with_presets():
    with TestClient(app) as client:
        spread = client.post("/api/presets/spreads", json=SPREAD).json()
        pt = client.post("/api/presets/side-bets", json=PAYTABLE).json()
        rule = client.post(
            "/api/presets/rules",
            json={**RULE, "bet_spread_id": spread["id"], "side_bet_paytable_id": pt["id"]},
        ).json()

    # New app lifespan == page reload / backend restart: data comes back from SQLite
    with TestClient(app) as client:
        rules = {r["id"]: r for r in client.get("/api/presets/rules").json()["items"]}
        assert rules[rule["id"]]["bj_payout"] == "6:5"
        assert rules[rule["id"]]["bet_spread_id"] == spread["id"]
        assert any(s["id"] == spread["id"] for s in client.get("/api/presets/spreads").json()["items"])
        pts = {p["id"]: p for p in client.get("/api/presets/side-bets").json()["items"]}
        assert pts[pt["id"]]["perfect_pairs"]["perfect"] == 40

        # Wipe history only keeps presets
        client.delete("/api/sessions?include_presets=false")
        assert rule["id"] in {r["id"] for r in client.get("/api/presets/rules").json()["items"]}

        # Delete via API removes it; wipe with presets removes user presets
        client.delete("/api/sessions?include_presets=true")
        assert rule["id"] not in {r["id"] for r in client.get("/api/presets/rules").json()["items"]}
