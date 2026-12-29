"""Integration tests for shoe state, Undo/edit, Wong-Out floor, Incognito/Wipe, and LAN PIN auth."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_shoe_countdown_undo_edit_and_wong_guardrail():
    with TestClient(app) as client:
        r = client.post(
            "/api/shoe/start",
            json={
                "decks": 6,
                "penetration_pct": 75.0,
                "counting_system": "hi_lo",
                "wong_out_enabled": True,
                "wong_out_threshold": -1.0,
                "incognito": True,
            },
        )
        assert r.status_code == 200
        assert r.json()["starting_cards"] == 312

        with client.websocket_connect("/ws/session") as ws:
            snap0 = ws.receive_json()
            assert snap0["cards_remaining"] == 312
            assert snap0["running_count"] == 0

            # Enter 6 -> cards_remaining 311, RC +1
            ws.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "6"})
            snap1 = ws.receive_json()
            assert snap1["cards_remaining"] == 311
            assert snap1["running_count"] == 1
            card_id = snap1["table"]["seats"]["seat_4"]["hands"][0]["cards"][0]["id"]

            # In-place edit: change 6 (+1) -> K (-1) -> RC becomes -1
            ws.send_json({"type": "edit_card", "card_event_id": card_id, "new_rank": "K"})
            snap2 = ws.receive_json()
            assert snap2["cards_remaining"] == 311
            assert snap2["running_count"] == -1

            # Undo restores 312 cards and RC 0
            ws.send_json({"type": "undo_card"})
            snap3 = ws.receive_json()
            assert snap3["cards_remaining"] == 312
            assert snap3["running_count"] == 0

            # Push count negative with 2-card ten hands across 4 rounds -> Wong Out triggers SIT_OUT
            for _ in range(4):
                ws.send_json({"type": "manual_card", "seat_id": "seat_1", "rank": "10"})
                _ = ws.receive_json()
                ws.send_json({"type": "manual_card", "seat_id": "seat_1", "rank": "10"})
                snap_neg = ws.receive_json()
                ws.send_json({"type": "new_round"})
                snap_neg = ws.receive_json()
            assert snap_neg["wong_action"] == "SIT_OUT"
            assert snap_neg["recommended_units"] == 0.0

        # Switch to Play-All (wong_out_enabled=False) -> clamps at 1 unit minimum floor
        client.post(
            "/api/shoe/start",
            json={
                "decks": 6,
                "penetration_pct": 75.0,
                "counting_system": "hi_lo",
                "wong_out_enabled": False,
                "wong_out_threshold": -1.0,
                "incognito": True,
            },
        )
        with client.websocket_connect("/ws/session") as ws:
            _ = ws.receive_json()
            for _ in range(4):
                ws.send_json({"type": "manual_card", "seat_id": "seat_1", "rank": "10"})
                _ = ws.receive_json()
                ws.send_json({"type": "manual_card", "seat_id": "seat_1", "rank": "10"})
                snap_floor = ws.receive_json()
                ws.send_json({"type": "new_round"})
                snap_floor = ws.receive_json()
            assert snap_floor["wong_action"] == "PLAY"
            assert snap_floor["recommended_units"] >= 1.0


def test_incognito_logging_and_one_click_wipe():
    with TestClient(app) as client:
        # Clean slate
        client.delete("/api/sessions")

        # 1. Incognito ON -> ending shoe logs NOTHING
        client.post("/api/shoe/start", json={"decks": 4, "incognito": True})
        res_incog = client.post("/api/shoe/end", json={"actual_net_pnl": 50.0})
        assert res_incog.json()["logged"] is False
        assert len(client.get("/api/sessions").json()["items"]) == 0

        # 2. Incognito OFF -> ending shoe logs 1 summary row
        client.post("/api/shoe/start", json={"decks": 4, "incognito": False})
        res_log = client.post("/api/shoe/end", json={"actual_net_pnl": 120.0, "notes": "Test log"})
        assert res_log.json()["logged"] is True
        sessions = client.get("/api/sessions").json()["items"]
        assert len(sessions) == 1
        assert sessions[0]["actual_net_pnl"] == 120.0

        # 3. One-click Wipe empties history immediately
        wipe_res = client.delete("/api/sessions")
        assert wipe_res.status_code == 200
        assert wipe_res.json()["vacuumed"] is True
        assert len(client.get("/api/sessions").json()["items"]) == 0


def test_lan_pin_protection_and_loopback_exemption():
    with TestClient(app) as client:
        # Enable LAN PIN from localhost
        cfg = client.post("/api/auth/pin-config", json={"enabled": True, "pin": "123456"})
        assert cfg.status_code == 200
        assert cfg.json()["pin_enabled"] is True

        # Simulated LAN request via X-Forwarded-For without token -> 401
        lan_headers = {"x-forwarded-for": "192.168.1.99"}
        unauth = client.get("/api/presets/rules", headers=lan_headers)
        assert unauth.status_code == 401

        # Wrong PIN -> 401
        bad_pin = client.post("/api/auth/verify-pin", json={"pin": "000000"}, headers=lan_headers)
        assert bad_pin.status_code == 401

        # Correct PIN -> returns signed bearer token
        good_pin = client.post("/api/auth/verify-pin", json={"pin": "123456"}, headers=lan_headers)
        assert good_pin.status_code == 200
        token = good_pin.json()["token"]

        # Token unlocks LAN REST endpoint
        authed = client.get(
            "/api/presets/rules",
            headers={**lan_headers, "authorization": f"Bearer {token}"},
        )
        assert authed.status_code == 200

        # Disable LAN PIN again cleanly
        off = client.post("/api/auth/pin-config", json={"enabled": False})
        assert off.status_code == 200
        assert off.json()["pin_enabled"] is False


def test_spoofed_forwarded_for_never_grants_loopback_and_secret_does(tmp_path, monkeypatch):
    import app.config as cfg

    monkeypatch.setattr(cfg, "PROXY_SECRET_FILE", tmp_path / "secret")
    monkeypatch.delenv("BJ_PROXY_LOOPBACK_SECRET", raising=False)
    monkeypatch.setattr(cfg, "PROXY_LOOPBACK_SECRET", "")
    (tmp_path / "secret").write_text("s3cret-value")

    # Direct loopback peer, no proxy headers -> desktop
    assert cfg.is_loopback_request("127.0.0.1", None, None) is True
    # Real LAN peer never loopback, even with a secret
    assert cfg.is_loopback_request("192.168.1.50", None, "s3cret-value") is False
    # Proxied (peer 127.0.0.1) spoofing XFF=127.0.0.1 without secret -> LAN
    assert cfg.is_loopback_request("127.0.0.1", "127.0.0.1", None) is False
    # Wrong secret -> LAN
    assert cfg.is_loopback_request("127.0.0.1", "192.168.1.50", "wrong") is False
    # Valid secret injected by Vite for a real loopback peer -> desktop
    assert cfg.is_loopback_request("127.0.0.1", "127.0.0.1", "s3cret-value") is True


def test_pin_rate_limit_and_pin_config_is_localhost_only():
    import app.config as cfg

    cfg._PIN_FAILURES.clear()
    with TestClient(app) as client:
        client.post("/api/auth/pin-config", json={"enabled": True, "pin": "654321"})
        lan = {"x-forwarded-for": "10.9.9.9"}
        codes = [
            client.post("/api/auth/verify-pin", json={"pin": "111111"}, headers=lan).status_code
            for _ in range(6)
        ]
        assert codes[:5] == [401] * 5
        assert codes[5] == 429
        # Even the right PIN is blocked while rate limited
        assert client.post("/api/auth/verify-pin", json={"pin": "654321"}, headers=lan).status_code == 429
        # LAN clients cannot reconfigure the PIN
        assert client.post("/api/auth/pin-config", json={"enabled": False}, headers=lan).status_code == 403
        client.post("/api/auth/pin-config", json={"enabled": False})
    cfg._PIN_FAILURES.clear()


def test_ws_session_lan_requires_token_4401_and_read_only_blocks_companion():
    import pytest
    from starlette.websockets import WebSocketDisconnect

    with TestClient(app) as client:
        client.post("/api/shoe/start", json={"decks": 6, "incognito": True})
        client.post("/api/auth/pin-config", json={"enabled": True, "pin": "246810"})
        lan = {"x-forwarded-for": "192.168.1.77"}

        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect("/ws/session?role=companion", headers=lan) as ws:
                ws.receive_json()
        assert exc.value.code == 4401

        token = client.post("/api/auth/verify-pin", json={"pin": "246810"}, headers=lan).json()["token"]
        with client.websocket_connect(f"/ws/session?role=companion&token={token}", headers=lan) as comp:
            snap = comp.receive_json()
            assert snap["connected_companions"] >= 1
            comp.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "6"})
            snap = comp.receive_json()
            assert snap["running_count"] == 1

            # Desktop (loopback) toggles Read-Only Companion
            with client.websocket_connect("/ws/session") as desk:
                desk.receive_json()
                desk.send_json({"type": "set_companion_read_only", "read_only": True})
                comp.receive_json()  # drain mirrored state(s)
                desk_snap = desk.receive_json()
                assert desk_snap["companion_read_only"] is True
                comp.send_json({"type": "manual_card", "seat_id": "seat_4", "rank": "6"})
                comp.send_json({"type": "ping"})
                # Companion tap ignored: desktop count remains +1
                desk.send_json({"type": "ping"})
                desk.send_json({"type": "set_companion_read_only", "read_only": False})
                final = desk.receive_json()
                assert final["running_count"] == 1
        client.post("/api/auth/pin-config", json={"enabled": False})


def test_is_loopback_request_recognizes_all_loopback_forms(tmp_path, monkeypatch):
    from app import config

    monkeypatch.setenv('BJ_PROXY_LOOPBACK_SECRET', 'abc123')
    for host in ('127.0.0.1', '::1', 'localhost', '::ffff:127.0.0.1'):
        assert config.is_loopback_request(host, None, None)
        # Vite proxy: loopback peer + X-Forwarded-For + correct secret
        assert config.is_loopback_request(host, '127.0.0.1', 'abc123')
        # Wrong secret or spoofed XFF without secret is not local
        assert not config.is_loopback_request(host, '127.0.0.1', 'wrong')
        assert not config.is_loopback_request(host, '10.0.0.5', None)
    assert not config.is_loopback_request('192.168.1.20', None, 'abc123')
    assert not config.is_loopback_request(None, None, None)


def test_proxy_loopback_secret_persists_without_rotating_existing_file(tmp_path, monkeypatch):
    from app import config

    monkeypatch.delenv('BJ_PROXY_LOOPBACK_SECRET', raising=False)
    monkeypatch.setattr(config, 'PROXY_LOOPBACK_SECRET', '')
    secret_file = tmp_path / '.proxy_loopback_secret'
    monkeypatch.setattr(config, 'PROXY_SECRET_FILE', secret_file)

    first = config.get_proxy_loopback_secret()
    assert len(first) == 64
    assert secret_file.exists()
    # Subsequent reads reuse the exact same file secret so Vite and FastAPI stay aligned
    assert config.get_proxy_loopback_secret() == first
    assert config.is_loopback_request('127.0.0.1', '127.0.0.1', first)
