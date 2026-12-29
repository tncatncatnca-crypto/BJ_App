"""Lightweight local nickname OCR using RapidOCR (ONNX) + rapidfuzz matching.

Runs ONLY on the 7 tiny seat-label ROIs at startup or periodic seat checks so frame-by-frame card
detection stays fast. Thin coloured fonts (e.g. yellow ``RosieMaeYTB`` on a dark plate) are made legible
with 2x bicubic upscaling plus luminance / yellow-channel / max-channel contrast enhancement before OCR.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from app.vision.ocr_engine import run_ocr

try:
    import cv2
    HAS_CV2 = True
except ImportError:  # pragma: no cover
    cv2 = None  # type: ignore
    HAS_CV2 = False

try:
    from rapidfuzz import fuzz
    HAS_RAPIDFUZZ = True
except ImportError:  # pragma: no cover
    fuzz = None  # type: ignore
    HAS_RAPIDFUZZ = False

OcrFn = Callable[[np.ndarray], Sequence[Tuple[str, float]]]


def _string_similarity(a: str, b: str) -> float:
    a_clean = "".join(a.split()).lower()
    b_clean = "".join(b.split()).lower()
    if not a_clean or not b_clean:
        return 0.0
    if a_clean == b_clean:
        return 100.0
    if a_clean in b_clean or b_clean in a_clean:
        return 92.0
    if HAS_RAPIDFUZZ:
        return float(fuzz.ratio(a_clean, b_clean))
    # Pure-Python fallback similarity
    matches = sum(1 for ch in a_clean if ch in b_clean)
    return 100.0 * (2.0 * matches / max(1, len(a_clean) + len(b_clean)))


def _dark_text_on_light(channel: np.ndarray) -> np.ndarray:
    """Contrast-stretch a single channel and orient it as dark text on a light background (OCR-friendly).

    The minority Otsu class is assumed to be the text; if that class is bright it is inverted.
    """
    stretched = cv2.normalize(channel, None, 0, 255, cv2.NORM_MINMAX)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(4, 4))
    stretched = clahe.apply(stretched)
    _, otsu = cv2.threshold(stretched, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    bright_fraction = float((otsu > 0).mean())
    if bright_fraction < 0.5:
        stretched = 255 - stretched  # bright text on dark plate -> dark text on light
    return stretched


def enhance_nickname_variants(roi_bgr: np.ndarray) -> List[np.ndarray]:
    """Return OCR-ready BGR variants of a nickname plate crop (first = plain 2x upscale).

    Variants: plain 2x bicubic; luminance contrast; yellow-channel ((R+G)/2 - B) contrast, which isolates
    thin yellow/orange fonts; and max-channel contrast. All are padded with a light margin.
    """
    if not HAS_CV2 or roi_bgr is None or roi_bgr.size == 0:
        return []
    # Fast skip for blank/uniform felt plates (no visible ink strokes across any BGR channel)
    if max(int(roi_bgr[..., c].max()) - int(roi_bgr[..., c].min()) for c in range(roi_bgr.shape[2])) < 18:
        return []
    up = cv2.resize(roi_bgr, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    b, g, r = cv2.split(up)
    lum = cv2.cvtColor(up, cv2.COLOR_BGR2GRAY)
    yellow = np.clip((r.astype(np.int16) + g.astype(np.int16)) // 2 - b.astype(np.int16), 0, 255).astype(np.uint8)
    vmax = np.maximum(np.maximum(b, g), r)

    def finish(gray: np.ndarray) -> np.ndarray:
        padded = cv2.copyMakeBorder(gray, 10, 10, 14, 14, cv2.BORDER_CONSTANT, value=255)
        return cv2.cvtColor(padded, cv2.COLOR_GRAY2BGR)

    variants = [up]
    for chan in (lum, yellow, vmax):
        if float(chan.std()) < 2.0:  # flat channel carries no text
            continue
        variants.append(finish(_dark_text_on_light(chan)))
    return variants


class NicknameDetector:
    """RapidOCR seat nickname detector with high-contrast preprocessing."""

    def __init__(self, ocr_fn: Optional[OcrFn] = None) -> None:
        self._ocr_fn: OcrFn = ocr_fn or run_ocr
        self._custom_fn: bool = ocr_fn is not None

    def _read_variant(self, img: np.ndarray, use_det: bool = False) -> Tuple[str, float]:
        if self._custom_fn:
            results = self._ocr_fn(img)
        elif use_det:
            results = run_ocr(img, use_det=True, use_cls=False, use_rec=True)
        else:
            results = run_ocr(img, use_det=False, use_cls=False, use_rec=True)
        if not results:
            return "", 0.0
        text = " ".join(t for t, _ in results).strip()
        score = float(sum(s * len(t) for t, s in results) / max(1, sum(len(t) for t, _ in results)))
        return text, score

    def read_text_in_roi(self, roi_bgr: np.ndarray, target: str = "") -> str:
        """Read text from a single small seat-label ROI strictly in RAM.

        Uses fast single-line recognition (~15 ms) first across high-contrast variants, falling back
        to detector+recognizer (~28 ms) on the primary upscaled crop only when needed.
        """
        if roi_bgr is None or roi_bgr.size == 0:
            return ""
        variants = enhance_nickname_variants(roi_bgr)
        if not variants:
            return ""

        best_text = ""
        best_key = -1.0
        best_score = 0.0
        # Evaluate at most 3 variants with fast rec-only (~15 ms each, early-exiting on confident read)
        for variant in variants[:3]:
            try:
                text, score = self._read_variant(variant, use_det=False)
            except Exception:
                continue
            if not text:
                continue
            best_score = max(best_score, score)
            if target:
                sim = _string_similarity(target, text)
                key = sim + score
                if sim >= 88.0:
                    return text
            else:
                key = score * min(len(text), 24)
                if score >= 0.82 and len(text) >= 3:
                    return text
            if key > best_key:
                best_key, best_text = key, text

        # Fallback to bounded det+rec on the primary upscaled plate only if rec-only was inconclusive
        if best_score < 0.65:
            try:
                text, score = self._read_variant(variants[0], use_det=True)
                if text:
                    if target:
                        key = _string_similarity(target, text) + score
                    else:
                        key = score * min(len(text), 24)
                    if key > best_key:
                        best_text = text
            except Exception:
                pass
        return best_text

    def read_seat_texts(self, seat_label_rois: Dict[str, np.ndarray]) -> Dict[str, str]:
        """Read every seat nickname plate -> {seat_id: text} (empty plates are omitted)."""
        out: Dict[str, str] = {}
        for seat_id, roi_bgr in seat_label_rois.items():
            text = self.read_text_in_roi(roi_bgr)
            if text:
                out[seat_id] = text
        return out

    def match_player_seats(
        self,
        seat_label_rois: Dict[str, np.ndarray],
        target_nickname: str,
        min_score: float = 75.0,
    ) -> Tuple[Dict[str, str], List[str]]:
        """
        Scan all 7 seat nickname ROIs and return:
          - seat_text_map: {seat_id: detected_text}
          - matched_my_seats: list of seat_ids matching target_nickname (>= min_score)
        """
        seat_text_map: Dict[str, str] = {}
        matched_seats: List[str] = []
        target = target_nickname.strip()

        for seat_id, roi_bgr in seat_label_rois.items():
            text = self.read_text_in_roi(roi_bgr, target=target)
            if text:
                seat_text_map[seat_id] = text
                if target and _string_similarity(target, text) >= min_score:
                    matched_seats.append(seat_id)
        return seat_text_map, matched_seats
