"""RAM-only vision processing pipeline with per-seat consensus, adaptive ROIs & non-blocking glare handling.

SECURITY INVARIANT: Raw video frames are decoded via np.frombuffer + cv2.imdecode
strictly in memory and dereferenced immediately. Never writes video frames to disk.
"""
from __future__ import annotations

import time
from collections import Counter, deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional, Tuple

import numpy as np

from app.vision.card_recognizer import CardRead, DetectedCard, TemplateCardRecognizer
from app.vision.layouts import Box, clamp_viewport, get_layout, map_box_to_frame, map_layout_to_frame
from app.vision.nickname_ocr import NicknameDetector
from app.vision.table_detector import (
    EVO_DIGITAL_DEALER_VP,
    EVO_DIGITAL_PLAYER_VP,
    _detect_felt_bounds,
    detect_game_viewport,
)

try:
    import cv2
    HAS_CV2 = True
except ImportError:  # pragma: no cover
    cv2 = None  # type: ignore
    HAS_CV2 = False


@dataclass
class VisionFrameResult:
    seq: int
    process_ms: float
    confirmed_cards: List[Dict[str, object]]
    nickname_seat_map: Dict[str, str]
    matched_my_seats: List[str]
    nickname_checked: bool
    low_confidence_alert: Optional[Dict[str, object]]
    round_cleared: bool
    avg_confidence: float
    visible_counts: Dict[str, int] = field(default_factory=dict)
    uncertain_seats: List[str] = field(default_factory=list)
    updated_calibration: Optional[Dict[str, object]] = None
    debug_overlay: Optional[Dict[str, object]] = None


CardKey = Tuple[str, str]  # (rank, colour or '')


@dataclass
class _HandTracker:
    """Per-seat/dealer card multiset tracker with 5-frame consensus voting and non-blocking glare wait.

    ``committed`` is the ordered list of cards already counted for this hand. Medium-confidence reads
    vote inside a 5-frame rolling window and commit once a hand signature reaches the required vote
    count (ignoring momentary glare/occlusion without pausing the rest of the table).
    """

    committed: List[CardKey] = field(default_factory=list)
    votes: Deque[Tuple[CardKey, ...]] = field(default_factory=lambda: deque(maxlen=5))
    pending_sig: Optional[Tuple[CardKey, ...]] = None
    pending_streak: int = 0
    empty_streak: int = 0
    uncertain: bool = False
    uncertain_streak: int = 0
    uncertain_since: float = 0.0
    uncertain_alert_sent: bool = False
    last_low_conf: float = 0.0


def _pad_roi(roi: Dict[str, float], pad_frac: float = 0.25) -> Dict[str, float]:
    """Expand a normalized ROI by `pad_frac` on each side (clamped to [0, 1]) for tolerant card catchment."""
    x = float(roi["x"])
    y = float(roi["y"])
    w = float(roi["w"])
    h = float(roi["h"])
    dx = w * pad_frac
    dy = h * pad_frac
    nx0 = max(0.0, x - dx)
    ny0 = max(0.0, y - dy)
    nx1 = min(1.0, x + w + dx)
    ny1 = min(1.0, y + h + dy)
    return {"x": nx0, "y": ny0, "w": max(0.005, nx1 - nx0), "h": max(0.005, ny1 - ny0)}


def _ema_box(prev: Dict[str, float], target: Dict[str, float], alpha: float = 0.25) -> Dict[str, float]:
    """Smoothly pull a zone box toward a newly observed card cluster."""
    return {
        "x": round(prev["x"] + alpha * (target["x"] - prev["x"]), 5),
        "y": round(prev["y"] + alpha * (target["y"] - prev["y"]), 5),
        "w": round(prev["w"] + alpha * (target["w"] - prev["w"]), 5),
        "h": round(prev["h"] + alpha * (target["h"] - prev["h"]), 5),
    }


class RamOnlyVisionPipeline:
    """
    Processes binary JPEG/WebP frames strictly in RAM:
      - Adapts to browser window resizes/moves via periodic lightweight felt-drift probing
      - Crops padded dealer + 7 seat ROIs (with EMA zone snapping) so slightly shifted layouts still read
      - Runs two-pass template + CLAHE glare recovery + RapidOCR + suit classification
      - Tracks per-seat 5-frame consensus (never counts a low-confidence card silently, never pauses the table)
      - Emits per-seat SEAT_UNCERTAIN alerts only after sustained glare/occlusion (~2 s / 8 frames)
      - Optionally builds a metadata-only debug overlay for the browser PiP preview (zero pixels returned)
    """

    def __init__(
        self,
        recognizer: Optional[TemplateCardRecognizer] = None,
        nickname_detector: Optional[NicknameDetector] = None,
        confidence_threshold: float = 0.60,
        stability_frames: Optional[int] = None,
        nickname_interval_sec: float = 4.0,
        nickname_interval_frames: int = 30,
        clear_frames: int = 4,
        uncertain_timeout_sec: float = 2.0,
        uncertain_alert_frames: int = 8,
        viewport_probe_sec: float = 4.0,
    ) -> None:
        self.recognizer = recognizer or TemplateCardRecognizer()
        self.nickname_detector = nickname_detector or NicknameDetector()
        self.confidence_threshold = confidence_threshold
        self._explicit_stability_frames = stability_frames
        self.stability_frames = max(1, stability_frames) if stability_frames is not None else 1
        self.nickname_interval_sec = nickname_interval_sec
        self.nickname_interval_frames = max(1, nickname_interval_frames)
        self.clear_frames = max(1, clear_frames)
        self.uncertain_timeout_sec = max(0.1, uncertain_timeout_sec)
        self.uncertain_alert_frames = max(2, uncertain_alert_frames)
        self.viewport_probe_sec = max(0.25, viewport_probe_sec)

        self.paused: bool = False  # Only set by explicit manual Pause OCR control
        self.pause_reason: Optional[str] = None
        self._seq: int = 0
        self._last_frame_ts: float = 0.0
        self._last_nickname_scan_ts: float = 0.0
        self._frames_since_nickname_scan: int = self.nickname_interval_frames
        self._nickname_matched: bool = False
        self._last_target_nickname: str = ""
        # Per-seat/dealer hand trackers: seat_id -> _HandTracker
        self._trackers: Dict[str, _HandTracker] = {}
        self._empty_frame_streak: int = 0
        # Adaptive ROI / viewport tracking & per-seat ROI diff cache (Task 8.2)
        self._adapted_zones: Dict[str, Dict[str, float]] = {}
        self._seat_crop_cache: Dict[str, Tuple[np.ndarray, List[CardRead], Optional[float], Tuple[int, int]]] = {}
        self._last_frame_shape: Optional[Tuple[int, int]] = None
        self._last_vp_probe_ts: float = 0.0
        self._last_felt_norm: Optional[Tuple[float, float, float, float]] = None

    def reset_round_tracking(self) -> None:
        """Clear committed slot trackers when a new round starts."""
        self._trackers.clear()
        self._seat_crop_cache.clear()
        self._empty_frame_streak = 0

    def reset_all(self) -> None:
        self.reset_round_tracking()
        self.paused = False
        self.pause_reason = None
        self._last_frame_ts = 0.0
        self._last_nickname_scan_ts = 0.0
        self._frames_since_nickname_scan = self.nickname_interval_frames
        self._nickname_matched = False
        self._adapted_zones.clear()
        self._seat_crop_cache.clear()
        self._last_frame_shape = None
        self._last_vp_probe_ts = 0.0
        self._last_felt_norm = None

    def mark_nickname_scan_result(self, matched_seats: List[str]) -> None:
        """Record an external/pre-scan nickname check so the next frame does not re-scan 7 seat plates."""
        self._frames_since_nickname_scan = 0
        self._last_nickname_scan_ts = time.time()
        if matched_seats:
            self._nickname_matched = True

    def resume(self) -> None:
        self.paused = False
        self.pause_reason = None
        for tracker in self._trackers.values():
            tracker.uncertain = False
            tracker.uncertain_streak = 0
            tracker.uncertain_since = 0.0
            tracker.uncertain_alert_sent = False

    def clear_seat_uncertain(self, seat_id: str) -> None:
        """Clear uncertain hold on a seat after manual entry."""
        t = self._trackers.get(seat_id)
        if t:
            t.uncertain = False
            t.uncertain_streak = 0
            t.uncertain_since = 0.0
            t.uncertain_alert_sent = False

    def _crop_norm_with_px(
        self, frame: np.ndarray, roi: Dict[str, float]
    ) -> Tuple[np.ndarray, int, int, int, int]:
        fh, fw = frame.shape[:2]
        x0 = max(0, min(fw - 1, int(round(float(roi["x"]) * fw))))
        y0 = max(0, min(fh - 1, int(round(float(roi["y"]) * fh))))
        x1 = max(x0 + 1, min(fw, int(round((float(roi["x"]) + float(roi["w"])) * fw))))
        y1 = max(y0 + 1, min(fh, int(round((float(roi["y"]) + float(roi["h"])) * fh))))
        return frame[y0:y1, x0:x1], x0, y0, x1, y1

    def _crop_norm(self, frame: np.ndarray, roi: Dict[str, float]) -> np.ndarray:
        crop, _, _, _, _ = self._crop_norm_with_px(frame, roi)
        return crop

    def _required_votes(self, detected: List[DetectedCard], frame_dt: float) -> int:
        """
        Adaptive temporal consensus:
          - If caller explicitly requested `stability_frames` (e.g. unit tests), honor it.
          - Default live mode: confirm immediately (1 frame) when every card is >= 0.85 confidence,
            otherwise require 3 agreeing votes inside the 5-frame rolling window (never bypassed by slow frames).
        """
        if self._explicit_stability_frames is not None:
            return max(1, self._explicit_stability_frames)
        min_conf = min((c.confidence for c in detected), default=1.0)
        return 1 if min_conf >= 0.85 else 3

    def _update_tracker(
        self, seat_id: str, detected: List[DetectedCard], frame_dt: float = 0.0
    ) -> List[Dict[str, object]]:
        """Advance one hand's multiset consensus tracker; return cards newly confirmed this frame."""
        tracker = self._trackers.setdefault(seat_id, _HandTracker())
        # A clean read clears any transient glare/occlusion hold on this seat
        tracker.uncertain = False
        tracker.uncertain_streak = 0
        tracker.uncertain_since = 0.0
        tracker.uncertain_alert_sent = False

        if not detected:
            tracker.pending_sig = None
            tracker.pending_streak = 0
            tracker.votes.clear()
            tracker.empty_streak += 1
            if tracker.empty_streak >= self.clear_frames:
                tracker.committed = []  # cards cleared at round end: clean per-seat reset
            return []

        tracker.empty_streak = 0
        keys: List[CardKey] = [(c.rank, c.color or "") for c in detected]
        sig = tuple(sorted(keys))
        tracker.votes.append(sig)

        if sig == tracker.pending_sig:
            tracker.pending_streak += 1
        else:
            tracker.pending_sig = sig
            tracker.pending_streak = 1

        req = self._required_votes(detected, frame_dt)
        if self._explicit_stability_frames is not None:
            if tracker.pending_streak < req:
                return []
        else:
            vote_count = sum(1 for v in tracker.votes if v == sig)
            if vote_count < req:
                return []

        increase = len(keys) - len(tracker.committed)
        if increase <= 0:
            if increase == 0:
                tracker.committed = list(keys)
            return []

        remaining = Counter(keys)
        remaining.subtract(Counter(tracker.committed))
        added: List[Tuple[CardKey, DetectedCard]] = []
        for key, card in zip(keys, detected):
            if remaining.get(key, 0) > 0:
                remaining[key] -= 1
                added.append((key, card))
        added = added[-increase:]
        tracker.committed = list(keys)
        return [
            {
                "seat_id": seat_id,
                "rank": card.rank,
                "color": card.color,
                "suit": card.suit,
                "suit_confidence": card.suit_confidence,
                "confidence": card.confidence,
            }
            for _, card in added
        ]

    def _record_uncertain_seat(
        self, seat_id: str, lowest_conf: float, now: float
    ) -> Optional[Dict[str, object]]:
        """Hold only `seat_id` without pausing other seats; alert after sustained glare/occlusion (~2 s)."""
        tracker = self._trackers.setdefault(seat_id, _HandTracker())
        tracker.empty_streak = 0
        tracker.last_low_conf = lowest_conf
        if not tracker.uncertain:
            tracker.uncertain = True
            tracker.uncertain_since = now
            tracker.uncertain_streak = 1
            tracker.uncertain_alert_sent = False
        else:
            tracker.uncertain_streak += 1

        elapsed = now - tracker.uncertain_since
        sustained = (
            elapsed >= self.uncertain_timeout_sec
            or tracker.uncertain_streak >= self.uncertain_alert_frames
        )
        if sustained and not tracker.uncertain_alert_sent:
            tracker.uncertain_alert_sent = True
            return {
                "code": "SEAT_UNCERTAIN",
                "seat_id": seat_id,
                "confidence": round(lowest_conf, 3),
                "message": (
                    f"Glare or occlusion on {seat_id.replace('_', ' ').title()} "
                    f"(confidence {lowest_conf:.0%}). Other seats keep counting — tap rank to enter manually."
                ),
            }
        return None

    def _maybe_redetect_viewport(
        self, frame: np.ndarray, calibration: Dict[str, object], now: float
    ) -> Optional[Dict[str, object]]:
        """Re-detect game viewport on window resize or >2% felt drift (skipped when calibration is locked)."""
        if bool(calibration.get("locked", False)):
            return None
        fh, fw = frame.shape[:2]
        size_changed = self._last_frame_shape is not None and self._last_frame_shape != (fh, fw)
        self._last_frame_shape = (fh, fw)

        due = (now - self._last_vp_probe_ts) >= self.viewport_probe_sec
        if not size_changed and not due:
            return None
        self._last_vp_probe_ts = now

        # Cheap 160x90 felt-bounds drift probe (~0.3 ms)
        small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
        hsv_s = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        felt_s = _detect_felt_bounds(hsv_s, 0, 0, 160, 90)
        felt_norm: Optional[Tuple[float, float, float, float]] = (
            (felt_s[0] / 160.0, felt_s[1] / 90.0, (felt_s[2] - felt_s[0]) / 160.0, (felt_s[3] - felt_s[1]) / 90.0)
            if felt_s is not None
            else None
        )

        drifted = False
        if size_changed:
            drifted = True
        elif felt_norm is not None and self._last_felt_norm is not None:
            drifted = any(abs(a - b) > 0.03 for a, b in zip(felt_norm, self._last_felt_norm))
        self._last_felt_norm = felt_norm

        if not drifted:
            return None

        studio = str(calibration.get("studio", "evolution"))
        vp, conf, anchors = detect_game_viewport(frame, use_ocr=False)
        mapped = map_layout_to_frame(get_layout(studio), vp)
        digital_roi = map_box_to_frame(EVO_DIGITAL_DEALER_VP, vp) if studio != "pragmatic" else None
        player_digital_roi = map_box_to_frame(EVO_DIGITAL_PLAYER_VP, vp) if studio != "pragmatic" else None
        self._adapted_zones.clear()
        self._seat_crop_cache.clear()
        return {
            **calibration,
            "ref_width": fw,
            "ref_height": fh,
            "viewport": vp,
            "dealer_roi": mapped["dealer_roi"],
            "dealer_digital_roi": digital_roi,
            "player_digital_roi": player_digital_roi,
            "seats_roi": mapped["seats_roi"],
            "auto_detected": True,
            "detection_confidence": conf,
            "anchors": anchors,
        }

    def _recognize_cached_roi(
        self,
        cache_key: str,
        crop: np.ndarray,
        origin: Tuple[int, int],
        studio: str,
    ) -> Tuple[List[CardRead], Optional[float], Tuple[int, int]]:
        """Per-seat 32x32 grayscale diff cache: skips segmentation & OCR on static seats (~0.1 ms)."""
        small = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (32, 32), interpolation=cv2.INTER_AREA)
        cached = self._seat_crop_cache.get(cache_key)
        if cached is not None and cached[3] == origin:
            prev_small, prev_reads, prev_lowest, prev_origin = cached
            diff = np.abs(small.astype(np.int16) - prev_small.astype(np.int16))
            if float(diff.mean()) < 1.8 and float(np.percentile(diff, 98)) < 12.0:
                return prev_reads, prev_lowest, prev_origin
        reads, lowest_c = self.recognizer.recognize_reads_in_roi(crop, studio=studio)
        self._seat_crop_cache[cache_key] = (small, reads, lowest_c, origin)
        return reads, lowest_c, origin

    def _cross_validate_with_hud(
        self,
        physical_reads: List[CardRead],
        physical_lowest: Optional[float],
        hud_reads: List[CardRead],
        hud_lowest: Optional[float],
    ) -> Tuple[List[CardRead], Optional[float], bool]:
        """Secondary top-right HUD cross-validator for Dealer's Hand & Your Hand.

        Returns ``(merged_reads, merged_lowest, used_hud_boxes)``. Physical felt reads stay primary;
        HUD only fills/corrects glare, occlusion, missing suits, or missed physical cards.
        """
        valid_hud = [r for r in hud_reads if r.rank is not None and r.confidence >= self.confidence_threshold]
        if not valid_hud:
            return physical_reads, physical_lowest, False
        if not physical_reads:
            return valid_hud, hud_lowest, True
        phys_ok = physical_lowest is not None and physical_lowest >= self.confidence_threshold
        if not phys_ok and len(valid_hud) >= len(physical_reads):
            return valid_hud, hud_lowest, True
        if len(valid_hud) > len(physical_reads):
            return valid_hud, hud_lowest, True
        # Both present and physical is readable: enrich missing suit/confidence from matching HUD card
        enriched: List[CardRead] = []
        for idx, pr in enumerate(physical_reads):
            hr = valid_hud[idx] if idx < len(valid_hud) else None
            if hr is not None and (pr.rank == hr.rank or pr.confidence < 0.72):
                enriched.append(
                    CardRead(
                        bbox=pr.bbox,
                        rank=hr.rank if pr.confidence < 0.72 else pr.rank,
                        color=hr.color or pr.color,
                        suit=pr.suit or hr.suit,
                        suit_confidence=max(pr.suit_confidence, hr.suit_confidence),
                        confidence=max(pr.confidence, hr.confidence),
                        source=pr.source,
                        glare=pr.glare,
                        occluded=False,
                    )
                )
            else:
                enriched.append(pr)
        lowest = min((r.confidence for r in enriched), default=None)
        return enriched, lowest, False

    def process_frame_bytes(
        self,
        frame_bytes: bytes,
        calibration: Dict[str, object],
        target_nickname: str = "",
        force_nickname_scan: bool = False,
        include_debug: bool = False,
        active_my_seat: str = "",
    ) -> VisionFrameResult:
        """Decode JPEG/WebP bytes strictly in RAM, analyze ROIs, and drop buffer immediately."""
        t0 = time.perf_counter()
        frame_dt = (t0 - self._last_frame_ts) if self._last_frame_ts > 0.0 else 0.0
        self._last_frame_ts = t0
        self._seq += 1

        if not HAS_CV2:
            return VisionFrameResult(
                seq=self._seq,
                process_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                confirmed_cards=[],
                nickname_seat_map={},
                matched_my_seats=[],
                nickname_checked=False,
                low_confidence_alert={
                    "code": "VISION_UNAVAILABLE",
                    "seat_id": None,
                    "confidence": 0.0,
                    "message": "OpenCV is not installed; continuing in Manual Mode.",
                },
                round_cleared=False,
                avg_confidence=0.0,
            )

        # Decode raw bytes directly from RAM without touching the filesystem
        buf = np.frombuffer(frame_bytes, dtype=np.uint8)
        frame = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if frame is None:
            del buf
            return VisionFrameResult(
                seq=self._seq,
                process_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                confirmed_cards=[],
                nickname_seat_map={},
                matched_my_seats=[],
                nickname_checked=False,
                low_confidence_alert={
                    "code": "FRAME_DECODE_ERROR",
                    "seat_id": None,
                    "confidence": 0.0,
                    "message": "Could not decode captured frame; check stream quality.",
                },
                round_cleared=False,
                avg_confidence=0.0,
            )

        try:
            fh, fw = frame.shape[:2]
            if self.paused:
                return VisionFrameResult(
                    seq=self._seq,
                    process_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    confirmed_cards=[],
                    nickname_seat_map={},
                    matched_my_seats=[],
                    nickname_checked=False,
                    low_confidence_alert=None,
                    round_cleared=False,
                    avg_confidence=0.0,
                )

            # Adaptive viewport tracking on window resize or >2% felt drift
            updated_cal = self._maybe_redetect_viewport(frame, calibration, t0)
            active_cal = updated_cal if updated_cal is not None else calibration

            studio = str(active_cal.get("studio", "evolution"))
            dealer_roi = active_cal.get("dealer_roi")
            seats_roi = active_cal.get("seats_roi", [])
            locked = bool(active_cal.get("locked", False))

            confirmed_cards: List[Dict[str, object]] = []
            confidences: List[float] = []
            low_conf_alert: Optional[Dict[str, object]] = None
            total_cards_visible = 0
            uncertain_seats: List[str] = []
            debug_zones: List[Dict[str, object]] = []
            debug_cards: List[Dict[str, object]] = []

            # Build list of (seat_id, primary_physical_roi, optional_secondary_hud_roi)
            card_targets: List[Tuple[str, Dict[str, float], Optional[Dict[str, float]]]] = []
            digital_dealer = active_cal.get("dealer_digital_roi")
            digital_player = active_cal.get("player_digital_roi")
            if isinstance(dealer_roi, dict) and dealer_roi:
                card_targets.append(
                    ("dealer", dealer_roi, digital_dealer if isinstance(digital_dealer, dict) and digital_dealer else None)
                )
            for seat_cfg in seats_roi:
                if isinstance(seat_cfg, dict) and "cards_roi" in seat_cfg:
                    sid = str(seat_cfg["seat_id"])
                    sec_hud = (
                        digital_player
                        if sid == active_my_seat and isinstance(digital_player, dict) and digital_player
                        else None
                    )
                    card_targets.append((sid, seat_cfg["cards_roi"], sec_hud))

            # Compute zone centers for disambiguating padded catchment windows
            zone_centers: Dict[str, Tuple[float, float]] = {}
            for sid, phys_roi, _ in card_targets:
                base = self._adapted_zones.get(sid, phys_roi)
                zone_centers[sid] = (float(base["x"]) + float(base["w"]) * 0.5, float(base["y"]) + float(base["h"]) * 0.5)

            had_committed = any(t.committed for t in self._trackers.values())
            visible_counts: Dict[str, int] = {}

            for seat_id, phys_roi, hud_roi in card_targets:
                base_roi = self._adapted_zones.get(seat_id, phys_roi)
                # Tighter 10% padding when unlocked so adjacent seats (e.g. S3/S4) never overlap or steal cards
                scan_roi = base_roi if locked else _pad_roi(base_roi, pad_frac=0.10)
                crop, ox, oy, _, _ = self._crop_norm_with_px(frame, scan_roi)
                best_reads, best_lowest, (ox, oy) = self._recognize_cached_roi(seat_id, crop, (ox, oy), studio)

                # Drop blobs whose center belongs closer to a neighbouring seat
                if not locked and best_reads and len(zone_centers) > 1:
                    kept: List[CardRead] = []
                    sx, sy = zone_centers[seat_id]
                    for rd in best_reads:
                        bx, by, bw, bh = rd.bbox
                        cx_n = (ox + bx + bw * 0.5) / float(fw)
                        cy_n = (oy + by + bh * 0.5) / float(fh)
                        d_self = (cx_n - sx) ** 2 + (cy_n - sy) ** 2
                        nearest = min(
                            zone_centers.keys(),
                            key=lambda k: (cx_n - zone_centers[k][0]) ** 2 + (cy_n - zone_centers[k][1]) ** 2,
                        )
                        if nearest == seat_id or d_self <= 0.0018:
                            kept.append(rd)
                    best_reads = kept
                    best_lowest = min((r.confidence for r in best_reads), default=None)

                # Secondary top-right digital HUD cross-validation (Dealer's Hand & Your Hand only)
                if hud_roi is not None:
                    h_crop, hox, hoy, _, _ = self._crop_norm_with_px(frame, hud_roi)
                    # Fast guard: only run HUD recognizer if bright card badge pixels exist in the HUD crop
                    if h_crop.size > 0 and float((h_crop.max(axis=2) >= 175).mean()) >= 0.02:
                        h_reads, h_lowest, (hox, hoy) = self._recognize_cached_roi(
                            f"{seat_id}:hud", h_crop, (hox, hoy), studio
                        )
                        best_reads, best_lowest, used_hud = self._cross_validate_with_hud(
                            best_reads, best_lowest, h_reads, h_lowest
                        )
                        if used_hud:
                            ox, oy = hox, hoy

                detected = [d for d in (r.to_detected() for r in best_reads) if d is not None]
                total_cards_visible += len(best_reads)
                visible_counts[seat_id] = len(detected)

                # Bounded EMA zone snapping (only when unlocked & cards present; capped to prevent seat overlap)
                if not locked and best_reads:
                    ux0 = min(ox + r.bbox[0] for r in best_reads) / float(fw)
                    uy0 = min(oy + r.bbox[1] for r in best_reads) / float(fh)
                    ux1 = max(ox + r.bbox[0] + r.bbox[2] for r in best_reads) / float(fw)
                    uy1 = max(oy + r.bbox[1] + r.bbox[3] for r in best_reads) / float(fh)
                    pw, ph = float(phys_roi["w"]), float(phys_roi["h"])
                    pcx = float(phys_roi["x"]) + pw * 0.5
                    pcy = float(phys_roi["y"]) + ph * 0.5
                    nw = min(pw * 1.15, max(pw, ux1 - ux0 + 0.01))
                    nh = min(ph * 1.15, max(ph, uy1 - uy0 + 0.01))
                    ncx = max(pcx - 0.035, min(pcx + 0.035, (ux0 + ux1) * 0.5))
                    ncy = max(pcy - 0.035, min(pcy + 0.035, (uy0 + uy1) * 0.5))
                    snapped = {
                        "x": max(0.0, min(1.0 - nw, ncx - nw * 0.5)),
                        "y": max(0.0, min(1.0 - nh, ncy - nh * 0.5)),
                        "w": min(1.0, nw),
                        "h": min(1.0, nh),
                    }
                    self._adapted_zones[seat_id] = _ema_box(base_roi, snapped, alpha=0.20)

                # Record active detection confidences (including uncertain reads so status bar never misreports 0%)
                confidences.extend(r.confidence for r in best_reads)

                # Non-blocking per-seat glare/occlusion handling (other seats keep counting!)
                is_low = best_lowest is not None and best_lowest < self.confidence_threshold
                if is_low:
                    uncertain_seats.append(seat_id)
                    alert = self._record_uncertain_seat(seat_id, best_lowest, t0)  # type: ignore[arg-type]
                    if alert is not None and low_conf_alert is None:
                        low_conf_alert = alert
                else:
                    confirmed_cards.extend(self._update_tracker(seat_id, detected, frame_dt))

                if include_debug:
                    z_box = self._adapted_zones.get(seat_id, phys_roi)
                    tr = self._trackers.get(seat_id)
                    z_state = "uncertain" if is_low else ("committed" if (tr and tr.committed) else "idle")
                    debug_zones.append({"id": seat_id, "box": z_box, "state": z_state})
                    for rd in best_reads:
                        bx, by, bw, bh = rd.bbox
                        debug_cards.append({
                            "seat_id": seat_id,
                            "box": {
                                "x": round((ox + bx) / float(fw), 5),
                                "y": round((oy + by) / float(fh), 5),
                                "w": round(bw / float(fw), 5),
                                "h": round(bh / float(fh), 5),
                            },
                            "rank": rd.rank,
                            "suit": rd.suit,
                            "color": rd.color,
                            "confidence": round(rd.confidence, 3),
                            "glare": rd.glare,
                            "occluded": rd.occluded,
                        })

            # Detect empty table between rounds (consecutive frames with 0 visible cards after counted cards)
            round_cleared = False
            if total_cards_visible == 0 and had_committed and not uncertain_seats:
                self._empty_frame_streak += 1
                if self._empty_frame_streak >= self.clear_frames:
                    self.reset_round_tracking()
                    round_cleared = True
            elif total_cards_visible > 0:
                self._empty_frame_streak = 0

            # Throttled nickname OCR scan: at most once every 30 frames, skipped once matched or locked
            target_clean = target_nickname.strip()
            if target_clean != self._last_target_nickname:
                self._last_target_nickname = target_clean
                self._nickname_matched = False
                self._frames_since_nickname_scan = self.nickname_interval_frames

            self._frames_since_nickname_scan += 1
            should_scan_nicknames = bool(target_clean) and (
                force_nickname_scan
                or (
                    not self._nickname_matched
                    and not locked
                    and self._frames_since_nickname_scan >= self.nickname_interval_frames
                )
            )
            nickname_seat_map: Dict[str, str] = {}
            matched_my_seats: List[str] = []
            nickname_checked = False
            if should_scan_nicknames:
                self._frames_since_nickname_scan = 0
                self._last_nickname_scan_ts = time.time()
                nickname_checked = True
                label_crops: Dict[str, np.ndarray] = {}
                for seat_cfg in seats_roi:
                    if isinstance(seat_cfg, dict) and "nickname_roi" in seat_cfg:
                        label_crops[str(seat_cfg["seat_id"])] = self._crop_norm(frame, seat_cfg["nickname_roi"])
                nickname_seat_map, matched_my_seats = self.nickname_detector.match_player_seats(
                    label_crops, target_clean
                )
                if matched_my_seats:
                    self._nickname_matched = True

            debug_overlay: Optional[Dict[str, object]] = None
            if include_debug:
                vp_box = clamp_viewport(active_cal.get("viewport") if isinstance(active_cal.get("viewport"), dict) else None)  # type: ignore[arg-type]
                debug_overlay = {
                    "frame_w": fw,
                    "frame_h": fh,
                    "viewport": vp_box,
                    "zones": debug_zones,
                    "cards": debug_cards,
                }

            avg_conf = round(sum(confidences) / len(confidences), 3) if confidences else 0.0
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return VisionFrameResult(
                seq=self._seq,
                process_ms=elapsed_ms,
                confirmed_cards=confirmed_cards,
                nickname_seat_map=nickname_seat_map,
                matched_my_seats=matched_my_seats,
                nickname_checked=nickname_checked,
                low_confidence_alert=low_conf_alert,
                round_cleared=round_cleared,
                avg_confidence=avg_conf,
                visible_counts=visible_counts,
                uncertain_seats=uncertain_seats,
                updated_calibration=updated_cal,
                debug_overlay=debug_overlay,
            )
        finally:
            # Explicit immediate dereference so raw video frames never linger in RAM
            del frame
            del buf
