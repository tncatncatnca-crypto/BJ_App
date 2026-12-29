"""Pluggable card recognizer: white-card segmentation, top-left rank-corner extraction, and a hybrid
multi-scale template matcher + RapidOCR fallback, plus an HSV Red/Black 7 colour check.

Pipeline per seat/dealer ROI (all strictly in RAM):
  1. ``segment_cards`` - threshold white card faces, validate card-shaped blobs, split fanned/overlapped
     2-4+ card strips by locating each card's rank-corner ink cluster, and crop the rank glyph.
  2. ``TemplateCardRecognizer._read_glyph`` - multi-scale template match against saved corner templates;
     when the template score is weak, fall back to RapidOCR on a binarized, 2x-upscaled rank crop and
     combine both estimates (agreement raises confidence, disagreement lowers it).

Also includes baseline card-rank template bootstrapping and the user-initiated 'Grab Card Template from
ROI' calibration helper (saves ONLY tiny normalized 28x40 rank-corner glyph patches - never raw frames).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Protocol, Tuple

import numpy as np

from app.config import CARD_TEMPLATES_DIR, ensure_data_dirs
from app.math.counting import VALID_RANKS, normalize_rank
from app.vision.ocr_engine import run_ocr

try:
    import cv2
    HAS_CV2 = True
except ImportError:  # pragma: no cover
    cv2 = None  # type: ignore
    HAS_CV2 = False

TEMPLATE_W = 28
TEMPLATE_H = 40
SCALES = (0.85, 0.93, 1.0, 1.08, 1.16)

CARD_ASPECT = 0.714          # standard playing card width / height
TEMPLATE_ACCEPT = 0.72       # template score trusted directly (~1 ms, skipping RapidOCR)
TEMPLATE_MARGIN = 0.03       # required lead over the runner-up rank for that shortcut
UNREADABLE_CONF = 0.15       # confidence reported for a card-shaped blob with no readable rank corner

Rect = Tuple[int, int, int, int]


@dataclass
class DetectedCard:
    rank: str
    color: Optional[str]  # 'red' or 'black'
    confidence: float
    bbox: Rect  # (x, y, w, h) relative to ROI
    source: str = "template"  # 'template' | 'ocr' | 'template+ocr'
    suit: Optional[str] = None  # 'S' | 'H' | 'D' | 'C' (Task 8.2)
    suit_confidence: float = 0.0
    glare: bool = False      # rank corner washed out (low ink contrast)
    occluded: bool = False   # card-shaped blob whose corner could not be read


@dataclass
class CardRead:
    """Every card-shaped blob in an ROI, including unreadable ones (for guardrails & the PiP preview)."""

    bbox: Rect
    rank: Optional[str]
    color: Optional[str]
    suit: Optional[str]
    suit_confidence: float
    confidence: float
    source: str
    glare: bool
    occluded: bool

    def to_detected(self) -> Optional[DetectedCard]:
        if self.rank is None:
            return None
        return DetectedCard(
            rank=self.rank,
            color=self.color,
            confidence=self.confidence,
            bbox=self.bbox,
            source=self.source,
            suit=self.suit,
            suit_confidence=self.suit_confidence,
            glare=self.glare,
            occluded=self.occluded,
        )


@dataclass
class CardCandidate:
    """One segmented card: its visible region plus the cropped top-left rank corner (if any)."""

    bbox: Rect
    glyph_gray: Optional[np.ndarray] = None   # rank glyph only (grayscale)
    corner_bgr: Optional[np.ndarray] = None   # rank + suit corner (BGR) for the colour check
    suit_gray: Optional[np.ndarray] = None    # suit pip below the rank (grayscale), Task 8.2
    suit_bgr: Optional[np.ndarray] = None     # suit pip (BGR) for the colour check
    washed_out: bool = False                  # ink only found after adaptive/CLAHE re-threshold (glare)

    @property
    def readable(self) -> bool:
        return self.glyph_gray is not None


class CardRecognizer(Protocol):
    def recognize_cards_in_roi(
        self,
        roi_bgr: np.ndarray,
        studio: str = "evolution",
    ) -> Tuple[List[DetectedCard], Optional[float]]:
        """Return (detected_cards, lowest_candidate_confidence_or_None)."""
        ...


# ----------------------------------------------------------------------------------------------
# Glyph normalization & baseline templates
# ----------------------------------------------------------------------------------------------

def _drop_border_specks(binary_inv: np.ndarray) -> np.ndarray:
    """Remove small ink components touching the patch border (card edge lines, neighbour-card slivers).

    Stray border pixels otherwise inflate the glyph bounding box and squash the rank into part of the
    28x40 template (Task 8.2 root-cause fix for malformed live-grabbed templates).
    """
    n, labels, stats, _ = cv2.connectedComponentsWithStats(binary_inv, connectivity=8)
    if n <= 2:
        return binary_inv
    ph, pw = binary_inv.shape[:2]
    areas = stats[1:, cv2.CC_STAT_AREA]
    largest = int(areas.max()) if len(areas) else 0
    out = binary_inv.copy()
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        touches = x == 0 or y == 0 or x + w >= pw or y + h >= ph
        if area < max(3, 0.03 * largest) or (touches and area < 0.25 * largest):
            out[labels == i] = 0
    return out if cv2.countNonZero(out) > 0 else binary_inv


def _glyph_is_wellformed(tmpl: np.ndarray) -> bool:
    """A usable 28x40 rank template fills most of its height with one vertically contiguous ink block.

    Templates grabbed while the rank+suit pip (or card-edge lines) were inside the crop end up with the
    rank squashed into the top half and an empty band in the middle; those are ignored on load.
    """
    rows = (tmpl > 128).any(axis=1)
    if rows.sum() < 0.5 * len(rows):
        return False
    filled = np.where(rows)[0]
    longest_gap = 0
    gap = 0
    for r in range(int(filled[0]), int(filled[-1]) + 1):
        if rows[r]:
            gap = 0
        else:
            gap += 1
            longest_gap = max(longest_gap, gap)
    return longest_gap < 0.18 * len(rows)


def _normalize_glyph(gray_patch: np.ndarray) -> np.ndarray:
    """Normalize a cropped rank glyph patch to a crisp 28x40 binary-inverted template."""
    if not HAS_CV2:
        raise RuntimeError("OpenCV (cv2) is required for vision template processing.")
    if gray_patch.ndim == 3:
        gray_patch = cv2.cvtColor(gray_patch, cv2.COLOR_BGR2GRAY)
    # Otsu threshold: assume dark rank ink on bright white/light card face
    _, thresh = cv2.threshold(gray_patch, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    thresh = _drop_border_specks(thresh)
    coords = cv2.findNonZero(thresh)
    if coords is not None and len(coords) > 8:
        x, y, w, h = cv2.boundingRect(coords)
        thresh = thresh[y : y + h, x : x + w]
    return cv2.resize(thresh, (TEMPLATE_W, TEMPLATE_H), interpolation=cv2.INTER_AREA)


def bootstrap_baseline_templates(templates_root: Path = CARD_TEMPLATES_DIR) -> Dict[str, int]:
    """
    Generate clean baseline OpenCV rank templates (2-10, J, Q, K, A) for Evolution and Pragmatic
    so the vision pipeline works out of the box immediately after install. (Real stream fonts are
    covered by the RapidOCR fallback until the user grabs real templates.)
    """
    ensure_data_dirs()
    if not HAS_CV2:
        return {}
    created_counts: Dict[str, int] = {}
    studio_fonts = {
        "evolution": (cv2.FONT_HERSHEY_DUPLEX, 1.05, 2),
        "pragmatic": (cv2.FONT_HERSHEY_SIMPLEX, 1.0, 2),
    }
    for studio, (font, scale, thickness) in studio_fonts.items():
        s_dir = templates_root / studio
        s_dir.mkdir(parents=True, exist_ok=True)
        count = 0
        for rank in VALID_RANKS:
            t_path = s_dir / f"{rank}.png"
            if t_path.exists():
                count += 1
                continue
            canvas = np.full((64, 64), 255, dtype=np.uint8)
            r_scale = scale * (0.78 if rank == "10" else 1.0)
            (tw, th), _ = cv2.getTextSize(rank, font, r_scale, thickness)
            org_x = max(2, (64 - tw) // 2)
            org_y = max(th + 2, (64 + th) // 2)
            cv2.putText(canvas, rank, (org_x, org_y), font, r_scale, (0,), thickness, cv2.LINE_AA)
            norm = _normalize_glyph(canvas)
            cv2.imwrite(str(t_path), norm)
            count += 1
        created_counts[studio] = count
    return created_counts


def classify_card_color_hsv(patch_bgr: np.ndarray) -> str:
    """
    Classify card rank/suit ink color as 'red' or 'black' using HSV saturation & hue.
    Used especially for Red 7 (+1) vs Black 7 (0) with ~99.9% accuracy.
    """
    if not HAS_CV2 or patch_bgr.size == 0:
        return "black"
    hsv = cv2.cvtColor(patch_bgr, cv2.COLOR_BGR2HSV)
    # Red hues wrap around 0/180 in OpenCV HSV (H in [0..14] or [165..180]), with strong saturation
    mask_r1 = cv2.inRange(hsv, np.array([0, 70, 50]), np.array([15, 255, 255]))
    mask_r2 = cv2.inRange(hsv, np.array([165, 70, 50]), np.array([180, 255, 255]))
    red_pixels = int(cv2.countNonZero(mask_r1) + cv2.countNonZero(mask_r2))
    # Dark ink pixels (low value, low saturation)
    mask_dark = cv2.inRange(hsv, np.array([0, 0, 0]), np.array([180, 90, 120]))
    dark_pixels = int(cv2.countNonZero(mask_dark))
    if red_pixels > 8 and red_pixels >= max(10, int(dark_pixels * 0.35)):
        return "red"
    return "black"


# ----------------------------------------------------------------------------------------------
# Suit pip classification (Task 8.2): colour narrows the pair (red -> H/D, black -> S/C), shape decides.
# ----------------------------------------------------------------------------------------------

SUIT_SYMBOLS: Dict[str, str] = {"S": "♠", "H": "♥", "D": "♦", "C": "♣"}
SUIT_SIZE = 24


def draw_suit(canvas: np.ndarray, cx: int, cy: int, size: int, suit: str, color) -> None:
    """Draw a filled suit symbol centred at (cx, cy) inside a ``size`` x ``size`` box (OpenCV primitives)."""
    r = size / 2.0

    def p(x: float, y: float) -> Tuple[int, int]:
        return int(round(cx + x * r)), int(round(cy + y * r))

    def circ(x: float, y: float, rad: float) -> None:
        cv2.circle(canvas, p(x, y), max(1, int(round(rad * r))), color, -1, cv2.LINE_AA)

    def poly(*pts: Tuple[float, float]) -> None:
        cv2.fillPoly(canvas, [np.array([p(x, y) for x, y in pts], dtype=np.int32)], color, cv2.LINE_AA)

    if suit == "H":
        circ(-0.48, -0.42, 0.5)
        circ(0.48, -0.42, 0.5)
        poly((-0.97, -0.3), (0.97, -0.3), (0.0, 1.0))
    elif suit == "D":
        poly((0.0, -1.0), (0.72, 0.0), (0.0, 1.0), (-0.72, 0.0))
    elif suit == "S":
        poly((0.0, -1.0), (-0.95, 0.22), (0.95, 0.22))
        circ(-0.47, 0.25, 0.47)
        circ(0.47, 0.25, 0.47)
        poly((0.0, 0.2), (-0.38, 1.0), (0.38, 1.0))
    elif suit == "C":
        circ(0.0, -0.5, 0.42)
        circ(-0.52, 0.12, 0.42)
        circ(0.52, 0.12, 0.42)
        poly((0.0, -0.1), (-0.34, 1.0), (0.34, 1.0))


def _normalize_suit(gray_patch: np.ndarray) -> Optional[np.ndarray]:
    """Binarize a suit pip (ink -> 255), keep the main blob, and pad/resize it to a square SUIT_SIZE patch."""
    if gray_patch is None or gray_patch.size == 0 or min(gray_patch.shape[:2]) < 3:
        return None
    g = gray_patch if gray_patch.ndim == 2 else cv2.cvtColor(gray_patch, cv2.COLOR_BGR2GRAY)
    if float(g.std()) < 8.0:
        return None
    _, th = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    th = _drop_border_specks(th)
    coords = cv2.findNonZero(th)
    if coords is None or len(coords) < 6:
        return None
    x, y, w, h = cv2.boundingRect(coords)
    th = th[y : y + h, x : x + w]
    side = max(w, h)
    sq = np.zeros((side, side), dtype=np.uint8)
    sq[(side - h) // 2 : (side - h) // 2 + h, (side - w) // 2 : (side - w) // 2 + w] = th
    return cv2.resize(sq, (SUIT_SIZE, SUIT_SIZE), interpolation=cv2.INTER_AREA)


_SUIT_TEMPLATES: Dict[str, List[np.ndarray]] = {}


def _suit_templates() -> Dict[str, List[np.ndarray]]:
    """Procedural suit templates rendered once in RAM at several pip sizes / aspect ratios, so tiny
    anti-aliased stream pips (8-14 px) are compared against equally degraded references."""
    if not _SUIT_TEMPLATES and HAS_CV2:
        for suit in SUIT_SYMBOLS:
            variants: List[np.ndarray] = []
            for size in (9, 12, 16, 48):
                for sx in (1.0, 0.88):
                    pad = max(4, size // 2)
                    dim = size + 2 * pad
                    canvas = np.full((dim, dim), 255, dtype=np.uint8)
                    draw_suit(canvas, dim // 2, dim // 2, size, suit, (0,))
                    if abs(sx - 1.0) > 1e-3:
                        canvas = cv2.resize(canvas, (max(4, int(dim * sx)), dim), interpolation=cv2.INTER_AREA)
                    norm = _normalize_suit(canvas)
                    if norm is not None:
                        variants.append(norm)
            _SUIT_TEMPLATES[suit] = variants
    return _SUIT_TEMPLATES


def classify_suit(suit_gray: Optional[np.ndarray], color: Optional[str]) -> Tuple[Optional[str], float]:
    """Classify a suit pip -> (suit code 'S'|'H'|'D'|'C' or None, confidence)."""
    if not HAS_CV2 or suit_gray is None:
        return None, 0.0
    norm = _normalize_suit(suit_gray)
    if norm is None:
        return None, 0.0
    allowed = ("H", "D") if color == "red" else ("S", "C") if color == "black" else tuple(SUIT_SYMBOLS)
    scores: Dict[str, float] = {}
    for suit in allowed:
        best = -1.0
        for tmpl in _suit_templates().get(suit, []):
            best = max(best, float(cv2.matchTemplate(norm, tmpl, cv2.TM_CCOEFF_NORMED)[0, 0]))
        scores[suit] = best
    ordered = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_suit, best = ordered[0]
    second = ordered[1][1] if len(ordered) > 1 else -1.0
    if best < 0.12:
        return None, round(max(0.0, best), 4)
    margin = best - second
    conf = min(0.99, max(0.25, best) * (1.0 if margin >= 0.06 else 0.65 + 5.0 * max(0.0, margin)))
    return best_suit, round(conf, 4)


# ----------------------------------------------------------------------------------------------
# White card segmentation + rank-corner extraction
# ----------------------------------------------------------------------------------------------

def _ink_clusters(ink: np.ndarray, gap: int) -> List[Tuple[int, int, int, int]]:
    """Group ink columns into clusters -> [(x0, x1, y0, y1)] sorted left to right.

    A rank and the suit pip below it share the same columns so they land in one cluster (the rank
    corner). Neighbouring clusters that sit on the same text line merge when the gap is small compared
    with the glyph height (e.g. the two digits of '10'), or smaller than ``gap`` pixels.
    """
    cols = ink.any(axis=0)
    runs: List[List[int]] = []
    x = 0
    n = len(cols)
    while x < n:
        if cols[x]:
            x0 = x
            while x < n and cols[x]:
                x += 1
            runs.append([x0, x - 1])
        else:
            x += 1

    def extent(x0: int, x1: int) -> Optional[Tuple[int, int, int, int]]:
        sub = ink[:, x0 : x1 + 1]
        if int(sub.sum()) < 6:
            return None
        rows = np.where(sub.any(axis=1))[0]
        return (x0, x1, int(rows[0]), int(rows[-1]))

    merged: List[List[int]] = []
    for run in runs:
        if merged and run[0] - merged[-1][1] - 1 <= 1:
            merged[-1][1] = run[1]
        else:
            merged.append(run)
    clusters = [c for c in (extent(a, b) for a, b in merged) if c is not None]

    out: List[Tuple[int, int, int, int]] = []
    for c in clusters:
        if out:
            px0, px1, py0, py1 = out[-1]
            cx0, cx1, cy0, cy1 = c
            ph, ch = py1 - py0 + 1, cy1 - cy0 + 1
            overlap = min(py1, cy1) - max(py0, cy0) + 1
            gap_px = cx0 - px1 - 1
            same_line = overlap >= 0.6 * min(ph, ch)
            if gap_px <= gap or (same_line and gap_px <= 0.35 * max(ph, ch)):
                out[-1] = (px0, cx1, min(py0, cy0), max(py1, cy1))
                continue
        out.append(c)
    return out


def _rank_and_suit_rows(
    ink: np.ndarray, x0: int, x1: int, y0: int, y1: int
) -> Tuple[int, int, Optional[int], Optional[int]]:
    """Split a corner ink cluster into (rank_y0, rank_y1, suit_y0, suit_y1) inclusive."""
    sub = ink[y0 : y1 + 1, x0 : x1 + 1]
    rows = sub.any(axis=1)
    runs: List[Tuple[int, int]] = []
    r = 0
    while r < len(rows):
        if rows[r]:
            s = r
            while r < len(rows) and rows[r]:
                r += 1
            runs.append((s, r - 1))
        else:
            r += 1
    tall = [rr for rr in runs if rr[1] - rr[0] + 1 >= 3]
    if len(tall) >= 2:
        # First substantial run is the rank; second run (>= 3 px) is the suit pip directly below it
        rank_runs = [rr for rr in tall if rr[1] - rr[0] + 1 >= 5]
        r_run = rank_runs[0] if rank_runs else tall[0]
        below = [rr for rr in tall if rr[0] > r_run[1]]
        if below:
            return y0 + r_run[0], y0 + r_run[1], y0 + below[0][0], y0 + below[0][1]
        return y0 + tall[0][0], y0 + tall[0][1], y0 + tall[1][0], y0 + tall[1][1]
    height = y1 - y0 + 1
    width = x1 - x0 + 1
    if len(runs) == 1 and height / float(max(1, width)) > 1.9:
        # Rank and suit touch (no gap): the rank is the upper ~60% and the suit pip is the lower ~40%.
        split = y0 + max(5, int(round(height * 0.6)))
        return y0, split - 1, split, y1
    return y0, y1, None, None


def _rank_rows(ink: np.ndarray, x0: int, x1: int, y0: int, y1: int) -> Tuple[int, int]:
    """Rows (y0, y1 inclusive) of the rank glyph inside a corner cluster (rank above suit pip)."""
    ry0, ry1, _, _ = _rank_and_suit_rows(ink, x0, x1, y0, y1)
    return ry0, ry1


def preprocess_card_crop(patch_bgr: np.ndarray) -> Tuple[np.ndarray, float]:
    """Glare reduction & contrast recovery on a small card-corner crop (CLAHE on LAB-L + specular inpaint).

    Returns ``(enhanced_gray, glare_fraction)``. Only invoked on low-confidence / washed-out cards so
    clean frames pay zero extra cost.
    """
    if patch_bgr is None or patch_bgr.size == 0 or not HAS_CV2:
        return np.zeros((1, 1), dtype=np.uint8), 0.0
    hsv = cv2.cvtColor(patch_bgr, cv2.COLOR_BGR2HSV)
    # Specular reflection pixels: near-white saturation with blown-out brightness
    glare_mask = ((hsv[..., 2] > 246) & (hsv[..., 1] < 18)).astype(np.uint8) * 255
    glare_frac = float(np.count_nonzero(glare_mask)) / float(max(1, glare_mask.size))
    work = patch_bgr
    # Only inpaint localized glare spots (if > 60% of the patch is bright white card stock, don't erase it)
    if 0.04 <= glare_frac <= 0.55 and min(patch_bgr.shape[:2]) >= 6:
        work = cv2.inpaint(patch_bgr, glare_mask, 2, cv2.INPAINT_TELEA)
    lab = cv2.cvtColor(work, cv2.COLOR_BGR2LAB)
    clahe = cv2.createCLAHE(clipLimit=2.4, tileGridSize=(4, 4))
    l_eq = clahe.apply(lab[..., 0])
    return l_eq, glare_frac


def _blob_to_candidates(
    gray: np.ndarray,
    bgr: np.ndarray,
    core: np.ndarray,
    rect: Rect,
) -> List[CardCandidate]:
    """Split one white blob into card candidates and crop each card's rank corner."""
    x, y, w, h = rect
    core_sub = core[y : y + h, x : x + w]
    gray_sub = gray[y : y + h, x : x + w]
    bgr_sub = bgr[y : y + h, x : x + w]
    sat_sub = cv2.cvtColor(bgr_sub, cv2.COLOR_BGR2HSV)[..., 1]
    core_vals = gray_sub[core_sub > 0]
    card_bg = float(np.percentile(core_vals, 85)) if core_vals.size > 0 else 235.0
    dark_thresh = min(155.0, max(95.0, card_bg - 35.0))
    # Capture both dark ink and warm/bright-lit saturated red ink (hearts/diamonds) on live video
    full_ink = (
        ((gray_sub < dark_thresh) | ((gray_sub < card_bg - 22.0) & (sat_sub > 55)))
        & (core_sub > 0)
    ).astype(np.uint8)

    # Reject discard-tray / dealing-shoe stacked card edges (dense horizontal parallel stripes across center)
    if h >= 24 and w >= 16:
        mid_profile = gray[y : y + h, x + w // 4 : x + (3 * w) // 4].mean(axis=1)
        diffs = np.diff(mid_profile.astype(np.float32))
        strong_flips = int(np.sum((diffs[:-1] * diffs[1:] < 0) & (np.abs(diffs[:-1]) > 14.0)))
        if strong_flips >= 10 and (strong_flips / float(h)) > 0.16:
            return []

    # Estimate single-card height/width even when 2-4 cards are diagonally staggered vertically
    col_white = (core_sub > 0).sum(axis=0)
    est_card_h = max(18, int(np.percentile(col_white[col_white > 0], 55))) if np.any(col_white > 0) else h
    wc = est_card_h * CARD_ASPECT
    band_h = max(10, int(0.62 * est_card_h))

    # Build a per-column upper-corner mask anchored to each column's local topmost white pixel
    # so diagonally staggered Evolution hands (Card 2 dealt up-and-right of Card 1) expose both corners.
    has_white = core_sub > 0
    top_y = np.argmax(has_white, axis=0)
    rows_grid = np.arange(h)[:, None]
    upper_mask = has_white & (rows_grid < (top_y[None, :] + band_h))

    # Drop thin full-height lines (card edge shadows between overlapped cards)
    edge_cols = (full_ink & upper_mask).sum(axis=0) >= 0.85 * band_h
    full_ink[:, edge_cols] = 0
    ink = (full_ink * upper_mask).astype(np.uint8)

    clusters = _ink_clusters(ink, gap=max(2, int(0.08 * wc)))
    multi = w > wc * 1.28
    if multi:
        left_last = w - wc
        clusters = [c for c in clusters if c[0] <= left_last + 0.42 * wc]
    elif clusters:
        clusters = clusters[:1]  # single card: the leftmost cluster is the corner index

    washed_out = False
    if not clusters:
        # Glare recovery pass: low-contrast washed-out ink may still be visible under adaptive contrast
        sub_bgr = bgr[y : y + h, x : x + w]
        enh_gray, _ = preprocess_card_crop(sub_bgr)
        if float(enh_gray.std()) >= 14.0:
            # Local adaptive threshold picks up faded ink under glare while ignoring uniform white rectangles
            local_mean = cv2.GaussianBlur(enh_gray, (11, 11), 0)
            glare_ink = ((enh_gray.astype(np.int16) < local_mean.astype(np.int16) - 18) & (core_sub > 0)).astype(np.uint8)
            glare_ink[:, edge_cols] = 0
            g_clusters = _ink_clusters((glare_ink * upper_mask).astype(np.uint8), gap=max(2, int(0.08 * wc)))
            if g_clusters:
                full_ink = glare_ink
                clusters = g_clusters[:1] if not multi else [c for c in g_clusters if c[0] <= (w - wc) + 0.42 * wc]
                washed_out = True

    # Reject landscape single-card blobs (e.g. 16:9 YouTube thumbnails / UI banners) that don't form a real card fan
    if not multi and (h / float(max(1, w))) < 0.90:
        return []

    if not clusters:
        # Card-shaped white blob without any readable ink (glare / washed-out / face-down).
        aspect = h / float(max(1, w))
        if 1.1 <= aspect <= 1.95 and float((core_sub > 0).mean()) >= 0.72:
            return [CardCandidate(bbox=(x, y, w, h), washed_out=True)]
        return []

    cands: List[CardCandidate] = []
    for i, (cx0, cx1, cy0, cy1) in enumerate(clusters):
        width = cx1 - cx0 + 1
        ref_w = (w if not multi else wc)
        if width > 0.78 * ref_w:
            cx1 = cx0 + max(4, int(0.35 * ref_w))  # corner merged with centre art: keep the left part
        local_limit = min(h, int(top_y[cx0]) + int(0.9 * est_card_h))
        if cy1 >= int(top_y[cx0]) + band_h - 1:
            while cy1 + 1 < local_limit and full_ink[cy1 + 1, cx0 : cx1 + 1].any():
                cy1 += 1
        sub_ink = full_ink[: max(cy1 + 1, band_h)]
        ry0, ry1, sy0, sy1 = _rank_and_suit_rows(sub_ink, cx0, cx1, cy0, cy1)
        gx0 = max(0, x + cx0 - 1)
        gx1 = min(gray.shape[1], x + cx1 + 2)
        gy0 = max(0, y + ry0 - 1)
        gy1 = min(gray.shape[0], y + ry1 + 2)
        cy_end = min(gray.shape[0], y + cy1 + 2)
        glyph = gray[gy0:gy1, gx0:gx1].copy()
        corner = bgr[gy0:cy_end, gx0:gx1].copy()

        suit_gray: Optional[np.ndarray] = None
        suit_bgr: Optional[np.ndarray] = None
        if sy0 is not None and sy1 is not None and sy1 > sy0:
            sg0 = max(0, y + sy0 - 1)
            sg1 = min(gray.shape[0], y + sy1 + 2)
            suit_gray = gray[sg0:sg1, gx0:gx1].copy()
            suit_bgr = bgr[sg0:sg1, gx0:gx1].copy()
        else:
            # Fallback: probe directly below the rank glyph for slightly lighter or wider suit pips
            rank_h = max(6, ry1 - ry0 + 1)
            sg0 = min(gray.shape[0] - 1, y + ry1 + 2)
            sg1 = min(gray.shape[0], y + ry1 + max(8, int(round(rank_h * 1.15))))
            sx0 = max(0, gx0 - 3)
            sx1 = min(gray.shape[1], gx1 + 3)
            if sg1 - sg0 >= 4 and sx1 - sx0 >= 4:
                probe = gray[sg0:sg1, sx0:sx1]
                if float(probe.std()) >= 12.0 and float(probe.min()) < 200.0:
                    suit_gray = probe.copy()
                    suit_bgr = bgr[sg0:sg1, sx0:sx1].copy()

        nxt = clusters[i + 1][0] if i + 1 < len(clusters) else cx0 + int(wc)
        card_w = max(8, min(int(wc), nxt - cx0)) if multi else w
        cands.append(
            CardCandidate(
                bbox=(x + cx0, y, card_w, h),
                glyph_gray=glyph,
                corner_bgr=corner,
                suit_gray=suit_gray,
                suit_bgr=suit_bgr,
                washed_out=washed_out,
            )
        )
    return cands


def segment_cards(roi_bgr: np.ndarray) -> List[CardCandidate]:
    """Segment the white card faces in a seat/dealer ROI into ordered card candidates.

    Handles single cards, tilted cards, gap-separated cards, and horizontally or diagonally fanned
    2-4+ card strips. Empty felt, hollow betting circles, chips, and text labels yield no candidates.
    """
    if not HAS_CV2 or roi_bgr is None or roi_bgr.size == 0:
        return []
    h_roi, w_roi = roi_bgr.shape[:2]
    if h_roi < 20 or w_roi < 14:
        return []

    gray = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY)
    sat = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV)[..., 1]
    min_h = max(18, int(0.14 * h_roi))
    min_area = max(160, int(0.012 * w_roi * h_roi))

    def _find_card_blobs(gray_min: int, sat_max: int) -> Tuple[np.ndarray, List[Rect]]:
        white = (((gray >= gray_min) & (sat <= sat_max)).astype(np.uint8)) * 255
        white = cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        white = cv2.morphologyEx(white, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        contours, _ = cv2.findContours(white, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        filled_mask = np.zeros_like(white)
        found: List[Rect] = []
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            if h < min_h or w < 12 or w * h < min_area:
                continue
            if h / float(w) < 0.25 or h / float(w) > 3.2:
                continue
            # Actual bright-white pixel density rejects hollow rings & thin text ('SIT HERE')
            white_density = float((white[y : y + h, x : x + w] > 0).mean())
            if white_density < 0.42:
                continue
            (_, _), (rw, rh), _ = cv2.minAreaRect(cnt)
            rot_area = max(1.0, float(rw * rh))
            cnt_area = float(cv2.contourArea(cnt))
            # Accept upright/tilted rectangles (cnt_area/rot_area >= 0.70) or multi-card staggered fans
            if (cnt_area / rot_area) < 0.70 and (cnt_area / float(w * h)) < 0.46:
                continue
            cv2.drawContours(filled_mask, [cnt], -1, 255, -1)
            found.append((x, y, w, h))
        return filled_mask, found

    filled, rects = _find_card_blobs(168, 70)
    if not rects:
        # Fallback for shaded or warm-lit live-dealer video cards where white stock dips below gray=168
        filled, rects = _find_card_blobs(138, 88)
    if not rects:
        return []
    core = cv2.erode(filled, np.ones((3, 3), np.uint8))

    out: List[CardCandidate] = []
    for rect in sorted(rects, key=lambda r: (r[0], r[1])):
        out.extend(_blob_to_candidates(gray, roi_bgr, core, rect))
    return out


# ----------------------------------------------------------------------------------------------
# Rank OCR fallback
# ----------------------------------------------------------------------------------------------

_OCR_RANK_MAP: Dict[str, str] = {
    "A": "A", "K": "K", "Q": "Q", "J": "J",
    "2": "2", "3": "3", "4": "4", "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
    "10": "10", "1O": "10", "IO": "10", "I0": "10", "L0": "10", "1D": "10", "LO": "10", "10.": "10",
    "B": "8", "S": "5", "Z": "2", "G": "6",
}


def _map_ocr_text_to_rank(text: str) -> Optional[str]:
    cleaned = "".join(ch for ch in text.upper() if ch.isalnum())
    return _OCR_RANK_MAP.get(cleaned)


def _ocr_rank(glyph_gray: np.ndarray) -> Tuple[Optional[str], float]:
    """Single-pass RapidOCR read of a rank glyph (~15 ms): binarize, tight-crop, 2x bicubic upscale."""
    if glyph_gray is None or glyph_gray.size == 0:
        return None, 0.0
    if glyph_gray.shape[0] < 6 or glyph_gray.shape[1] < 3:
        return None, 0.0
    g = glyph_gray if glyph_gray.ndim == 2 else cv2.cvtColor(glyph_gray, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)  # ink black on white
    ys, xs = np.where(binary == 0)
    if len(xs) < 8:
        return None, 0.0
    binary = binary[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    if binary.shape[0] < 5 or binary.shape[1] < 2:
        return None, 0.0

    up = cv2.resize(binary, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    up = cv2.copyMakeBorder(up, 14, 14, 40, 40, cv2.BORDER_CONSTANT, value=255)
    best_rank: Optional[str] = None
    best_score = 0.0
    for text, score in run_ocr(
        cv2.cvtColor(up, cv2.COLOR_GRAY2BGR), use_det=False, use_cls=False, use_rec=True
    ):
        rank = _map_ocr_text_to_rank(text)
        if rank is not None and score > best_score:
            best_rank, best_score = rank, score
    return best_rank, best_score


class TemplateCardRecognizer:
    """Hybrid card recognizer: segmentation + multi-scale template match + RapidOCR fallback."""

    def __init__(self, templates_root: Path = CARD_TEMPLATES_DIR, enable_ocr: bool = True) -> None:
        self.templates_root = templates_root
        self.enable_ocr = enable_ocr
        self._templates: Dict[str, Dict[str, np.ndarray]] = {}
        self._ocr_cache: Dict[bytes, Tuple[Optional[str], float]] = {}
        self.reload_templates()
        _suit_templates()

    def reload_templates(self) -> None:
        """Load all studio rank templates into memory (skipping malformed disk templates in favor of RAM baselines)."""
        bootstrap_baseline_templates(self.templates_root)
        self._templates.clear()
        self._ocr_cache.clear()
        if not HAS_CV2:
            return
        studio_fonts = {
            "evolution": (cv2.FONT_HERSHEY_DUPLEX, 1.05, 2),
            "pragmatic": (cv2.FONT_HERSHEY_SIMPLEX, 1.0, 2),
        }
        for studio_dir in self.templates_root.iterdir():
            if not studio_dir.is_dir():
                continue
            font, scale, thickness = studio_fonts.get(studio_dir.name, studio_fonts["evolution"])
            studio_map: Dict[str, np.ndarray] = {}
            for rank in VALID_RANKS:
                p = studio_dir / f"{rank}.png"
                loaded: Optional[np.ndarray] = None
                if p.exists():
                    img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
                    if img is not None:
                        resized = cv2.resize(img, (TEMPLATE_W, TEMPLATE_H), interpolation=cv2.INTER_AREA)
                        if _glyph_is_wellformed(resized):
                            loaded = resized
                if loaded is None:
                    # Synthesize clean baseline template in RAM without overwriting user files on disk
                    canvas = np.full((64, 64), 255, dtype=np.uint8)
                    r_scale = scale * (0.78 if rank == "10" else 1.0)
                    (tw, th), _ = cv2.getTextSize(rank, font, r_scale, thickness)
                    org_x = max(2, (64 - tw) // 2)
                    org_y = max(th + 2, (64 + th) // 2)
                    cv2.putText(canvas, rank, (org_x, org_y), font, r_scale, (0,), thickness, cv2.LINE_AA)
                    loaded = _normalize_glyph(canvas)
                studio_map[rank] = loaded
            if studio_map:
                self._templates[studio_dir.name] = studio_map

    def list_templates(self) -> Dict[str, List[str]]:
        return {studio: sorted(ranks.keys(), key=lambda r: VALID_RANKS.index(r)) for studio, ranks in self._templates.items()}

    def _get_studio_templates(self, studio: str) -> Dict[str, np.ndarray]:
        if studio in self._templates:
            return self._templates[studio]
        if "evolution" in self._templates:
            return self._templates["evolution"]
        return next(iter(self._templates.values()), {})

    # -- scoring ---------------------------------------------------------------------------------

    @staticmethod
    def _scaled_variants(norm: np.ndarray) -> List[np.ndarray]:
        variants: List[np.ndarray] = []
        for scale in SCALES:
            if abs(scale - 1.0) < 1e-3:
                variants.append(norm)
                continue
            sw = max(12, int(round(TEMPLATE_W * scale)))
            sh = max(16, int(round(TEMPLATE_H * scale)))
            tmp = cv2.resize(norm, (sw, sh), interpolation=cv2.INTER_AREA)
            scaled = np.zeros((TEMPLATE_H, TEMPLATE_W), dtype=np.uint8)
            ox = (TEMPLATE_W - sw) // 2
            oy = (TEMPLATE_H - sh) // 2
            src_x0, src_y0 = max(0, -ox), max(0, -oy)
            dst_x0, dst_y0 = max(0, ox), max(0, oy)
            copy_w = min(sw - src_x0, TEMPLATE_W - dst_x0)
            copy_h = min(sh - src_y0, TEMPLATE_H - dst_y0)
            scaled[dst_y0 : dst_y0 + copy_h, dst_x0 : dst_x0 + copy_w] = tmp[
                src_y0 : src_y0 + copy_h, src_x0 : src_x0 + copy_w
            ]
            variants.append(scaled)
        return variants

    def _template_scores(
        self, norm: np.ndarray, templates: Dict[str, np.ndarray]
    ) -> Tuple[Optional[str], float, float]:
        """Multi-scale match -> (best_rank, best_score, best_score_of_any_other_rank)."""
        per_rank: Dict[str, float] = {}
        for scaled in self._scaled_variants(norm):
            for rank, tmpl in templates.items():
                score = float(cv2.matchTemplate(scaled, tmpl, cv2.TM_CCOEFF_NORMED)[0, 0])
                if score > per_rank.get(rank, -1.0):
                    per_rank[rank] = score
        if not per_rank:
            return None, 0.0, 0.0
        ordered = sorted(per_rank.items(), key=lambda kv: kv[1], reverse=True)
        best_rank, best = ordered[0]
        second = ordered[1][1] if len(ordered) > 1 else 0.0
        return best_rank, max(0.0, min(1.0, best)), max(0.0, second)

    def _cached_ocr(self, glyph_gray: np.ndarray, norm: np.ndarray) -> Tuple[Optional[str], float]:
        # Perceptual 8x12 binary hash tolerates 1-2 px live JPEG jitter -> massive cache-hit speedup
        small = cv2.resize(norm, (8, 12), interpolation=cv2.INTER_AREA)
        key = np.packbits((small > 127).astype(np.uint8)).tobytes()
        hit = self._ocr_cache.get(key)
        if hit is not None:
            return hit
        result = _ocr_rank(glyph_gray)
        if len(self._ocr_cache) > 512:
            self._ocr_cache.clear()
        self._ocr_cache[key] = result
        return result

    def _read_glyph(
        self, glyph_gray: np.ndarray, templates: Dict[str, np.ndarray]
    ) -> Tuple[Optional[str], float, str]:
        """Hybrid read of one rank-corner glyph -> (rank, confidence, source)."""
        if glyph_gray.shape[0] < 6 or glyph_gray.shape[1] < 3 or float(np.std(glyph_gray)) < 12.0:
            return None, UNREADABLE_CONF, "template"
        norm = _normalize_glyph(glyph_gray)
        t_rank, t_score, t_second = self._template_scores(norm, templates)
        if t_rank is not None and t_score >= TEMPLATE_ACCEPT and (t_score - t_second) >= TEMPLATE_MARGIN:
            return normalize_rank(t_rank), round(t_score, 4), "template"
        if not self.enable_ocr:
            return (normalize_rank(t_rank) if t_rank else None), round(t_score, 4), "template"

        o_rank, o_score = self._cached_ocr(glyph_gray, norm)
        if o_rank is None:
            return (normalize_rank(t_rank) if t_rank else None), round(t_score, 4), "template"
        if t_rank == o_rank:
            conf = 1.0 - (1.0 - max(0.0, t_score)) * (1.0 - o_score)
            return normalize_rank(o_rank), round(min(0.99, conf), 4), "template+ocr"
        if o_score >= t_score:
            return normalize_rank(o_rank), round(max(o_score * 0.88, o_score if t_score < 0.35 else 0.0), 4), "ocr"
        return (normalize_rank(t_rank) if t_rank else None), round(t_score * 0.88, 4), "template"

    def _read_candidate(
        self, cand: CardCandidate, templates: Dict[str, np.ndarray]
    ) -> CardRead:
        """Two-pass read of one CardCandidate (fast path, then CLAHE/glare-inpaint retry on low confidence) + suit."""
        if not cand.readable or cand.glyph_gray is None:
            return CardRead(
                bbox=cand.bbox,
                rank=None,
                color=None,
                suit=None,
                suit_confidence=0.0,
                confidence=UNREADABLE_CONF,
                source="template",
                glare=cand.washed_out,
                occluded=True,
            )

        rank, conf, source = self._read_glyph(cand.glyph_gray, templates)
        glare = cand.washed_out

        # Second pass only when the corner actually has glare/low contrast (never double-OCR crisp non-card noise)
        glyph_std = float(cand.glyph_gray.std())
        if (
            conf < TEMPLATE_ACCEPT
            and (cand.washed_out or glyph_std < 42.0)
            and cand.corner_bgr is not None
            and cand.glyph_gray.size > 0
        ):
            gh, gw = cand.glyph_gray.shape[:2]
            rank_bgr = cand.corner_bgr[:gh, :gw]
            enh_gray, glare_frac = preprocess_card_crop(rank_bgr)
            if glare_frac >= 0.08 or glyph_std < 38.0:
                glare = True
            r2, c2, s2 = self._read_glyph(enh_gray, templates)
            if r2 is not None and c2 > conf:
                rank, conf, source = r2, c2, s2
                glare = True

        color_patch = cand.suit_bgr if cand.suit_bgr is not None and cand.suit_bgr.size > 0 else cand.corner_bgr
        color = classify_card_color_hsv(color_patch) if color_patch is not None else None
        suit, suit_conf = classify_suit(cand.suit_gray, color)
        if suit is None and cand.suit_bgr is not None and glare:
            enh_suit, _ = preprocess_card_crop(cand.suit_bgr)
            suit, suit_conf = classify_suit(enh_suit, color)

        return CardRead(
            bbox=cand.bbox,
            rank=rank,
            color=color,
            suit=suit,
            suit_confidence=suit_conf,
            confidence=conf,
            source=source,
            glare=glare,
            occluded=(rank is None),
        )

    # -- public API ------------------------------------------------------------------------------

    def recognize_candidates(
        self,
        candidates: List[CardCandidate],
        studio: str = "evolution",
    ) -> Tuple[List[CardRead], Optional[float]]:
        """Recognize an already-segmented list of CardCandidates (used by table-wide discovery)."""
        if not HAS_CV2:
            return [], None
        templates = self._get_studio_templates(studio)
        if not templates:
            return [], None
        reads: List[CardRead] = []
        lowest_conf: Optional[float] = None
        for cand in candidates:
            rd = self._read_candidate(cand, templates)
            reads.append(rd)
            if lowest_conf is None or rd.confidence < lowest_conf:
                lowest_conf = rd.confidence
        return reads, lowest_conf

    def recognize_reads_in_roi(
        self,
        roi_bgr: np.ndarray,
        studio: str = "evolution",
    ) -> Tuple[List[CardRead], Optional[float]]:
        """Segment and recognize all card blobs in an ROI, returning full CardRead objects (rank, suit, glare, occluded)."""
        if not HAS_CV2:
            return [], None
        return self.recognize_candidates(segment_cards(roi_bgr), studio=studio)

    def recognize_cards_in_roi(
        self,
        roi_bgr: np.ndarray,
        studio: str = "evolution",
    ) -> Tuple[List[DetectedCard], Optional[float]]:
        reads, lowest_conf = self.recognize_reads_in_roi(roi_bgr, studio=studio)
        detected = [d for d in (r.to_detected() for r in reads) if d is not None]
        return detected, lowest_conf

    def capture_template_from_frame(
        self,
        frame_bytes: bytes,
        roi_norm: Dict[str, float],
        studio: str,
        rank: str,
        card_index: int = 0,
    ) -> Dict[str, object]:
        """
        'Grab Card Template from ROI' calibration helper:
        Decodes the frame strictly in RAM, segments the cards inside the ROI, extracts the chosen card's
        top-left rank-corner glyph (``card_index`` 0 = leftmost), saves ONLY that tiny 28x40 template PNG,
        and reloads templates.
        """
        if not HAS_CV2:
            raise RuntimeError("OpenCV (cv2) is required to capture card templates.")
        norm_rank = normalize_rank(rank)
        studio_clean = "pragmatic" if studio.lower() == "pragmatic" else "evolution"

        arr = np.frombuffer(frame_bytes, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError("Could not decode live calibration frame.")
        fh, fw = frame.shape[:2]
        x0 = max(0, min(fw - 2, int(round(float(roi_norm["x"]) * fw))))
        y0 = max(0, min(fh - 2, int(round(float(roi_norm["y"]) * fh))))
        x1 = max(x0 + 2, min(fw, int(round((float(roi_norm["x"]) + float(roi_norm["w"])) * fw))))
        y1 = max(y0 + 2, min(fh, int(round((float(roi_norm["y"]) + float(roi_norm["h"])) * fh))))
        crop = frame[y0:y1, x0:x1].copy()

        candidates = [c for c in segment_cards(crop) if c.readable]
        used_corner = True
        if candidates:
            idx = max(0, min(len(candidates) - 1, int(card_index)))
            glyph_patch = candidates[idx].glyph_gray
        else:
            # The ROI may be drawn tightly over just a rank corner: accept it only if it is mostly card-white.
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            if float((gray >= 168).mean()) < 0.5:
                raise ValueError("No card detected inside the selected ROI — draw the box over a face-up card.")
            glyph_patch = gray
            used_corner = False

        template_img = _normalize_glyph(glyph_patch)  # type: ignore[arg-type]
        target_dir = self.templates_root / studio_clean
        target_dir.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(target_dir / f"{norm_rank}.png"), template_img)
        n_cards = len(candidates)
        # Drop raw frame references immediately
        del frame, crop, arr
        self.reload_templates()
        return {
            "studio": studio_clean,
            "rank": norm_rank,
            "template_size": [TEMPLATE_W, TEMPLATE_H],
            "saved": True,
            "cards_found": n_cards,
            "used_rank_corner": used_corner,
        }
