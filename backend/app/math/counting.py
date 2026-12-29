"""Multi-system card counting definitions, tag tables, RC/TC/IRC calculations."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

VALID_RANKS: List[str] = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]
RANK_TO_INDEX: Dict[str, int] = {r: i for i, r in enumerate(VALID_RANKS)}
RANK_VALUES: Dict[str, int] = {
    "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "9": 9,
    "10": 10, "J": 10, "Q": 10, "K": 10, "A": 11,
}

# Effect of Removal (EoR) for 6D/8D S17 DAS (approx % player edge change per single card removed,
# normalized per 1 deck = 52 cards). Used for subtle live composition refinement.
EOR_PER_DECK_PCT: Dict[str, float] = {
    "2": 0.40, "3": 0.43, "4": 0.52, "5": 0.67, "6": 0.45,
    "7": 0.30, "8": 0.01, "9": -0.18,
    "10": -0.51, "J": -0.51, "Q": -0.51, "K": -0.51, "A": -0.59,
}


@dataclass(frozen=True)
class CountingSystemSpec:
    id: str
    name: str
    balanced: bool
    count_mode: str  # 'true_count' or 'running_count'
    requires_red_7_color: bool
    tags: Dict[str, float]
    red_7_tag: float
    black_7_tag: float
    betting_correlation: float
    playing_efficiency: float
    # Edge gain per 1 unit of effective count (TC for TC systems, RC-per-deck-scaled for RC)
    tc_edge_slope_pct: float
    # Unbalanced system IRC formula: irc_offset + irc_per_deck * decks
    irc_offset: float = 0.0
    irc_per_deck: float = 0.0
    # Pivot count (where unbalanced system matches ~+2% / key advantage reference)
    pivot_count: float = 0.0

    def initial_running_count(self, decks: int) -> float:
        return self.irc_offset + self.irc_per_deck * decks

    def card_tag(self, rank: str, color: Optional[str] = None) -> float:
        r = normalize_rank(rank)
        if self.requires_red_7_color and r == "7":
            if color == "red":
                return self.red_7_tag
            if color == "black":
                return self.black_7_tag
            # Fallback if unspecified (expected average of red/black 7)
            return 0.5 * (self.red_7_tag + self.black_7_tag)
        return self.tags[r]


COUNTING_SYSTEMS: Dict[str, CountingSystemSpec] = {
    "hi_lo": CountingSystemSpec(
        id="hi_lo",
        name="Hi-Lo",
        balanced=True,
        count_mode="true_count",
        requires_red_7_color=False,
        tags={
            "2": 1.0, "3": 1.0, "4": 1.0, "5": 1.0, "6": 1.0,
            "7": 0.0, "8": 0.0, "9": 0.0,
            "10": -1.0, "J": -1.0, "Q": -1.0, "K": -1.0, "A": -1.0,
        },
        red_7_tag=0.0,
        black_7_tag=0.0,
        betting_correlation=0.97,
        playing_efficiency=0.51,
        tc_edge_slope_pct=0.515,
    ),
    "wong_halves": CountingSystemSpec(
        id="wong_halves",
        name="Wong Halves",
        balanced=True,
        count_mode="true_count",
        requires_red_7_color=False,
        tags={
            "2": 0.5, "3": 1.0, "4": 1.0, "5": 1.5, "6": 1.0,
            "7": 0.5, "8": 0.0, "9": -0.5,
            "10": -1.0, "J": -1.0, "Q": -1.0, "K": -1.0, "A": -1.0,
        },
        red_7_tag=0.5,
        black_7_tag=0.5,
        betting_correlation=0.99,
        playing_efficiency=0.56,
        tc_edge_slope_pct=0.535,
    ),
    "zen": CountingSystemSpec(
        id="zen",
        name="Zen Count",
        balanced=True,
        count_mode="true_count",
        requires_red_7_color=False,
        tags={
            "2": 1.0, "3": 1.0, "4": 2.0, "5": 2.0, "6": 2.0,
            "7": 1.0, "8": 0.0, "9": 0.0,
            "10": -2.0, "J": -2.0, "Q": -2.0, "K": -2.0, "A": -1.0,
        },
        red_7_tag=1.0,
        black_7_tag=1.0,
        betting_correlation=0.96,
        playing_efficiency=0.63,
        # Zen is level-2 (~1.75x tag magnitude of Hi-Lo), so per-TC slope is ~0.305%
        tc_edge_slope_pct=0.305,
    ),
    "ko": CountingSystemSpec(
        id="ko",
        name="Knock-Out (KO)",
        balanced=False,
        count_mode="running_count",
        requires_red_7_color=False,
        tags={
            "2": 1.0, "3": 1.0, "4": 1.0, "5": 1.0, "6": 1.0,
            "7": 1.0, "8": 0.0, "9": 0.0,
            "10": -1.0, "J": -1.0, "Q": -1.0, "K": -1.0, "A": -1.0,
        },
        red_7_tag=1.0,
        black_7_tag=1.0,
        betting_correlation=0.98,
        playing_efficiency=0.55,
        tc_edge_slope_pct=0.505,
        irc_offset=4.0,
        irc_per_deck=-4.0,  # 4D=-12, 6D=-20, 8D=-28
        pivot_count=4.0,
    ),
    "tko": CountingSystemSpec(
        id="tko",
        name="True-Counted KO (TKO)",
        balanced=False,
        count_mode="true_count",
        requires_red_7_color=False,
        tags={
            "2": 1.0, "3": 1.0, "4": 1.0, "5": 1.0, "6": 1.0,
            "7": 1.0, "8": 0.0, "9": 0.0,
            "10": -1.0, "J": -1.0, "Q": -1.0, "K": -1.0, "A": -1.0,
        },
        red_7_tag=1.0,
        black_7_tag=1.0,
        betting_correlation=0.98,
        playing_efficiency=0.55,
        tc_edge_slope_pct=0.515,
        irc_offset=0.0,
        irc_per_deck=-4.0,  # 0-pivot TKO: IRC = -4*decks, TC = RC / decks_rem, pivot at TC = 0 (~+2% adv offset vs Hi-Lo TC+4)
        pivot_count=0.0,
    ),
    "red_7": CountingSystemSpec(
        id="red_7",
        name="Red 7",
        balanced=False,
        count_mode="running_count",
        requires_red_7_color=True,
        tags={
            "2": 1.0, "3": 1.0, "4": 1.0, "5": 1.0, "6": 1.0,
            "7": 0.5, "8": 0.0, "9": 0.0,
            "10": -1.0, "J": -1.0, "Q": -1.0, "K": -1.0, "A": -1.0,
        },
        red_7_tag=1.0,
        black_7_tag=0.0,
        betting_correlation=0.98,
        playing_efficiency=0.54,
        tc_edge_slope_pct=0.51,
        irc_offset=0.0,
        irc_per_deck=-2.0,  # 4D=-8, 6D=-12, 8D=-16, Pivot = +2
        pivot_count=2.0,
    ),
}


def normalize_rank(rank: str) -> str:
    r = str(rank).strip().upper()
    if r == "T":
        r = "10"
    if r not in RANK_TO_INDEX:
        raise ValueError(f"Invalid card rank: {rank!r}")
    return r


def get_system_spec(system_id: str) -> CountingSystemSpec:
    spec = COUNTING_SYSTEMS.get(system_id)
    if spec is None:
        raise ValueError(f"Unsupported counting system: {system_id!r}")
    return spec


def compute_decks_remaining(cards_remaining: int) -> float:
    """Return remaining decks clamped to 0.25 minimum to avoid division blowup."""
    return max(0.25, cards_remaining / 52.0)


def compute_true_count(
    system_id: str,
    running_count: float,
    cards_remaining: int,
    total_decks: int,
) -> float:
    """
    Compute effective True Count for balanced and unbalanced systems.
    - Balanced (Hi-Lo, Wong Halves, Zen): RC / decks_remaining.
    - TKO (IRC = -4*D): RC / decks_remaining + 4.0 (aligned to Hi-Lo TC scale where 0 is neutral).
    - KO / Red 7 (RC mode): returns normalized Hi-Lo-equivalent TC for live EV/display while
      bet ramps and deviations use Running Count directly.
    """
    decks_rem = compute_decks_remaining(cards_remaining)
    if system_id in ("hi_lo", "wong_halves", "zen"):
        return round(running_count / decks_rem, 2)
    if system_id == "tko":
        # With IRC = -4*D, expected RC at neutral shoe with D_rem left is -4*D_rem -> RC/D_rem = -4.0.
        # Adding +4.0 aligns TKO TC directly onto the 0-neutral scale (so neutral = 0, pivot = +4).
        return round((running_count / decks_rem) + 4.0, 2)
    if system_id == "ko":
        # Neutral expected RC at D_rem remaining is 4 - 4*D_rem; deviation from neutral divided by D_rem.
        neutral_rc = 4.0 - 4.0 * decks_rem
        return round((running_count - neutral_rc) / decks_rem, 2)
    if system_id == "red_7":
        # Neutral expected RC at D_rem remaining is -2*D_rem.
        neutral_rc = -2.0 * decks_rem
        return round((running_count - neutral_rc) / decks_rem, 2)
    return round(running_count / decks_rem, 2)


def get_system_metadata() -> List[Dict]:
    """Return UI-friendly metadata for all supported counting systems."""
    result = []
    for spec in COUNTING_SYSTEMS.values():
        result.append({
            "id": spec.id,
            "name": spec.name,
            "balanced": spec.balanced,
            "count_mode": spec.count_mode,
            "requires_red_7_color": spec.requires_red_7_color,
            "tags": spec.tags,
            "red_7_tag": spec.red_7_tag,
            "black_7_tag": spec.black_7_tag,
            "irc_by_decks": {
                4: spec.initial_running_count(4),
                6: spec.initial_running_count(6),
                8: spec.initial_running_count(8),
            },
        })
    return result
