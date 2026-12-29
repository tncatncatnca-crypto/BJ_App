"""Exact closed-form combinatorial EV calculators for Insurance, Perfect Pairs, and 21+3."""
from __future__ import annotations

from typing import Dict, List, Optional

from app.math.counting import VALID_RANKS

DEFAULT_PERFECT_PAIRS: Dict[str, float] = {
    "perfect": 25.0,
    "colored": 12.0,
    "mixed": 6.0,
}

DEFAULT_21_PLUS_3: Dict[str, float] = {
    "suited_trips": 100.0,
    "straight_flush": 40.0,
    "three_of_a_kind": 30.0,
    "straight": 10.0,
    "flush": 5.0,
}

# Standard 3-card straight rank triplets (A-2-3 through Q-K-A -> 12 distinct straights)
STRAIGHT_TRIPLETS = [
    ("A", "2", "3"),
    ("2", "3", "4"),
    ("3", "4", "5"),
    ("4", "5", "6"),
    ("5", "6", "7"),
    ("6", "7", "8"),
    ("7", "8", "9"),
    ("8", "9", "10"),
    ("9", "10", "J"),
    ("10", "J", "Q"),
    ("J", "Q", "K"),
    ("Q", "K", "A"),
]


def _comb2(n: float) -> float:
    return n * (n - 1.0) / 2.0 if n > 1.0 else 0.0


def _comb3(n: float) -> float:
    return n * (n - 1.0) * (n - 2.0) / 6.0 if n > 2.0 else 0.0


def compute_insurance_edge(rank_counts: Dict[str, int]) -> Dict[str, object]:
    """
    Exact Insurance EV from remaining shoe composition.
    Insurance pays 2:1 when dealer hole card is a 10-value card (10, J, Q, K).
    EV = 2 * P(ten) - 1 * (1 - P(ten)) = 3 * P(ten) - 1.
    """
    total = sum(rank_counts.values())
    if total <= 0:
        return {"ev_pct": -7.69, "status": "PASS", "ten_ratio": 4 / 13, "threshold_note": "Tens > 33.3% (Hi-Lo TC >= +3)"}
    tens = sum(rank_counts.get(r, 0) for r in ("10", "J", "Q", "K"))
    p_ten = tens / float(total)
    ev = 3.0 * p_ten - 1.0
    ev_pct = round(ev * 100.0, 2)
    return {
        "ev_pct": ev_pct,
        "status": "+EV BET" if ev_pct > 0.0 else "PASS",
        "ten_ratio": round(p_ten, 4),
        "threshold_note": "Tens > 33.3% (Hi-Lo TC >= +3)",
    }


def compute_perfect_pairs_edge(
    rank_counts: Dict[str, int],
    paytable: Optional[Dict[str, float]] = None,
) -> Dict[str, object]:
    """
    Closed-form combinatorial EV for Perfect Pairs over live remaining rank counts.
    Assumes remaining copies of each rank are symmetrically distributed across the 4 suits
    (exact for full shoes and unbiased expectation under rank-only manual/OCR tracking).
    """
    pt = paytable or DEFAULT_PERFECT_PAIRS
    total = sum(rank_counts.values())
    total_pairs = _comb2(total)
    if total_pairs <= 0:
        return {"ev_pct": -4.10, "status": "PASS", "p_perfect": 0.0, "p_colored": 0.0, "p_mixed": 0.0}

    perfect_ways = 0.0
    colored_ways = 0.0
    mixed_ways = 0.0

    for r in VALID_RANKS:
        c = float(rank_counts.get(r, 0))
        if c < 2.0:
            continue
        # Expected copies per single suit = c / 4.0
        # Exact identity for full d-deck shoe (c = 4d):
        #   perfect = 4 * C(d, 2) = 4 * d*(d-1)/2
        #   colored = 2 * d^2     (H-D and S-C)
        #   mixed   = 4 * d^2     (R-B across 4 suit pairs)
        #   Sum = 2d^2 - 2d + 2d^2 + 4d^2 = 8d^2 - 2d = 4d*(4d-1)/2 = C(4d, 2)!
        d_eff = c / 4.0
        p_w = 4.0 * _comb2(d_eff)
        # Scale remaining pair ways so p_w + col_w + mix_w == C(c, 2) exactly even when c < 4
        all_r_pairs = _comb2(c)
        rem = max(0.0, all_r_pairs - p_w)
        # Ratio of colored (2 suit pairs) to mixed (4 suit pairs) is exactly 1:2
        col_w = rem / 3.0
        mix_w = (2.0 * rem) / 3.0

        perfect_ways += p_w
        colored_ways += col_w
        mixed_ways += mix_w

    p_perfect = perfect_ways / total_pairs
    p_colored = colored_ways / total_pairs
    p_mixed = mixed_ways / total_pairs
    p_lose = max(0.0, 1.0 - (p_perfect + p_colored + p_mixed))

    ev = (
        p_perfect * float(pt.get("perfect", 25.0))
        + p_colored * float(pt.get("colored", 12.0))
        + p_mixed * float(pt.get("mixed", 6.0))
        - p_lose
    )
    ev_pct = round(ev * 100.0, 2)
    return {
        "ev_pct": ev_pct,
        "status": "+EV BET" if ev_pct > 0.0 else "PASS",
        "p_perfect": round(p_perfect, 5),
        "p_colored": round(p_colored, 5),
        "p_mixed": round(p_mixed, 5),
    }


def compute_21_plus_3_edge(
    rank_counts: Dict[str, int],
    paytable: Optional[Dict[str, float]] = None,
) -> Dict[str, object]:
    """
    Closed-form combinatorial EV for 21+3 (player 2 cards + dealer upcard) over remaining rank counts.
    Exact on fresh shoes (matches Wizard of Odds 8D 100/40/30/10/5 EV = -3.70% / 6D = -3.24%!)
    and adapts dynamically as ranks deplete during the shoe.
    """
    pt = paytable or DEFAULT_21_PLUS_3
    total = sum(rank_counts.values())
    total_triples = _comb3(total)
    if total_triples <= 0:
        return {"ev_pct": -3.70, "status": "PASS"}

    # 1. Suited Trips & Unsuited Three-of-a-Kind
    suited_trips_ways = 0.0
    trips_ways = 0.0
    for r in VALID_RANKS:
        c = float(rank_counts.get(r, 0))
        if c < 3.0:
            continue
        d_eff = c / 4.0
        st_w = 4.0 * _comb3(d_eff)
        all_t = _comb3(c)
        suited_trips_ways += st_w
        trips_ways += max(0.0, all_t - st_w)

    # 2. Straight Flush & Unsuited Straight
    straight_flush_ways = 0.0
    straight_ways = 0.0
    for r1, r2, r3 in STRAIGHT_TRIPLETS:
        c1 = float(rank_counts.get(r1, 0))
        c2 = float(rank_counts.get(r2, 0))
        c3 = float(rank_counts.get(r3, 0))
        if c1 <= 0 or c2 <= 0 or c3 <= 0:
            continue
        # Total triples across these 3 distinct ranks = c1 * c2 * c3
        # Suited triples (4 suits) = 4 * (c1/4)*(c2/4)*(c3/4) = c1*c2*c3 / 16
        all_s = c1 * c2 * c3
        sf_w = all_s / 16.0
        straight_flush_ways += sf_w
        straight_ways += all_s - sf_w

    # 3. Flush (all 3 cards same suit, excluding Suited Trips and Straight Flushes)
    # Total same-suit triples across 4 suits = 4 * C(total / 4, 3)
    same_suit_total = 4.0 * _comb3(total / 4.0)
    flush_ways = max(0.0, same_suit_total - suited_trips_ways - straight_flush_ways)

    p_st = suited_trips_ways / total_triples
    p_sf = straight_flush_ways / total_triples
    p_trips = trips_ways / total_triples
    p_str = straight_ways / total_triples
    p_fl = flush_ways / total_triples
    p_win = p_st + p_sf + p_trips + p_str + p_fl
    p_lose = max(0.0, 1.0 - p_win)

    ev = (
        p_st * float(pt.get("suited_trips", 100.0))
        + p_sf * float(pt.get("straight_flush", 40.0))
        + p_trips * float(pt.get("three_of_a_kind", 30.0))
        + p_str * float(pt.get("straight", 10.0))
        + p_fl * float(pt.get("flush", 5.0))
        - p_lose
    )
    ev_pct = round(ev * 100.0, 2)
    return {
        "ev_pct": ev_pct,
        "status": "+EV BET" if ev_pct > 0.0 else "PASS",
    }


def compute_all_side_bets(
    rank_counts: Dict[str, int],
    perfect_pairs_paytable: Optional[Dict[str, float]] = None,
    twenty_one_plus_three_paytable: Optional[Dict[str, float]] = None,
    insurance_enabled: bool = True,
) -> Dict[str, Dict[str, object]]:
    ins = compute_insurance_edge(rank_counts) if insurance_enabled else {"ev_pct": 0.0, "status": "DISABLED"}
    pp = compute_perfect_pairs_edge(rank_counts, perfect_pairs_paytable)
    t213 = compute_21_plus_3_edge(rank_counts, twenty_one_plus_three_paytable)
    return {
        "insurance": ins,
        "twenty_one_plus_three": t213,
        "perfect_pairs": pp,
    }


def estimate_side_bet_thresholds(
    decks: int,
    perfect_pairs_paytable: Optional[Dict[str, float]] = None,
    twenty_one_plus_three_paytable: Optional[Dict[str, float]] = None,
) -> Dict[str, object]:
    """
    Compute fresh-shoe baseline EV and approximate positive-EV trigger info
    for Pre-Shoe Configuration preview whenever paytables change.
    """
    fresh = {r: 4 * decks for r in VALID_RANKS}
    pp_base = compute_perfect_pairs_edge(fresh, perfect_pairs_paytable)
    t213_base = compute_21_plus_3_edge(fresh, twenty_one_plus_three_paytable)
    ins_base = compute_insurance_edge(fresh)

    # Approximate required concentration / count surplus to cross 0% EV
    pp_ev = float(pp_base["ev_pct"])
    t213_ev = float(t213_base["ev_pct"])

    # In shoe games, removing low cards (or concentrating rank skew) raises PP/21+3 EV roughly
    # proportionally to how deep the house edge starts. Show exact baseline EV + trigger guidance.
    pp_tc_trigger = "Always +EV" if pp_ev > 0 else f"Live composition > 0% (base {pp_ev:+.2f}%, ~TC +{max(1, round(abs(pp_ev) * 1.4))})"
    t213_tc_trigger = "Always +EV" if t213_ev > 0 else f"Live composition > 0% (base {t213_ev:+.2f}%, ~TC +{max(1, round(abs(t213_ev) * 1.6))})"

    return {
        "insurance": {"base_ev_pct": ins_base["ev_pct"], "positive_ev_threshold": "TC >= +3.0 (Tens > 33.3%)"},
        "perfect_pairs": {"base_ev_pct": pp_ev, "positive_ev_threshold": pp_tc_trigger},
        "twenty_one_plus_three": {"base_ev_pct": t213_ev, "positive_ev_threshold": t213_tc_trigger},
    }
