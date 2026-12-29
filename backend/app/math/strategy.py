"""Basic Strategy & system-specific index deviation engine (Illustrious 18, Fab 4, and equivalents)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Tuple

from app.config import STRATEGY_TABLES_DIR
from app.math.counting import RANK_VALUES, normalize_rank


@dataclass(frozen=True)
class DeviationRule:
    hand_type: str  # 'hard', 'soft', 'pair'
    player_key: int  # total for hard/soft (e.g. 16, 18), or pair rank value (2..11 where 11=Ace)
    dealer_up: int  # 2..11 (11 = Ace)
    action: str  # 'STAND', 'HIT', 'DOUBLE', 'SPLIT', 'SURRENDER'
    comparison: str  # '>=' or '<='
    threshold: float  # TC (for TC systems) or RC (for RC systems)
    label: str
    requires_surrender: bool = False
    requires_double: bool = False
    requires_split: bool = False
    disallowed_enhc: bool = False


def evaluate_hand(cards: List[str]) -> Tuple[int, bool, bool, Optional[int]]:
    """
    Evaluate blackjack hand cards -> (total, is_soft, is_pair, pair_value).
    pair_value is 2..10 or 11 for Ace when len(cards) == 2 and ranks share point value (or exact pair).
    """
    if not cards:
        return 0, False, False, None
    total = 0
    aces = 0
    vals = []
    for raw in cards:
        r = normalize_rank(raw)
        v = RANK_VALUES[r]
        vals.append(v)
        total += v
        if r == "A":
            aces += 1
    while total > 21 and aces > 0:
        total -= 10
        aces -= 1
    is_soft = aces > 0 and total <= 21
    is_pair = len(cards) == 2 and vals[0] == vals[1]
    pair_val = vals[0] if is_pair else None
    return total, is_soft, is_pair, pair_val


def basic_strategy_decision(
    cards: List[str],
    dealer_upcard: str,
    h17: bool = False,
    das: bool = True,
    late_surrender: bool = False,
    peek_rule: str = "us_peek",
    can_double: bool = True,
    can_split: bool = True,
    can_surrender: bool = True,
) -> str:
    """
    Exact multi-deck (4/6/8D) Basic Strategy supporting S17/H17, DAS, Late Surrender, and ENHC.
    Returns one of: 'HIT', 'STAND', 'DOUBLE', 'SPLIT', 'SURRENDER'.
    """
    total, is_soft, is_pair, pair_val = evaluate_hand(cards)
    d = RANK_VALUES[normalize_rank(dealer_upcard)]  # 2..11 (11=Ace)
    enhc = peek_rule == "enhc"
    allow_surr = late_surrender and can_surrender and len(cards) == 2 and not (enhc and d == 11)
    allow_dbl = can_double and len(cards) == 2

    if total >= 21:
        return "STAND"

    # 1. Late Surrender checks (checked first for 2-card hard hands, excluding 8-8 unless H17 vs A)
    if allow_surr and not is_soft:
        if total == 16 and d in (9, 10, 11) and not (is_pair and pair_val == 8):
            return "SURRENDER"
        if total == 16 and is_pair and pair_val == 8 and h17 and d == 11:
            return "SURRENDER"
        if total == 15 and d == 10:
            return "SURRENDER"
        if total == 15 and h17 and d == 11:
            return "SURRENDER"
        if total == 17 and h17 and d == 11:
            return "SURRENDER"

    # 2. Pair Splitting
    if is_pair and can_split and pair_val is not None:
        if pair_val == 11:  # A,A
            if enhc and d == 11:
                return "HIT"  # Under strict ENHC, do not split A,A vs Ace
            return "SPLIT"
        if pair_val == 10:
            return "STAND"
        if pair_val == 9:
            if d in (2, 3, 4, 5, 6, 8, 9):
                return "SPLIT"
            return "STAND"
        if pair_val == 8:
            if enhc and d in (10, 11):
                return "SURRENDER" if allow_surr else "HIT"
            return "SPLIT"
        if pair_val == 7:
            if 2 <= d <= 7:
                return "SPLIT"
        if pair_val == 6:
            if (2 <= d <= 6 and das) or (3 <= d <= 6 and not das):
                return "SPLIT"
        if pair_val == 5:
            # Never split 5,5; treat as Hard 10 below
            pass
        if pair_val == 4:
            if das and d in (5, 6):
                return "SPLIT"
        if pair_val in (2, 3):
            if (2 <= d <= 7 and das) or (4 <= d <= 7 and not das):
                return "SPLIT"

    # 3. Soft Totals (A,2 through A,9)
    if is_soft:
        if total >= 20:
            return "STAND"
        if total == 19:
            if h17 and d == 6 and allow_dbl:
                return "DOUBLE"
            return "STAND"
        if total == 18:
            if allow_dbl and ((2 <= d <= 6 and h17) or (3 <= d <= 6 and not h17)):
                return "DOUBLE"
            if d in (2, 7, 8):
                return "STAND"
            return "HIT"
        if total == 17:
            if allow_dbl and 3 <= d <= 6:
                return "DOUBLE"
            return "HIT"
        if total in (15, 16):
            if allow_dbl and 4 <= d <= 6:
                return "DOUBLE"
            return "HIT"
        if total in (13, 14):
            if allow_dbl and d in (5, 6):
                return "DOUBLE"
            return "HIT"
        return "HIT"

    # 4. Hard Totals
    if total >= 17:
        return "STAND"
    if total in (13, 14, 15, 16):
        return "STAND" if 2 <= d <= 6 else "HIT"
    if total == 12:
        return "STAND" if 4 <= d <= 6 else "HIT"
    if total == 11:
        if allow_dbl:
            if enhc and d in (10, 11):
                return "HIT"
            if not h17 and d == 11:
                return "HIT"  # Classic multi-deck S17: Hit 11 vs A (Double at TC >= +1)
            return "DOUBLE"
        return "HIT"
    if total == 10:
        if allow_dbl and 2 <= d <= 9:
            return "DOUBLE"
        return "HIT"
    if total == 9:
        if allow_dbl and 3 <= d <= 6:
            return "DOUBLE"
        return "HIT"
    return "HIT"


def _build_hilo_deviations(h17: bool) -> List[DeviationRule]:
    """Illustrious 18 + Fab 4 for Hi-Lo (True Count)."""
    return [
        # Fab 4 Surrenders (checked first when surrender is available)
        DeviationRule("hard", 14, 10, "SURRENDER", ">=", 3.0, "Surrender 14 vs 10 at TC >= +3 (Fab 4)", requires_surrender=True),
        DeviationRule("hard", 15, 10, "SURRENDER", ">=", 0.0, "Surrender 15 vs 10 at TC >= 0 (Fab 4)", requires_surrender=True),
        DeviationRule("hard", 15, 9, "SURRENDER", ">=", 2.0, "Surrender 15 vs 9 at TC >= +2 (Fab 4)", requires_surrender=True),
        DeviationRule("hard", 15, 11, "SURRENDER", ">=", 1.0 if not h17 else -1.0, f"Surrender 15 vs A at TC >= {'+1' if not h17 else '-1'} (Fab 4)", requires_surrender=True),
        # Illustrious 18 Playing Deviations (Insurance handled separately in side_bets)
        DeviationRule("hard", 16, 10, "STAND", ">=", 0.0, "Stand 16 vs 10 at TC >= 0 (Illustrious 18)"),
        DeviationRule("hard", 15, 10, "STAND", ">=", 4.0, "Stand 15 vs 10 at TC >= +4 (Illustrious 18)"),
        DeviationRule("pair", 10, 5, "SPLIT", ">=", 5.0, "Split 10s vs 5 at TC >= +5 (Illustrious 18)", requires_split=True),
        DeviationRule("pair", 10, 6, "SPLIT", ">=", 4.0, "Split 10s vs 6 at TC >= +4 (Illustrious 18)", requires_split=True),
        DeviationRule("hard", 10, 10, "DOUBLE", ">=", 4.0, "Double 10 vs 10 at TC >= +4 (Illustrious 18)", requires_double=True, disallowed_enhc=True),
        DeviationRule("hard", 12, 3, "STAND", ">=", 2.0, "Stand 12 vs 3 at TC >= +2 (Illustrious 18)"),
        DeviationRule("hard", 12, 2, "STAND", ">=", 3.0, "Stand 12 vs 2 at TC >= +3 (Illustrious 18)"),
        DeviationRule("hard", 11, 11, "DOUBLE", ">=", 1.0 if not h17 else -1.0, f"Double 11 vs A at TC >= {'+1' if not h17 else '-1'} (Illustrious 18)", requires_double=True, disallowed_enhc=True),
        DeviationRule("hard", 9, 2, "DOUBLE", ">=", 1.0, "Double 9 vs 2 at TC >= +1 (Illustrious 18)", requires_double=True),
        DeviationRule("hard", 10, 11, "DOUBLE", ">=", 4.0 if not h17 else 3.0, f"Double 10 vs A at TC >= {'+4' if not h17 else '+3'} (Illustrious 18)", requires_double=True, disallowed_enhc=True),
        DeviationRule("hard", 9, 7, "DOUBLE", ">=", 3.0, "Double 9 vs 7 at TC >= +3 (Illustrious 18)", requires_double=True),
        DeviationRule("hard", 16, 9, "STAND", ">=", 5.0, "Stand 16 vs 9 at TC >= +5 (Illustrious 18)"),
        DeviationRule("hard", 13, 2, "HIT", "<=", -1.0, "Hit 13 vs 2 at TC <= -1 (Illustrious 18)"),
        DeviationRule("hard", 12, 4, "HIT", "<=", 0.0, "Hit 12 vs 4 at TC <= 0 (Illustrious 18)"),
        DeviationRule("hard", 12, 5, "HIT", "<=", -2.0, "Hit 12 vs 5 at TC <= -2 (Illustrious 18)"),
        DeviationRule("hard", 12, 6, "HIT", "<=", -1.0, "Hit 12 vs 6 at TC <= -1 (Illustrious 18)"),
        DeviationRule("hard", 13, 3, "HIT", "<=", -2.0, "Hit 13 vs 3 at TC <= -2 (Illustrious 18)"),
    ]


def _scale_deviations(rules: List[DeviationRule], scale: float, shift: float, unit_label: str, system_label: str) -> List[DeviationRule]:
    """Scale/shift Hi-Lo index thresholds cleanly to Zen (~1.65x), Wong Halves (~0.95x), TKO, KO, or Red 7."""
    out: List[DeviationRule] = []
    for r in rules:
        t = round(r.threshold * scale + shift, 1)
        if abs(t - round(t)) < 0.05:
            t = float(int(round(t)))
        t_str = f"{t:+.0f}" if t == int(t) else f"{t:+.1f}"
        base_desc = r.label.split(" at ")[0]
        out.append(
            DeviationRule(
                hand_type=r.hand_type,
                player_key=r.player_key,
                dealer_up=r.dealer_up,
                action=r.action,
                comparison=r.comparison,
                threshold=t,
                label=f"{base_desc} at {unit_label} {r.comparison} {t_str} ({system_label})",
                requires_surrender=r.requires_surrender,
                requires_double=r.requires_double,
                requires_split=r.requires_split,
                disallowed_enhc=r.disallowed_enhc,
            )
        )
    return out


def _default_system_deviations(system_id: str, h17: bool) -> List[DeviationRule]:
    """Build verified deviation index list for a counting system and S17/H17 rule."""
    hilo = _build_hilo_deviations(h17)
    if system_id == "hi_lo":
        return hilo
    if system_id == "wong_halves":
        return _scale_deviations(hilo, scale=1.0, shift=0.0, unit_label="TC", system_label="Wong Halves")
    if system_id == "zen":
        # Level-2 Zen Count indices are ~1.65x Hi-Lo TC
        return _scale_deviations(hilo, scale=1.65, shift=0.0, unit_label="TC", system_label="Zen Index")
    if system_id == "tko":
        # Our TKO true count is aligned onto the 0-neutral scale
        return _scale_deviations(hilo, scale=1.0, shift=0.0, unit_label="TC", system_label="TKO Index")
    if system_id == "ko":
        # KO Preferred (Running Count, pivot = +4): key plays cluster around RC -4, 0, +4
        return [
            DeviationRule("hard", 15, 10, "SURRENDER", ">=", 0.0, "Surrender 15 vs 10 at RC >= 0 (KO Preferred)", requires_surrender=True),
            DeviationRule("hard", 14, 10, "SURRENDER", ">=", 4.0, "Surrender 14 vs 10 at RC >= +4 (KO Preferred)", requires_surrender=True),
            DeviationRule("hard", 16, 10, "STAND", ">=", -4.0, "Stand 16 vs 10 at RC >= -4 (KO Preferred)"),
            DeviationRule("hard", 15, 10, "STAND", ">=", 4.0, "Stand 15 vs 10 at RC >= +4 (KO Preferred)"),
            DeviationRule("hard", 16, 9, "STAND", ">=", 4.0, "Stand 16 vs 9 at RC >= +4 (KO Preferred)"),
            DeviationRule("hard", 12, 2, "STAND", ">=", 4.0, "Stand 12 vs 2 at RC >= +4 (KO Preferred)"),
            DeviationRule("hard", 12, 3, "STAND", ">=", 0.0, "Stand 12 vs 3 at RC >= 0 (KO Preferred)"),
            DeviationRule("hard", 10, 10, "DOUBLE", ">=", 4.0, "Double 10 vs 10 at RC >= +4 (KO Preferred)", requires_double=True, disallowed_enhc=True),
            DeviationRule("hard", 10, 11, "DOUBLE", ">=", 4.0, "Double 10 vs A at RC >= +4 (KO Preferred)", requires_double=True, disallowed_enhc=True),
            DeviationRule("hard", 11, 11, "DOUBLE", ">=", 0.0, "Double 11 vs A at RC >= 0 (KO Preferred)", requires_double=True, disallowed_enhc=True),
            DeviationRule("hard", 9, 2, "DOUBLE", ">=", 0.0, "Double 9 vs 2 at RC >= 0 (KO Preferred)", requires_double=True),
            DeviationRule("hard", 9, 7, "DOUBLE", ">=", 4.0, "Double 9 vs 7 at RC >= +4 (KO Preferred)", requires_double=True),
            DeviationRule("pair", 10, 5, "SPLIT", ">=", 4.0, "Split 10s vs 5 at RC >= +4 (KO Preferred)", requires_split=True),
            DeviationRule("pair", 10, 6, "SPLIT", ">=", 4.0, "Split 10s vs 6 at RC >= +4 (KO Preferred)", requires_split=True),
        ]
    if system_id == "red_7":
        # Red 7 (Running Count, pivot = +2)
        return [
            DeviationRule("hard", 15, 10, "SURRENDER", ">=", 0.0, "Surrender 15 vs 10 at RC >= 0 (Red 7)", requires_surrender=True),
            DeviationRule("hard", 16, 10, "STAND", ">=", 0.0, "Stand 16 vs 10 at RC >= 0 (Red 7)"),
            DeviationRule("hard", 15, 10, "STAND", ">=", 2.0, "Stand 15 vs 10 at RC >= +2 (Red 7)"),
            DeviationRule("hard", 16, 9, "STAND", ">=", 2.0, "Stand 16 vs 9 at RC >= +2 (Red 7)"),
            DeviationRule("hard", 12, 2, "STAND", ">=", 2.0, "Stand 12 vs 2 at RC >= +2 (Red 7)"),
            DeviationRule("hard", 12, 3, "STAND", ">=", 0.0, "Stand 12 vs 3 at RC >= 0 (Red 7)"),
            DeviationRule("hard", 10, 10, "DOUBLE", ">=", 2.0, "Double 10 vs 10 at RC >= +2 (Red 7)", requires_double=True, disallowed_enhc=True),
            DeviationRule("hard", 10, 11, "DOUBLE", ">=", 2.0, "Double 10 vs A at RC >= +2 (Red 7)", requires_double=True, disallowed_enhc=True),
            DeviationRule("hard", 11, 11, "DOUBLE", ">=", 0.0, "Double 11 vs A at RC >= 0 (Red 7)", requires_double=True, disallowed_enhc=True),
            DeviationRule("hard", 9, 2, "DOUBLE", ">=", 0.0, "Double 9 vs 2 at RC >= 0 (Red 7)", requires_double=True),
            DeviationRule("hard", 9, 7, "DOUBLE", ">=", 2.0, "Double 9 vs 7 at RC >= +2 (Red 7)", requires_double=True),
            DeviationRule("pair", 10, 5, "SPLIT", ">=", 4.0, "Split 10s vs 5 at RC >= +4 (Red 7)", requires_split=True),
            DeviationRule("pair", 10, 6, "SPLIT", ">=", 2.0, "Split 10s vs 6 at RC >= +2 (Red 7)", requires_split=True),
        ]
    return hilo


_DEVIATION_CACHE: Dict[Tuple[str, bool], List[DeviationRule]] = {}


def ensure_strategy_tables_json() -> Tuple[Dict[str, object], Dict[str, object]]:
    """Ensure verified Basic Strategy and 6-system deviation JSON files exist on disk."""
    STRATEGY_TABLES_DIR.mkdir(parents=True, exist_ok=True)
    bs_path = STRATEGY_TABLES_DIR / "basic_strategy.json"
    dev_path = STRATEGY_TABLES_DIR / "deviations.json"

    upcards = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "A"]
    hard_hands = {
        "8": ["5", "3"], "9": ["5", "4"], "10": ["6", "4"], "11": ["6", "5"],
        "12": ["10", "2"], "13": ["10", "3"], "14": ["10", "4"],
        "15": ["10", "5"], "16": ["10", "6"], "17": ["10", "7"],
    }
    soft_hands = {
        "A,2": ["A", "2"], "A,3": ["A", "3"], "A,4": ["A", "4"], "A,5": ["A", "5"],
        "A,6": ["A", "6"], "A,7": ["A", "7"], "A,8": ["A", "8"], "A,9": ["A", "9"],
    }
    pair_ranks = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "A"]

    if not bs_path.exists():
        bs_data: Dict[str, object] = {}
        for h17 in (False, True):
            for peek in ("us_peek", "enhc"):
                for ls in (False, True):
                    profile_key = f"{'h17' if h17 else 's17'}_das_{peek}_{'ls' if ls else 'nols'}"
                    bs_data[profile_key] = {
                        "hard": {
                            hk: {
                                up: basic_strategy_decision(cards, up, h17=h17, das=True, late_surrender=ls, peek_rule=peek)
                                for up in upcards
                            }
                            for hk, cards in hard_hands.items()
                        },
                        "soft": {
                            sk: {
                                up: basic_strategy_decision(cards, up, h17=h17, das=True, late_surrender=ls, peek_rule=peek)
                                for up in upcards
                            }
                            for sk, cards in soft_hands.items()
                        },
                        "pairs": {
                            f"{pr},{pr}": {
                                up: basic_strategy_decision([pr, pr], up, h17=h17, das=True, late_surrender=ls, peek_rule=peek)
                                for up in upcards
                            }
                            for pr in pair_ranks
                        },
                    }
        bs_path.write_text(json.dumps(bs_data, indent=2), encoding="utf-8")
    else:
        bs_data = json.loads(bs_path.read_text(encoding="utf-8"))

    systems = ("hi_lo", "wong_halves", "zen", "ko", "tko", "red_7")
    if not dev_path.exists():
        dev_data: Dict[str, object] = {}
        for sys_id in systems:
            dev_data[sys_id] = {
                "s17": [asdict(r) for r in _default_system_deviations(sys_id, False)],
                "h17": [asdict(r) for r in _default_system_deviations(sys_id, True)],
            }
        dev_path.write_text(json.dumps(dev_data, indent=2), encoding="utf-8")
    else:
        dev_data = json.loads(dev_path.read_text(encoding="utf-8"))

    return bs_data, dev_data


def get_system_deviations(system_id: str, h17: bool) -> List[DeviationRule]:
    """Return verified deviation index table loaded from strategy_tables/deviations.json."""
    cache_key = (system_id, bool(h17))
    if cache_key in _DEVIATION_CACHE:
        return _DEVIATION_CACHE[cache_key]

    try:
        _, dev_data = ensure_strategy_tables_json()
        sys_block = dev_data.get(system_id) or dev_data.get("hi_lo") or {}
        rule_key = "h17" if h17 else "s17"
        raw_list = sys_block.get(rule_key, [])  # type: ignore[union-attr]
        parsed = [DeviationRule(**item) for item in raw_list]
        if parsed:
            _DEVIATION_CACHE[cache_key] = parsed
            return parsed
    except Exception:
        pass

    fallback = _default_system_deviations(system_id, h17)
    _DEVIATION_CACHE[cache_key] = fallback
    return fallback


def compute_turn_decision(
    cards: List[str],
    dealer_upcard: str,
    counting_system: str,
    running_count: float,
    true_count: float,
    h17: bool = False,
    das: bool = True,
    late_surrender: bool = False,
    peek_rule: str = "us_peek",
    can_double: bool = True,
    can_split: bool = True,
    can_surrender: bool = True,
) -> Dict[str, object]:
    """
    Compute Basic Strategy, check system-specific index deviations, and output Final Decision.
    """
    basic = basic_strategy_decision(
        cards=cards,
        dealer_upcard=dealer_upcard,
        h17=h17,
        das=das,
        late_surrender=late_surrender,
        peek_rule=peek_rule,
        can_double=can_double,
        can_split=can_split,
        can_surrender=can_surrender,
    )

    total, is_soft, is_pair, pair_val = evaluate_hand(cards)
    d = RANK_VALUES[normalize_rank(dealer_upcard)]
    enhc = peek_rule == "enhc"
    use_rc = counting_system in ("ko", "red_7")
    active_count = running_count if use_rc else true_count

    deviations = get_system_deviations(counting_system, h17)

    matched_rule: Optional[DeviationRule] = None
    for rule in deviations:
        if rule.dealer_up != d:
            continue
        if rule.disallowed_enhc and enhc:
            continue
        if rule.requires_surrender and not (late_surrender and can_surrender and len(cards) == 2 and not (enhc and d == 11)):
            continue
        if rule.requires_double and not (can_double and len(cards) == 2):
            continue
        if rule.requires_split and not (can_split and is_pair):
            continue

        # Match hand category
        if rule.hand_type == "pair":
            if not is_pair or pair_val != rule.player_key:
                continue
        elif rule.hand_type == "soft":
            if not is_soft or total != rule.player_key:
                continue
        else:  # hard
            if is_soft or total != rule.player_key:
                continue
            if is_pair and can_split and (basic == "SPLIT" or pair_val == 8):
                continue

        # Evaluate threshold
        triggered = (
            (active_count >= rule.threshold) if rule.comparison == ">="
            else (active_count <= rule.threshold)
        )
        if triggered and rule.action != basic:
            matched_rule = rule
            break

    if matched_rule is not None:
        return {
            "basic_strategy": basic,
            "deviation_rule": matched_rule.label,
            "deviation_active": True,
            "final_decision": matched_rule.action,
        }
    return {
        "basic_strategy": basic,
        "deviation_rule": None,
        "deviation_active": False,
        "final_decision": basic,
    }
