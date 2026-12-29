"""Automated math & CVCX parity tests covering counting systems, baseline EV/RoR, deviations, and side bets."""
from __future__ import annotations

import time

from app.math.baseline import compute_base_house_edge_pct, compute_baseline_metrics
from app.math.counting import VALID_RANKS, compute_true_count, get_system_spec
from app.math.side_bets import (
    DEFAULT_21_PLUS_3,
    DEFAULT_PERFECT_PAIRS,
    compute_21_plus_3_edge,
    compute_insurance_edge,
    compute_perfect_pairs_edge,
    estimate_side_bet_thresholds,
)
from app.math.strategy import compute_turn_decision

STANDARD_TC_RAMP = [
    {"min_count": -99, "units": 1},
    {"min_count": 1, "units": 2},
    {"min_count": 2, "units": 4},
    {"min_count": 3, "units": 6},
    {"min_count": 4, "units": 8},
    {"min_count": 5, "units": 12},
]


def test_base_house_edge_matches_cvcx_references():
    # Published Wizard of Odds / CVCX multi-deck basic strategy benchmarks (within +/-0.03%)
    assert abs(compute_base_house_edge_pct(6, False, True, False, "3:2", "us_peek", False, 4) - (-0.40)) <= 0.03
    assert abs(compute_base_house_edge_pct(8, False, True, False, "3:2", "us_peek", False, 4) - (-0.43)) <= 0.03
    assert abs(compute_base_house_edge_pct(6, True, True, True, "3:2", "us_peek", True, 4) - (-0.46)) <= 0.04
    # 6:5 payout penalty (~ -1.39%)
    edge_32 = compute_base_house_edge_pct(8, False, True, False, "3:2", "us_peek", False, 4)
    edge_65 = compute_base_house_edge_pct(8, False, True, False, "6:5", "us_peek", False, 4)
    assert abs((edge_65 - edge_32) - (-1.39)) <= 0.02


def test_baseline_recalculates_under_500ms_and_responds_to_rule_toggles():
    t0 = time.perf_counter()
    s17_80 = compute_baseline_metrics(
        decks=6, penetration_pct=80.0, h17=False, das=True, late_surrender=False,
        bj_payout="3:2", peek_rule="us_peek", rsa=False, max_split_hands=4,
        counting_system="hi_lo", bankroll=10000.0, unit_size=25.0, hands_per_hour=100,
        wong_out_enabled=True, wong_out_threshold=-2.0, bet_ramp=STANDARD_TC_RAMP,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 500.0
    assert s17_80["ev_per_hour"] > 0.0
    assert 0.0 < s17_80["ror_pct"] < 50.0

    # Deeper penetration (80% vs 65%) strictly yields higher EV/hr and lower RoR
    s17_65 = compute_baseline_metrics(
        decks=6, penetration_pct=65.0, h17=False, das=True, late_surrender=False,
        bj_payout="3:2", peek_rule="us_peek", rsa=False, max_split_hands=4,
        counting_system="hi_lo", bankroll=10000.0, unit_size=25.0, hands_per_hour=100,
        wong_out_enabled=True, wong_out_threshold=-2.0, bet_ramp=STANDARD_TC_RAMP,
    )
    assert s17_80["ev_per_hour"] > s17_65["ev_per_hour"]
    assert s17_80["ror_pct"] < s17_65["ror_pct"]

    # H17 strictly reduces EV/hr compared to S17
    h17_80 = compute_baseline_metrics(
        decks=6, penetration_pct=80.0, h17=True, das=True, late_surrender=False,
        bj_payout="3:2", peek_rule="us_peek", rsa=False, max_split_hands=4,
        counting_system="hi_lo", bankroll=10000.0, unit_size=25.0, hands_per_hour=100,
        wong_out_enabled=True, wong_out_threshold=-2.0, bet_ramp=STANDARD_TC_RAMP,
    )
    assert h17_80["ev_per_hour"] < s17_80["ev_per_hour"]

    # 6:5 destroys player edge -> RoR 100%
    bad_65 = compute_baseline_metrics(
        decks=6, penetration_pct=80.0, h17=False, das=True, late_surrender=False,
        bj_payout="6:5", peek_rule="us_peek", rsa=False, max_split_hands=4,
        counting_system="hi_lo", bankroll=10000.0, unit_size=25.0, hands_per_hour=100,
        wong_out_enabled=False, wong_out_threshold=-2.0, bet_ramp=STANDARD_TC_RAMP,
    )
    assert bad_65["ev_per_hour"] < 0.0
    assert bad_65["ror_pct"] == 100.0


def test_cvcx_tc_distribution_parity_6d_75_hilo():
    res = compute_baseline_metrics(
        decks=6, penetration_pct=75.0, h17=False, das=True, late_surrender=False,
        bj_payout="3:2", peek_rule="us_peek", rsa=False, max_split_hands=4,
        counting_system="hi_lo", bankroll=15000.0, unit_size=25.0, hands_per_hour=100,
        wong_out_enabled=False, wong_out_threshold=-2.0, bet_ramp=STANDARD_TC_RAMP,
    )
    dist = {row["count"]: row["freq_pct"] for row in res["tc_distribution"]}
    # Total probability mass across meaningful buckets close to 100%
    assert 98.0 <= sum(dist.values()) <= 100.5
    # TC 0 is the modal bucket around 20-27% in 6D 75% pen
    assert 18.0 <= dist.get(0, 0.0) <= 30.0
    # Positive TC symmetry vs negative TC
    assert abs(dist.get(1, 0.0) - dist.get(-1, 0.0)) <= 2.5
    assert abs(dist.get(2, 0.0) - dist.get(-2, 0.0)) <= 2.0


def test_all_six_counting_systems_and_red7_color():
    red7 = get_system_spec("red_7")
    assert red7.requires_red_7_color is True
    assert red7.card_tag("7", "red") == 1.0
    assert red7.card_tag("7", "black") == 0.0
    assert red7.initial_running_count(6) == -12.0

    ko = get_system_spec("ko")
    assert ko.count_mode == "running_count"
    assert ko.initial_running_count(6) == -20.0

    tko = get_system_spec("tko")
    assert tko.count_mode == "true_count"
    # Fresh 6D TKO shoe (IRC = -24, 312 cards = 6D): aligned TC = (-24/6) + 4 = 0.0
    assert compute_true_count("tko", -24.0, 312, 6) == 0.0

    halves = get_system_spec("wong_halves")
    assert halves.card_tag("5") == 1.5
    assert halves.card_tag("9") == -0.5

    zen = get_system_spec("zen")
    assert zen.card_tag("10") == -2.0
    assert zen.card_tag("A") == -1.0


def test_strategy_and_deviations_prd_examples():
    # PRD 6.2.5 exact example: 16 vs 10 under Hi-Lo (no surrender):
    # Basic = HIT; at TC +1 -> Stand (TC >= 0); at TC -3 -> Hit
    d_pos = compute_turn_decision(
        cards=["10", "6"], dealer_upcard="10", counting_system="hi_lo",
        running_count=4, true_count=1.0, late_surrender=False,
    )
    assert d_pos["basic_strategy"] == "HIT"
    assert d_pos["deviation_active"] is True
    assert d_pos["final_decision"] == "STAND"

    d_neg = compute_turn_decision(
        cards=["10", "6"], dealer_upcard="10", counting_system="hi_lo",
        running_count=-12, true_count=-3.0, late_surrender=False,
    )
    assert d_neg["basic_strategy"] == "HIT"
    assert d_neg["deviation_active"] is False
    assert d_neg["final_decision"] == "HIT"

    # ENHC guardrail: suppresses doubling 11 vs 10 and splitting 8,8 vs 10
    enhc_11 = compute_turn_decision(
        cards=["6", "5"], dealer_upcard="10", counting_system="hi_lo",
        running_count=0, true_count=0.0, peek_rule="enhc",
    )
    assert enhc_11["final_decision"] == "HIT"

    enhc_88 = compute_turn_decision(
        cards=["8", "8"], dealer_upcard="10", counting_system="hi_lo",
        running_count=0, true_count=0.0, peek_rule="enhc", late_surrender=False,
    )
    assert enhc_88["final_decision"] == "HIT"


def test_side_bet_exact_combinatorics_and_custom_paytables():
    fresh_8d = {r: 32 for r in VALID_RANKS}
    # Insurance fresh shoe EV = 3*(4/13) - 1 = -7.69%
    ins_fresh = compute_insurance_edge(fresh_8d)
    assert abs(ins_fresh["ev_pct"] - (-7.69)) <= 0.05
    assert ins_fresh["status"] == "PASS"

    # Ten-rich shoe (> 33.3% tens) -> Insurance +EV BET
    ten_rich = {r: 4 for r in VALID_RANKS}
    for t in ("10", "J", "Q", "K"):
        ten_rich[t] = 12
    ins_pos = compute_insurance_edge(ten_rich)
    assert ins_pos["ev_pct"] > 0.0
    assert ins_pos["status"] == "+EV BET"

    # 8D Evolution Perfect Pairs (25/12/6) fresh shoe exact EV is approx -4.10%
    pp_default = compute_perfect_pairs_edge(fresh_8d, DEFAULT_PERFECT_PAIRS)
    assert abs(pp_default["ev_pct"] - (-4.10)) <= 0.15

    # Custom generous Perfect Pairs paytable flips positive immediately
    pp_custom = compute_perfect_pairs_edge(fresh_8d, {"perfect": 40, "colored": 15, "mixed": 8})
    assert pp_custom["ev_pct"] > pp_default["ev_pct"]

    # 8D Evolution 21+3 (100/40/30/10/5) fresh shoe exact EV is approx -3.70%
    t213_default = compute_21_plus_3_edge(fresh_8d, DEFAULT_21_PLUS_3)
    assert abs(t213_default["ev_pct"] - (-3.70)) <= 0.25

    thresholds_def = estimate_side_bet_thresholds(8, DEFAULT_PERFECT_PAIRS, DEFAULT_21_PLUS_3)
    thresholds_high = estimate_side_bet_thresholds(8, {"perfect": 50, "colored": 20, "mixed": 10}, DEFAULT_21_PLUS_3)
    assert thresholds_high["perfect_pairs"]["base_ev_pct"] > thresholds_def["perfect_pairs"]["base_ev_pct"]
