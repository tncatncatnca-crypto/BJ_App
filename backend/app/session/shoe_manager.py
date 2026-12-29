"""Single authoritative in-memory shoe manager with event-sourced Undo/edit and live math."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.db.database import utc_now_iso
from app.math.baseline import (
    compute_base_house_edge_pct,
    compute_live_edge_pct,
    compute_remaining_shoe_ev,
    lookup_bet_units,
)
from app.math.counting import (
    VALID_RANKS,
    compute_decks_remaining,
    compute_true_count,
    get_system_spec,
    normalize_rank,
)
from app.math.side_bets import (
    DEFAULT_21_PLUS_3,
    DEFAULT_PERFECT_PAIRS,
    compute_all_side_bets,
)
from app.math.strategy import compute_turn_decision, evaluate_hand


@dataclass
class CardEvent:
    id: str
    round_num: int
    seat_id: str  # 'dealer' or 'seat_1'..'seat_7'
    hand_index: int
    rank: str
    color: Optional[str]  # 'red' | 'black' | None
    source: str  # 'ocr' | 'desktop_manual' | 'tablet_manual'
    suit: Optional[str] = None  # 'S' | 'H' | 'D' | 'C' | None


@dataclass
class ShoeConfig:
    decks: int = 8
    penetration_pct: float = 75.0
    h17: bool = False
    das: bool = True
    late_surrender: bool = False
    bj_payout: str = "3:2"
    peek_rule: str = "us_peek"
    rsa: bool = False
    max_split_hands: int = 4
    counting_system: str = "hi_lo"
    bankroll: float = 10000.0
    unit_size: float = 25.0
    hands_per_hour: int = 100
    wong_out_enabled: bool = True
    wong_out_threshold: float = -2.0
    player_nickname: str = ""
    bet_ramp: List[Dict[str, float]] = field(default_factory=lambda: [
        {"min_count": -99, "units": 1},
        {"min_count": 1, "units": 2},
        {"min_count": 2, "units": 4},
        {"min_count": 3, "units": 6},
        {"min_count": 4, "units": 8},
        {"min_count": 5, "units": 12},
    ])
    perfect_pairs_paytable: Dict[str, float] = field(default_factory=lambda: dict(DEFAULT_PERFECT_PAIRS))
    twenty_one_plus_three_paytable: Dict[str, float] = field(default_factory=lambda: dict(DEFAULT_21_PLUS_3))
    insurance_enabled: bool = True
    calibration_id: str = "cal-evo-1080p"
    ruleset_name: str = "Evolution 8D S17 DAS 3:2"


class ShoeManager:
    """Holds the active live shoe in RAM and produces compact authoritative snapshots."""

    def __init__(self) -> None:
        self.shoe_id: str = f"shoe-{uuid.uuid4().hex[:8]}"
        self.started_at: str = utc_now_iso()
        self.version: int = 1
        self.incognito: bool = False
        self.config: ShoeConfig = ShoeConfig()

        # Table & Round State
        self.round_num: int = 1
        self.active_seats: List[str] = ["seat_4"]
        self.my_seats: List[str] = ["seat_4"]
        self.active_my_seat: str = "seat_4"
        self.active_hand_index: int = 0
        self.seat_nicknames: Dict[str, str] = {}
        self.seat_split_counts: Dict[str, int] = {}  # seat_id -> number of hands in current round
        self.seat_split_from_aces: Dict[str, bool] = {}

        # Event-sourced card history for the entire shoe
        self.card_events: List[CardEvent] = []
        self.hands_played: int = 0
        self.cumulative_theoretical_ev: float = 0.0

        # OCR status mirrored into snapshot
        self.ocr_state: str = "IDLE"  # IDLE | RUNNING | PAUSED | MANUAL
        self.ocr_latency_ms: float = 0.0
        self.ocr_confidence: float = 1.0
        self.nickname_warning: Optional[str] = None
        self.connected_companions: int = 0
        self.companion_read_only: bool = False

    def start_new_shoe(
        self,
        config: ShoeConfig,
        incognito: bool = False,
        active_seats: Optional[List[str]] = None,
        my_seats: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        self.shoe_id = f"shoe-{uuid.uuid4().hex[:8]}"
        self.started_at = utc_now_iso()
        self.config = config
        self.incognito = incognito
        self.round_num = 1
        self.card_events.clear()
        self.hands_played = 0
        self.cumulative_theoretical_ev = 0.0
        self.seat_split_counts.clear()
        self.seat_split_from_aces.clear()
        self.seat_nicknames.clear()
        self.nickname_warning = None

        if active_seats:
            self.active_seats = list(active_seats)
        if my_seats:
            self.my_seats = list(my_seats)
            self.active_my_seat = self.my_seats[0]
        else:
            self.my_seats = ["seat_4"]
            self.active_my_seat = "seat_4"
            if "seat_4" not in self.active_seats:
                self.active_seats.append("seat_4")
        self.active_hand_index = 0
        self.version += 1
        return self.build_snapshot()

    def _recompute_counts(self) -> Dict[str, Any]:
        spec = get_system_spec(self.config.counting_system)
        total_cards = self.config.decks * 52
        rank_counts: Dict[str, int] = {r: 4 * self.config.decks for r in VALID_RANKS}
        rc = spec.initial_running_count(self.config.decks)

        for ev in self.card_events:
            if rank_counts[ev.rank] > 0:
                rank_counts[ev.rank] -= 1
            rc += spec.card_tag(ev.rank, ev.color)

        cards_remaining = max(0, total_cards - len(self.card_events))
        decks_remaining = compute_decks_remaining(cards_remaining)
        tc = compute_true_count(
            system_id=self.config.counting_system,
            running_count=rc,
            cards_remaining=cards_remaining,
            total_decks=self.config.decks,
        )
        return {
            "total_cards": total_cards,
            "cards_remaining": cards_remaining,
            "decks_remaining": round(decks_remaining, 2),
            "running_count": round(rc, 2) if rc != int(rc) else int(rc),
            "true_count": tc,
            "rank_counts": rank_counts,
            "spec": spec,
        }

    def add_card(
        self,
        seat_id: str,
        rank: str,
        color: Optional[str] = None,
        hand_index: Optional[int] = None,
        source: str = "desktop_manual",
        suit: Optional[str] = None,
    ) -> Dict[str, Any]:
        norm_rank = normalize_rank(rank)
        norm_suit = suit.upper() if isinstance(suit, str) and suit.upper() in ("S", "H", "D", "C") else None
        norm_color = color.lower() if isinstance(color, str) and color.lower() in ("red", "black") else (
            "red" if norm_suit in ("H", "D") else "black" if norm_suit in ("S", "C") else None
        )

        # Exhausted-rank guard: never deal more copies of a rank than exist in the shoe
        dealt_of_rank = sum(1 for e in self.card_events if e.rank == norm_rank)
        if dealt_of_rank >= 4 * self.config.decks:
            return self.build_snapshot()

        h_idx = 0 if seat_id == "dealer" else (
            hand_index if hand_index is not None else (
                self.active_hand_index if seat_id == self.active_my_seat else 0
            )
        )

        # Enforce Bust / Terminal Hand Lock (> 21 or completed 1-card Split Aces)
        existing_ranks = [
            ev.rank
            for ev in self.card_events
            if ev.round_num == self.round_num and ev.seat_id == seat_id and ev.hand_index == h_idx
        ]
        cur_total, _, _, _ = evaluate_hand(existing_ranks)
        if cur_total > 21:
            return self.build_snapshot()

        num_hands = self.seat_split_counts.get(seat_id, 1) if seat_id != "dealer" else 1
        is_split_aces = seat_id != "dealer" and self.seat_split_from_aces.get(seat_id, False) and num_hands > 1
        if is_split_aces and len(existing_ranks) >= 2:
            return self.build_snapshot()

        if seat_id != "dealer" and seat_id not in self.active_seats:
            self.active_seats.append(seat_id)
            self.active_seats.sort()

        ev = CardEvent(
            id=f"ev-{uuid.uuid4().hex[:8]}",
            round_num=self.round_num,
            seat_id=seat_id,
            hand_index=h_idx,
            rank=norm_rank,
            color=norm_color,
            source=source,
            suit=norm_suit,
        )
        self.card_events.append(ev)

        # Sequential split-hand auto-advance when active sub-hand hits 21, busts, or finishes 1-card Split Aces
        if (
            seat_id != "dealer"
            and num_hands > 1
            and seat_id == self.active_my_seat
            and h_idx == self.active_hand_index
            and h_idx + 1 < num_hands
        ):
            new_ranks = existing_ranks + [norm_rank]
            new_total, _, new_is_pair, _ = evaluate_hand(new_ranks)
            can_resplit_aces = (
                is_split_aces
                and self.config.rsa
                and new_is_pair
                and num_hands < self.config.max_split_hands
            )
            if new_total >= 21 or (is_split_aces and len(new_ranks) >= 2 and not can_resplit_aces):
                self.active_hand_index = h_idx + 1

        self.version += 1
        return self.build_snapshot()

    def undo_last_card(self) -> Dict[str, Any]:
        if self.card_events:
            popped = self.card_events.pop()
            if popped.round_num == self.round_num and popped.seat_id in self.my_seats:
                self.active_my_seat = popped.seat_id
                self.active_hand_index = popped.hand_index
            self.version += 1
        return self.build_snapshot()

    def edit_card(self, card_event_id: str, new_rank: Optional[str] = None, new_color: Optional[str] = None, delete: bool = False) -> Dict[str, Any]:
        for idx, ev in enumerate(self.card_events):
            if ev.id == card_event_id:
                if delete or new_rank is None:
                    self.card_events.pop(idx)
                else:
                    ev.rank = normalize_rank(new_rank)
                    ev.color = new_color.lower() if isinstance(new_color, str) and new_color.lower() in ("red", "black") else None
                self.version += 1
                break
        return self.build_snapshot()

    def clear_round(self) -> Dict[str, Any]:
        """Advance to the next round while keeping the shoe count intact, accruing theoretical EV."""
        current_round_has_my_cards = any(
            ev.round_num == self.round_num and ev.seat_id in self.my_seats
            for ev in self.card_events
        )
        if current_round_has_my_cards:
            snap = self.build_snapshot()
            my_hands_count = sum(
                len(snap["table"]["seats"].get(s, {}).get("hands", []))
                for s in self.my_seats
            )
            played = max(1, my_hands_count)
            self.hands_played += played
            hand_bet = float(snap["recommended_bet"]) if snap["wong_action"] == "PLAY" else self.config.unit_size
            edge_dec = float(snap["live_edge_pct"]) / 100.0
            self.cumulative_theoretical_ev = round(self.cumulative_theoretical_ev + played * hand_bet * edge_dec, 2)

        self.round_num += 1
        self.seat_split_counts.clear()
        self.seat_split_from_aces.clear()
        self.active_hand_index = 0
        self.version += 1
        return self.build_snapshot()

    def toggle_active_seat(self, seat_id: str) -> Dict[str, Any]:
        if seat_id in self.active_seats:
            if len(self.active_seats) > 1:
                self.active_seats.remove(seat_id)
                if seat_id in self.my_seats:
                    self.my_seats.remove(seat_id)
                    if self.my_seats and self.active_my_seat not in self.my_seats:
                        self.active_my_seat = self.my_seats[0]
                        self.active_hand_index = 0
        else:
            self.active_seats.append(seat_id)
            self.active_seats.sort()
        self.version += 1
        return self.build_snapshot()

    def toggle_my_seat(self, seat_id: str) -> Dict[str, Any]:
        if seat_id not in self.active_seats:
            self.active_seats.append(seat_id)
            self.active_seats.sort()
        if seat_id in self.my_seats:
            self.my_seats.remove(seat_id)
        else:
            self.my_seats.append(seat_id)
            self.my_seats.sort()
            self.active_my_seat = seat_id
            self.active_hand_index = 0
        if self.my_seats and self.active_my_seat not in self.my_seats:
            self.active_my_seat = self.my_seats[0]
            self.active_hand_index = 0
        self.nickname_warning = None
        self.version += 1
        return self.build_snapshot()

    def select_active_hand(self, seat_id: str, hand_index: int) -> Dict[str, Any]:
        if seat_id in self.my_seats:
            self.active_my_seat = seat_id
            self.active_hand_index = max(0, hand_index)
            self.version += 1
        return self.build_snapshot()

    def add_split_hand(self, seat_id: str) -> Dict[str, Any]:
        """Split the active pair in seat_id into a new sub-hand (up to max_split_hands)."""
        cur_hands = self.seat_split_counts.get(seat_id, 1)
        if cur_hands >= self.config.max_split_hands:
            return self.build_snapshot()

        split_src_idx = self.active_hand_index if seat_id == self.active_my_seat else 0
        seat_round_events = [
            ev for ev in self.card_events
            if ev.round_num == self.round_num and ev.seat_id == seat_id and ev.hand_index == split_src_idx
        ]
        if len(seat_round_events) != 2:
            return self.build_snapshot()
        _, _, is_pair, _ = evaluate_hand([ev.rank for ev in seat_round_events])
        if not is_pair:
            return self.build_snapshot()
        if self.seat_split_from_aces.get(seat_id, False) and cur_hands >= 2 and not self.config.rsa:
            return self.build_snapshot()

        new_hand_idx = cur_hands
        second_card = seat_round_events[1]
        if second_card.rank == "A":
            self.seat_split_from_aces[seat_id] = True
        second_card.hand_index = new_hand_idx

        self.seat_split_counts[seat_id] = cur_hands + 1
        if seat_id in self.my_seats:
            self.active_my_seat = seat_id
            self.active_hand_index = split_src_idx
        self.version += 1
        return self.build_snapshot()

    def update_nicknames(self, seat_map: Dict[str, str], matched_my_seats: List[str], checked: bool) -> bool:
        changed = False
        for seat_id, name in seat_map.items():
            if self.seat_nicknames.get(seat_id) != name:
                self.seat_nicknames[seat_id] = name
                changed = True
        if matched_my_seats:
            if set(matched_my_seats) != set(self.my_seats):
                self.my_seats = list(matched_my_seats)
                for s in matched_my_seats:
                    if s not in self.active_seats:
                        self.active_seats.append(s)
                self.active_my_seat = self.my_seats[0]
                self.active_hand_index = 0
                changed = True
            if self.nickname_warning is not None:
                self.nickname_warning = None
                changed = True
        elif checked and self.config.player_nickname.strip():
            warn = f"Nickname '{self.config.player_nickname}' not detected — counting table cards only. Click 'Mark My Box' to assign manually."
            if self.nickname_warning != warn:
                self.nickname_warning = warn
                changed = True
        if changed:
            self.version += 1
        return changed

    def set_incognito(self, enabled: bool) -> Dict[str, Any]:
        self.incognito = bool(enabled)
        self.version += 1
        return self.build_snapshot()

    def set_companion_read_only(self, read_only: bool) -> Dict[str, Any]:
        self.companion_read_only = bool(read_only)
        self.version += 1
        return self.build_snapshot()

    def build_snapshot(self) -> Dict[str, Any]:
        counts = self._recompute_counts()
        spec = counts["spec"]
        rc = counts["running_count"]
        tc = counts["true_count"]
        cards_remaining = counts["cards_remaining"]
        total_cards = counts["total_cards"]
        rank_counts = counts["rank_counts"]

        base_edge = compute_base_house_edge_pct(
            decks=self.config.decks,
            h17=self.config.h17,
            das=self.config.das,
            late_surrender=self.config.late_surrender,
            bj_payout=self.config.bj_payout,
            peek_rule=self.config.peek_rule,
            rsa=self.config.rsa,
            max_split_hands=self.config.max_split_hands,
        )
        live_edge_pct = compute_live_edge_pct(
            base_house_edge_pct=base_edge,
            counting_system=self.config.counting_system,
            true_count=tc,
            rank_counts=rank_counts,
            cards_remaining=cards_remaining,
        )

        # Active count metric used for bet sizing (RC for KO/Red 7, TC for balanced/TKO)
        bet_count_metric = float(rc) if spec.count_mode == "running_count" else float(tc)
        rec_units, wong_action = lookup_bet_units(
            count_val=bet_count_metric,
            bet_ramp=self.config.bet_ramp,
            wong_out_enabled=self.config.wong_out_enabled,
            wong_out_threshold=self.config.wong_out_threshold,
        )
        rec_bet = round(rec_units * self.config.unit_size, 2)
        rem_shoe_ev = compute_remaining_shoe_ev(
            cards_remaining=cards_remaining,
            total_cards=total_cards,
            penetration_pct=self.config.penetration_pct,
            live_edge_pct=live_edge_pct,
            recommended_bet_dollars=rec_bet if wong_action == "PLAY" else 0.0,
        )

        side_bets = compute_all_side_bets(
            rank_counts=rank_counts,
            perfect_pairs_paytable=self.config.perfect_pairs_paytable,
            twenty_one_plus_three_paytable=self.config.twenty_one_plus_three_paytable,
            insurance_enabled=self.config.insurance_enabled,
        )

        # Build current-round table boxes
        round_events = [ev for ev in self.card_events if ev.round_num == self.round_num]
        dealer_cards = [
            {"id": ev.id, "rank": ev.rank, "color": ev.color, "suit": ev.suit}
            for ev in round_events
            if ev.seat_id == "dealer"
        ]
        dealer_total, _, _, _ = evaluate_hand([c["rank"] for c in dealer_cards])
        dealer_busted = dealer_total > 21

        seats_payload: Dict[str, Any] = {}
        all_seat_ids = [f"seat_{i}" for i in range(1, 8)]
        for s_id in all_seat_ids:
            s_events = [ev for ev in round_events if ev.seat_id == s_id]
            num_hands = max(
                self.seat_split_counts.get(s_id, 1),
                max((ev.hand_index + 1 for ev in s_events), default=1),
            )
            seat_is_split_aces = self.seat_split_from_aces.get(s_id, False) and num_hands > 1
            hands_list = []
            for h_idx in range(num_hands):
                h_cards = [
                    {"id": ev.id, "rank": ev.rank, "color": ev.color, "suit": ev.suit}
                    for ev in s_events
                    if ev.hand_index == h_idx
                ]
                ranks_only = [c["rank"] for c in h_cards]
                total, is_soft, is_pair, _ = evaluate_hand(ranks_only)
                is_busted = total > 21
                can_split_this = (
                    len(h_cards) == 2
                    and is_pair
                    and num_hands < self.config.max_split_hands
                    and (not seat_is_split_aces or self.config.rsa)
                )
                is_locked = is_busted or (seat_is_split_aces and len(h_cards) >= 2)
                hands_list.append({
                    "hand_index": h_idx,
                    "cards": h_cards,
                    "total": total,
                    "is_soft": is_soft,
                    "is_pair": is_pair,
                    "is_busted": is_busted,
                    "is_split_aces": seat_is_split_aces,
                    "is_locked": is_locked,
                    "can_split": can_split_this,
                    "is_active": (s_id == self.active_my_seat and h_idx == self.active_hand_index),
                })
            seats_payload[s_id] = {
                "seat_id": s_id,
                "is_occupied": s_id in self.active_seats or len(s_events) > 0,
                "is_my_box": s_id in self.my_seats,
                "nickname": self.seat_nicknames.get(s_id, ""),
                "hands": hands_list,
            }

        # Compute turn decision when active My Box has 2+ cards and Dealer has an upcard
        decision_payload: Optional[Dict[str, Any]] = None
        if dealer_cards and self.my_seats:
            target_seat = self.active_my_seat if self.active_my_seat in self.my_seats else self.my_seats[0]
            if all(len(h["cards"]) == 0 for h in seats_payload[target_seat]["hands"]):
                for alt_seat in self.my_seats:
                    if any(len(h["cards"]) >= 2 for h in seats_payload[alt_seat]["hands"]):
                        target_seat = alt_seat
                        break
            seat_hands = seats_payload[target_seat]["hands"]
            h_idx = min(self.active_hand_index if target_seat == self.active_my_seat else 0, len(seat_hands) - 1)
            active_hand = seat_hands[h_idx]
            player_ranks = [c["rank"] for c in active_hand["cards"]]
            if len(player_ranks) >= 2:
                is_split_hand = len(seat_hands) > 1
                is_split_aces = self.seat_split_from_aces.get(target_seat, False) and is_split_hand
                can_double = (not is_split_hand) or (self.config.das and not is_split_aces)
                can_split = (
                    len(seat_hands) < self.config.max_split_hands
                    and (not is_split_aces or self.config.rsa)
                )
                can_surrender = not is_split_hand

                if active_hand["total"] > 21:
                    dec = {
                        "basic_strategy": "BUST",
                        "deviation_rule": None,
                        "deviation_active": False,
                        "final_decision": "BUST",
                    }
                elif is_split_aces and not (can_split and active_hand["is_pair"]):
                    # Single card drawn to split Aces: forced stand
                    dec = {
                        "basic_strategy": "STAND",
                        "deviation_rule": "Split Aces (1-card rule)",
                        "deviation_active": False,
                        "final_decision": "STAND",
                    }
                else:
                    dec = compute_turn_decision(
                        cards=player_ranks,
                        dealer_upcard=dealer_cards[0]["rank"],
                        counting_system=self.config.counting_system,
                        running_count=float(rc),
                        true_count=float(tc),
                        h17=self.config.h17,
                        das=self.config.das,
                        late_surrender=self.config.late_surrender,
                        peek_rule=self.config.peek_rule,
                        can_double=can_double,
                        can_split=can_split,
                        can_surrender=can_surrender,
                    )
                decision_payload = {
                    "seat_id": target_seat,
                    "hand_index": h_idx,
                    "hand_count": len(seat_hands),
                    "player_cards": player_ranks,
                    "player_total": active_hand["total"],
                    "is_soft": active_hand["is_soft"],
                    "dealer_upcard": dealer_cards[0]["rank"],
                    **dec,
                }

        ruleset_summary = (
            f"{self.config.decks}D {'H17' if self.config.h17 else 'S17'} "
            f"{'DAS ' if self.config.das else ''}"
            f"{'LS ' if self.config.late_surrender else ''}"
            f"{'ENHC ' if self.config.peek_rule == 'enhc' else ''}"
            f"{self.config.bj_payout} ({int(self.config.penetration_pct)}%)"
        )

        return {
            "type": "shoe_state",
            "version": self.version,
            "shoe_id": self.shoe_id,
            "started_at": self.started_at,
            "round_num": self.round_num,
            "incognito": self.incognito,
            "ruleset_summary": ruleset_summary,
            "rules": {
                "decks": self.config.decks,
                "h17": self.config.h17,
                "das": self.config.das,
                "late_surrender": self.config.late_surrender,
                "bj_payout": self.config.bj_payout,
                "peek_rule": self.config.peek_rule,
                "rsa": self.config.rsa,
                "max_split_hands": self.config.max_split_hands,
            },
            "counting_system": self.config.counting_system,
            "count_mode": spec.count_mode,
            "requires_red_7_color": spec.requires_red_7_color,
            "total_cards": total_cards,
            "cards_remaining": cards_remaining,
            "decks_remaining": counts["decks_remaining"],
            "penetration_pct": self.config.penetration_pct,
            "running_count": rc,
            "true_count": tc,
            "live_edge_pct": live_edge_pct,
            "recommended_units": rec_units,
            "recommended_bet": rec_bet,
            "unit_size": self.config.unit_size,
            "wong_action": wong_action,
            "wong_out_enabled": self.config.wong_out_enabled,
            "wong_out_threshold": self.config.wong_out_threshold,
            "remaining_shoe_ev": rem_shoe_ev,
            "hands_played": self.hands_played,
            "cumulative_theoretical_ev": self.cumulative_theoretical_ev,
            "rank_counts": rank_counts,
            "side_bets": side_bets,
            "table": {
                "dealer_cards": dealer_cards,
                "dealer_busted": dealer_busted,
                "active_seats": self.active_seats,
                "my_seats": self.my_seats,
                "active_my_seat": self.active_my_seat,
                "active_hand_index": self.active_hand_index,
                "seats": seats_payload,
            },
            "decision": decision_payload,
            "ocr_status": {
                "state": self.ocr_state,
                "last_latency_ms": self.ocr_latency_ms,
                "confidence": self.ocr_confidence,
                "nickname_warning": self.nickname_warning,
            },
            "connected_companions": self.connected_companions,
            "companion_read_only": self.companion_read_only,
            "can_undo": len(self.card_events) > 0,
            "calibration_id": self.config.calibration_id,
            "player_nickname": self.config.player_nickname,
        }
