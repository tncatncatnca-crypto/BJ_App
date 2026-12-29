"""Multi-client WebSocket broadcast hub for /ws/session and RAM-only /ws/vision."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from fastapi import WebSocket

from app.session.shoe_manager import ShoeManager
from app.vision.pipeline import RamOnlyVisionPipeline


@dataclass
class _ClientConn:
    ws: WebSocket
    is_companion: bool


class SessionHub:
    """Coordinates authoritative shoe state, WebSocket broadcasts, and vision frames."""

    def __init__(self) -> None:
        self.shoe = ShoeManager()
        self.vision = RamOnlyVisionPipeline()
        self.vision_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="bj-vision")
        self._clients: List[_ClientConn] = []
        self._lock = asyncio.Lock()

    def _update_companion_count(self) -> None:
        self.shoe.connected_companions = sum(1 for c in self._clients if c.is_companion)

    async def connect(self, ws: WebSocket, is_companion: bool) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.append(_ClientConn(ws=ws, is_companion=is_companion))
            self._update_companion_count()
        await self.broadcast_state()

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients = [c for c in self._clients if c.ws is not ws]
            self._update_companion_count()
        await self.broadcast_state()

    async def broadcast_json(self, payload: Dict[str, Any]) -> None:
        dead: List[WebSocket] = []
        for client in list(self._clients):
            try:
                await client.ws.send_json(payload)
            except Exception:
                dead.append(client.ws)
        if dead:
            async with self._lock:
                self._clients = [c for c in self._clients if c.ws not in dead]
                self._update_companion_count()

    async def broadcast_state(self) -> Dict[str, Any]:
        snap = self.shoe.build_snapshot()
        await self.broadcast_json(snap)
        return snap

    async def broadcast_ocr_alert(self, alert: Dict[str, Any]) -> None:
        payload = {"type": "ocr_alert", **alert}
        await self.broadcast_json(payload)

    async def handle_session_message(self, msg: Dict[str, Any], is_companion: bool) -> None:
        """Process an incoming JSON command on /ws/session and broadcast updated state."""
        mtype = msg.get("type", "")
        if mtype == "ping":
            return

        # Enforce optional companion read-only toggle on mutating commands
        mutating = {
            "manual_card", "undo_card", "edit_card", "new_round",
            "new_shoe", "toggle_active_seat", "toggle_my_box",
            "add_split_hand", "select_hand", "resume_ocr", "pause_ocr",
        }
        if is_companion and self.shoe.companion_read_only and mtype in mutating:
            return

        if mtype == "manual_card":
            seat_id = str(msg.get("seat_id", self.shoe.active_my_seat))
            rank = str(msg["rank"])
            color = msg.get("color")
            suit = msg.get("suit")
            hand_index = msg.get("hand_index")
            source = "tablet_manual" if is_companion else str(msg.get("source", "desktop_manual"))
            self.shoe.add_card(seat_id=seat_id, rank=rank, color=color, hand_index=hand_index, source=source, suit=suit)
            self.vision.clear_seat_uncertain(seat_id)
            await self.broadcast_state()
        elif mtype == "undo_card":
            self.shoe.undo_last_card()
            await self.broadcast_state()
        elif mtype == "edit_card":
            self.shoe.edit_card(
                card_event_id=str(msg["card_event_id"]),
                new_rank=msg.get("new_rank"),
                new_color=msg.get("new_color"),
                delete=bool(msg.get("delete", False)),
            )
            await self.broadcast_state()
        elif mtype == "new_round":
            self.vision.reset_round_tracking()
            self.shoe.clear_round()
            await self.broadcast_state()
        elif mtype == "new_shoe":
            self.vision.reset_all()
            self.shoe.start_new_shoe(
                config=self.shoe.config,
                incognito=self.shoe.incognito,
                active_seats=list(self.shoe.active_seats),
                my_seats=list(self.shoe.my_seats),
            )
            await self.broadcast_state()
        elif mtype == "toggle_active_seat":
            self.shoe.toggle_active_seat(str(msg["seat_id"]))
            await self.broadcast_state()
        elif mtype == "toggle_my_box":
            self.shoe.toggle_my_seat(str(msg["seat_id"]))
            await self.broadcast_state()
        elif mtype == "add_split_hand":
            self.shoe.add_split_hand(str(msg.get("seat_id", self.shoe.active_my_seat)))
            await self.broadcast_state()
        elif mtype == "select_hand":
            self.shoe.select_active_hand(str(msg["seat_id"]), int(msg.get("hand_index", 0)))
            await self.broadcast_state()
        elif mtype == "resume_ocr":
            self.vision.resume()
            self.shoe.ocr_state = "RUNNING"
            await self.broadcast_state()
        elif mtype == "pause_ocr":
            self.vision.paused = True
            self.shoe.ocr_state = "PAUSED"
            await self.broadcast_state()
        elif mtype == "set_ocr_manual":
            self.vision.reset_all()
            self.shoe.ocr_state = "MANUAL"
            await self.broadcast_state()
        elif mtype == "set_incognito":
            self.shoe.set_incognito(bool(msg.get("enabled", False)))
            await self.broadcast_state()
        elif mtype == "set_companion_read_only":
            if not is_companion:
                self.shoe.set_companion_read_only(bool(msg.get("read_only", False)))
                await self.broadcast_state()

    async def process_vision_frame(
        self,
        frame_bytes: bytes,
        calibration: Dict[str, Any],
        force_nickname_scan: bool = False,
        include_debug: bool = False,
    ) -> Dict[str, Any]:
        """Process one binary frame strictly in RAM and update/broadcast shoe state if cards confirm."""
        # Run CPU-bound OpenCV/RapidOCR sequentially in a dedicated 1-worker executor (zero thread contention)
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            self.vision_executor,
            self.vision.process_frame_bytes,
            frame_bytes,
            calibration,
            self.shoe.config.player_nickname,
            force_nickname_scan,
            include_debug,
            self.shoe.active_my_seat,
        )

        self.shoe.ocr_latency_ms = result.process_ms
        if result.avg_confidence > 0.0:
            self.shoe.ocr_confidence = result.avg_confidence
        self.shoe.ocr_state = "PAUSED" if self.vision.paused else "RUNNING"

        state_changed = False
        if result.round_cleared:
            self.shoe.clear_round()
            state_changed = True

        if result.nickname_checked:
            if self.shoe.update_nicknames(result.nickname_seat_map, result.matched_my_seats, True):
                state_changed = True

        for card in result.confirmed_cards:
            try:
                self.shoe.add_card(
                    seat_id=str(card["seat_id"]),
                    rank=str(card["rank"]),
                    color=card.get("color"),  # type: ignore
                    suit=card.get("suit"),  # type: ignore
                    source="ocr",
                )
                state_changed = True
            except ValueError:
                continue

        if result.low_confidence_alert is not None:
            state_changed = True
            await self.broadcast_ocr_alert(result.low_confidence_alert)

        if state_changed or (result.seq % 5 == 0):
            await self.broadcast_state()

        ack: Dict[str, Any] = {
            "type": "frame_ack",
            "seq": result.seq,
            "process_ms": result.process_ms,
            "confirmed_cards": result.confirmed_cards,
            "nickname_seat_map": result.nickname_seat_map,
            "paused": self.vision.paused,
            "uncertain_seats": result.uncertain_seats,
        }
        if result.debug_overlay is not None:
            ack["debug"] = result.debug_overlay
        if result.updated_calibration is not None:
            ack["_updated_calibration"] = result.updated_calibration
        return ack

    async def apply_auto_detection(self, det: Dict[str, Any]) -> bool:
        """Apply auto-detected occupied seats and matched/discovered player nickname to live shoe state."""
        changed = False
        occupied = [str(s) for s in det.get("occupied_seats", []) if s]
        matched = [str(s) for s in det.get("matched_my_seats", []) if s]
        seat_map = {str(k): str(v) for k, v in (det.get("nickname_seat_map") or {}).items()}
        det_nick = str(det.get("detected_nickname") or "").strip()

        if det_nick and not self.shoe.config.player_nickname.strip():
            self.shoe.config.player_nickname = det_nick
            changed = True

        if occupied:
            merged_active = sorted(
                set(self.shoe.active_seats) | set(occupied),
                key=lambda s: int(s.split("_")[1]) if "_" in s and s.split("_")[1].isdigit() else 99,
            )
            if merged_active != self.shoe.active_seats:
                self.shoe.active_seats = merged_active
                changed = True

        if seat_map or matched:
            self.vision.mark_nickname_scan_result(matched)
            if self.shoe.update_nicknames(seat_map, matched, True):
                changed = True
        return changed


# Process-wide authoritative hub instance
hub = SessionHub()
