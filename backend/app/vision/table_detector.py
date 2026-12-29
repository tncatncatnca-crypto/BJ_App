"""Zero-draw table viewport, UI anchor, active seat, and nickname auto-detection (RAM-only).

Detects the active 16:9 Evolution / Pragmatic game viewport inside a shared screen, window, or browser tab
(ignoring YouTube/lobby sidebars, top browser chrome, and letterbox bars), maps normalized studio ROIs into
frame coordinates, and discovers occupied seats + player nicknames.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy as np

from app.vision.card_recognizer import segment_cards
from app.vision.layouts import Box, clamp_viewport, get_layout, map_box_to_frame, map_layout_to_frame
from app.vision.nickname_ocr import NicknameDetector, _string_similarity
from app.vision.ocr_engine import run_ocr_boxes

try:
    import cv2
    HAS_CV2 = True
except ImportError:  # pragma: no cover
    cv2 = None  # type: ignore
    HAS_CV2 = False

# viewport-relative regions where Evolution renders its crisp top-right digital HUD badges
# (secondary cross-validation ONLY for Dealer's Hand & Your Hand; physical felt remains primary for all seats)
EVO_DIGITAL_DEALER_VP: Box = {"x": 0.64, "y": 0.04, "w": 0.24, "h": 0.15}
EVO_DIGITAL_PLAYER_VP: Box = {"x": 0.64, "y": 0.19, "w": 0.24, "h": 0.15}

_EMPTY_SEAT_PHRASES = {
    "sithere",
    "sit",
    "empty",
    "open",
    "join",
    "betbehind",
    "placeyourbets",
}

_HUD_ANCHOR_KEYWORDS = ("BALANCE", "TOTAL", "BET", "CASHIER", "LIMITS")


def _is_real_nickname(text: str) -> bool:
    cleaned = "".join(ch for ch in text.lower() if ch.isalnum())
    if len(cleaned) < 2:
        return False
    return cleaned not in _EMPTY_SEAT_PHRASES


def _crop_norm(frame: np.ndarray, roi: Box) -> np.ndarray:
    fh, fw = frame.shape[:2]
    x0 = max(0, min(fw - 1, int(round(roi["x"] * fw))))
    y0 = max(0, min(fh - 1, int(round(roi["y"] * fh))))
    x1 = max(x0 + 1, min(fw, int(round((roi["x"] + roi["w"]) * fw))))
    y1 = max(y0 + 1, min(fh, int(round((roi["y"] + roi["h"]) * fh))))
    return frame[y0:y1, x0:x1]


def _trim_letterbox(frame: np.ndarray) -> Tuple[int, int, int, int]:
    """Strip uniform outer pure-black/white letterbox or pillarbox bars -> (x0, y0, x1, y1) in pixels."""
    fh, fw = frame.shape[:2]
    scale = 1.0
    work = frame
    if fw > 480:
        scale = 480.0 / float(fw)
        work = cv2.resize(frame, (480, max(24, int(round(fh * scale)))), interpolation=cv2.INTER_AREA)
    wh, ww = work.shape[:2]

    gray = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY)
    sat = cv2.cvtColor(work, cv2.COLOR_BGR2HSV)[..., 1]
    row_std = gray.std(axis=1)
    row_mean = gray.mean(axis=1)
    row_sat = sat.mean(axis=1)
    col_std = gray.std(axis=0)
    col_mean = gray.mean(axis=0)
    col_sat = sat.mean(axis=0)

    def is_bar(std_v: float, mean_v: float, sat_v: float) -> bool:
        return std_v < 4.5 and sat_v < 18.0 and (mean_v < 14.0 or mean_v > 244.0)

    y0 = 0
    while y0 < wh // 3 and is_bar(float(row_std[y0]), float(row_mean[y0]), float(row_sat[y0])):
        y0 += 1
    y1 = wh
    while y1 > (2 * wh) // 3 and is_bar(float(row_std[y1 - 1]), float(row_mean[y1 - 1]), float(row_sat[y1 - 1])):
        y1 -= 1

    x0 = 0
    while x0 < ww // 3 and is_bar(float(col_std[x0]), float(col_mean[x0]), float(col_sat[x0])):
        x0 += 1
    x1 = ww
    while x1 > (2 * ww) // 3 and is_bar(float(col_std[x1 - 1]), float(col_mean[x1 - 1]), float(col_sat[x1 - 1])):
        x1 -= 1

    if x1 - x0 < ww * 0.25:
        x0, x1 = 0, ww
    if y1 - y0 < wh * 0.25:
        y0, y1 = 0, wh
    if scale < 1.0:
        inv = 1.0 / scale
        return (
            0 if x0 == 0 else int(round(x0 * inv)),
            0 if y0 == 0 else int(round(y0 * inv)),
            fw if x1 == ww else min(fw, int(round(x1 * inv))),
            fh if y1 == wh else min(fh, int(round(y1 * inv))),
        )
    return x0, y0, x1, y1


def _detect_felt_bounds(hsv: np.ndarray, cx0: int, cy0: int, cx1: int, cy1: int) -> Optional[Tuple[int, int, int, int]]:
    """Locate the primary curved table felt region inside the content box (downsampled for < 3 ms speed)."""
    sub = hsv[cy0:cy1, cx0:cx1]
    sh, sw = sub.shape[:2]
    if sh < 40 or sw < 40:
        return None

    scale = 1.0
    work = sub
    if sw > 480:
        scale = 480.0 / float(sw)
        work = cv2.resize(sub, (480, max(24, int(round(sh * scale)))), interpolation=cv2.INTER_AREA)
    wh, ww = work.shape[:2]

    # Primary green / emerald / teal casino felt (high saturation rejects dark-mode browser/YouTube UI)
    felt = cv2.inRange(work, np.array([34, 42, 24]), np.array([98, 255, 215]))
    felt = cv2.morphologyEx(felt, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    felt = cv2.morphologyEx(felt, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))

    contours, _ = cv2.findContours(felt, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = max(contours, key=cv2.contourArea) if contours else None

    # Fallback to saturated royal/azure blue felt only when no green felt is present
    if best is None or cv2.contourArea(best) < 0.05 * ww * wh:
        felt_blue = cv2.inRange(work, np.array([99, 70, 30]), np.array([128, 255, 215]))
        felt_blue = cv2.morphologyEx(felt_blue, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        felt_blue = cv2.morphologyEx(felt_blue, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        b_cnts, _ = cv2.findContours(felt_blue, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        b_best = max(b_cnts, key=cv2.contourArea) if b_cnts else None
        if b_best is None or cv2.contourArea(b_best) < 0.05 * ww * wh:
            return None
        felt = felt_blue
        best = b_best

    x, y, w, h = cv2.boundingRect(best)
    # Trim sparse outer columns (< 10% felt) so stray colored sidebar thumbnails never widen the table box
    roi_felt = felt[y : y + h, x : x + w] > 0
    col_frac = roi_felt.mean(axis=0)
    dense_cols = np.where(col_frac >= 0.10)[0]
    if len(dense_cols) >= max(12, int(0.3 * w)):
        x = x + int(dense_cols[0])
        w = int(dense_cols[-1] - dense_cols[0] + 1)

    inv = 1.0 / scale
    fx0 = cx0 + int(round(x * inv))
    fy0 = cy0 + int(round(y * inv))
    fx1 = min(cx1, cx0 + int(round((x + w) * inv)))
    fy1 = min(cy1, cy0 + int(round((y + h) * inv)))
    return fx0, fy0, fx1, fy1


def _find_hud_bottom_bar(
    frame: np.ndarray,
    hsv: np.ndarray,
    vx0: int,
    vx1: int,
    fy1: int,
    cy1: int,
    use_ocr: bool = False,
) -> Tuple[Optional[int], bool]:
    """
    Detect Evolution/Pragmatic bottom dark HUD bar ('BALANCE' / 'TOTAL BET') beneath/at the bottom of
    the felt. Returns (hud_bottom_y_px, anchor_confirmed).
    """
    fh, fw = frame.shape[:2]
    vw = max(1, vx1 - vx0)
    search_y0 = max(0, int(fy1 - 0.14 * fh))
    search_y1 = min(fh, max(fy1 + 4, cy1))
    if search_y1 - search_y0 < 12:
        return None, False

    strip_hsv = hsv[search_y0:search_y1, vx0:vx1]
    # Dark low-saturation bar rows containing crisp light/gold HUD glyphs
    dark_mask = (strip_hsv[..., 2] < 62) & (strip_hsv[..., 1] < 95)
    bright_text = strip_hsv[..., 2] > 165
    dark_row_frac = dark_mask.mean(axis=1)
    text_row_frac = bright_text.mean(axis=1)

    hud_rows = np.where((dark_row_frac >= 0.55) & (text_row_frac >= 0.004))[0]
    hud_bottom: Optional[int] = None
    confirmed = False

    if len(hud_rows) >= 4:
        # Walk to the bottom of the HUD strip (stop at any luminance seam or ~3% bottom padding
        # so dark-mode browser/YouTube pages below the 16:9 player are never merged into the HUD).
        last_text_row = int(hud_rows[-1])
        row_val = np.median(strip_hsv[..., 2], axis=1)
        max_pad = max(8, int(round(0.03 * vw * 9.0 / 16.0)))
        end_r = last_text_row
        while (
            end_r + 1 < len(dark_row_frac)
            and (end_r - last_text_row) < max_pad
            and dark_row_frac[end_r + 1] >= 0.55
            and abs(float(row_val[end_r + 1]) - float(row_val[end_r])) < 3.5
        ):
            end_r += 1
        hud_bottom = search_y0 + end_r + 1
        confirmed = True

    if use_ocr and vw >= 320:
        ocr_y0 = max(0, (hud_bottom - int(0.10 * fh)) if hud_bottom else search_y0)
        ocr_y1 = hud_bottom if hud_bottom else search_y1
        if ocr_y1 - ocr_y0 >= 14:
            for text, score, (_, by0, _, by1) in run_ocr_boxes(frame[ocr_y0:ocr_y1, vx0:vx1]):
                up = text.upper()
                if score >= 0.55 and any(k in up for k in _HUD_ANCHOR_KEYWORDS):
                    confirmed = True
                    if hud_bottom is None:
                        hud_bottom = min(cy1, ocr_y0 + by1 + max(4, int(0.012 * fh)))
                    break

    return hud_bottom, confirmed


def _detect_hud_only_viewport(
    frame: np.ndarray,
    hsv: np.ndarray,
    cx0: int,
    cy0: int,
    cx1: int,
    cy1: int,
    use_ocr: bool = False,
) -> Optional[Tuple[int, int, int, int]]:
    """Fallback viewport inference from the dark bottom HUD bar when table felt is non-green/blue (e.g. red/black)."""
    cw, ch = cx1 - cx0, cy1 - cy0
    if cw < 160 or ch < 90:
        return None
    search_y0 = cy0 + int(0.35 * ch)
    sub = hsv[search_y0:cy1, cx0:cx1]
    dark = (sub[..., 2] < 62) & (sub[..., 1] < 95)
    bright = sub[..., 2] > 165
    # Find contiguous dark+text HUD rows
    row_dark = dark.mean(axis=1)
    row_text = bright.mean(axis=1)
    hud_rows = np.where((row_dark >= 0.35) & (row_text >= 0.003))[0]
    if len(hud_rows) < 4:
        return None
    r0 = max(0, int(hud_rows[0]) - 2)
    r1 = min(sub.shape[0], int(hud_rows[-1]) + 10)
    band_dark = dark[r0:r1, :].mean(axis=0) >= 0.55
    # Longest contiguous horizontal run of dark HUD bar (ignores bright sidebars)
    best_s, best_e = 0, 0
    s = 0
    while s < len(band_dark):
        if band_dark[s]:
            e = s
            while e < len(band_dark) and band_dark[e]:
                e += 1
            if (e - s) > (best_e - best_s):
                best_s, best_e = s, e
            s = e
        else:
            s += 1
    if (best_e - best_s) < 0.35 * cw:
        return None
    vx0 = cx0 + best_s
    vx1 = cx0 + best_e
    vw = max(1, vx1 - vx0)
    hud_bottom, hud_ok = _find_hud_bottom_bar(frame, hsv, vx0, vx1, search_y0 + r1, cy1, use_ocr=use_ocr)
    if not hud_ok or hud_bottom is None:
        return None
    vy1 = cy1 if (cy1 - hud_bottom) < 0.035 * ch else hud_bottom
    expected_vh = int(round(vw * 9.0 / 16.0))
    vy0 = cy0 if abs((vy1 - cy0) - expected_vh) <= 0.08 * expected_vh else max(cy0, vy1 - expected_vh)
    return vx0, vy0, vx1, vy1


def detect_game_viewport(frame: np.ndarray, use_ocr: bool = False) -> Tuple[Box, float, List[str]]:
    """
    Detect the normalized `{x, y, w, h}` active game viewport inside `frame`.
    Returns `(viewport_box, confidence, anchors_found)`.
    """
    fh, fw = frame.shape[:2]
    anchors: List[str] = []
    cx0, cy0, cx1, cy1 = _trim_letterbox(frame)
    if cx0 > 0 or cy0 > 0 or cx1 < fw or cy1 < fh:
        anchors.append("letterbox_trim")

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    felt_box = _detect_felt_bounds(hsv, cx0, cy0, cx1, cy1)

    if felt_box is None:
        hud_vp = _detect_hud_only_viewport(frame, hsv, cx0, cy0, cx1, cy1, use_ocr=use_ocr)
        if hud_vp is not None:
            vx0, vy0, vx1, vy1 = hud_vp
            anchors.append("bottom_hud_bar")
            vp_candidate = clamp_viewport({
                "x": round(vx0 / fw, 5),
                "y": round(vy0 / fh, 5),
                "w": round((vx1 - vx0) / fw, 5),
                "h": round((vy1 - vy0) / fh, 5),
            })
            dig_roi = map_box_to_frame(EVO_DIGITAL_DEALER_VP, vp_candidate)
            if segment_cards(_crop_norm(frame, dig_roi)):
                anchors.append("top_right_digital_hand")
            conf = 0.80 + (0.06 if "top_right_digital_hand" in anchors else 0.0)
            return vp_candidate, round(conf, 3), anchors

        vp = clamp_viewport({"x": cx0 / fw, "y": cy0 / fh, "w": (cx1 - cx0) / fw, "h": (cy1 - cy0) / fh})
        return vp, 0.55, anchors

    fx0, fy0, fx1, fy1 = felt_box
    anchors.append("table_felt")

    # Horizontal viewport bounds: felt spans the game player width while sidebars sit outside [fx0, fx1].
    # Snap small (< 3.5%) studio edge margins to the content edge when there is no sidebar.
    cw = cx1 - cx0
    no_sidebar = (fx0 - cx0) < 0.035 * cw and (cx1 - fx1) < 0.035 * cw
    vx0 = cx0 if no_sidebar else fx0
    vx1 = cx1 if no_sidebar else fx1
    vw = max(1, vx1 - vx0)

    hud_bottom, hud_ok = _find_hud_bottom_bar(frame, hsv, vx0, vx1, fy1, cy1, use_ocr=use_ocr)
    if hud_ok:
        anchors.append("bottom_hud_bar")

    vy1 = hud_bottom if hud_bottom is not None else min(cy1, fy1 + int(round(0.06 * (fy1 - fy0))))
    if (cy1 - vy1) < 0.035 * (cy1 - cy0):
        vy1 = cy1

    # Infer top of 16:9 game viewport: if the window has browser/header chrome above the 16:9 stream,
    # snap vy0 using the 16:9 player height while never cutting below the felt top margin.
    expected_vh = int(round(vw * 9.0 / 16.0))
    content_h = vy1 - cy0
    if abs(content_h - expected_vh) <= 0.08 * expected_vh:
        vy0 = cy0
    elif content_h > expected_vh:
        vy0 = max(cy0, min(fy0, vy1 - expected_vh))
    else:
        vy0 = cy0

    # Check for top-right digital hand overlay bright card anchor inside the candidate viewport
    vp_candidate = clamp_viewport({
        "x": round(vx0 / fw, 5),
        "y": round(vy0 / fh, 5),
        "w": round((vx1 - vx0) / fw, 5),
        "h": round((vy1 - vy0) / fh, 5),
    })
    dig_roi = map_box_to_frame(EVO_DIGITAL_DEALER_VP, vp_candidate)
    if segment_cards(_crop_norm(frame, dig_roi)):
        anchors.append("top_right_digital_hand")

    conf = 0.78 + (0.12 if hud_ok else 0.0) + (0.06 if "top_right_digital_hand" in anchors else 0.0)
    return vp_candidate, round(min(0.99, conf), 3), anchors


def _yellow_highlight_score(roi_bgr: np.ndarray) -> float:
    """Score gold/yellow text prominence on a nickname plate (Evolution highlights the hero's seat in gold)."""
    if roi_bgr is None or roi_bgr.size == 0:
        return 0.0
    b, g, r = cv2.split(roi_bgr)
    yellow = np.clip((r.astype(np.int16) + g.astype(np.int16)) // 2 - b.astype(np.int16), 0, 255)
    return float(np.percentile(yellow, 97))


def auto_detect_table(
    frame_bytes: bytes,
    studio_hint: str = "evolution",
    target_nickname: str = "",
    nickname_detector: Optional[NicknameDetector] = None,
    use_hud_ocr: bool = False,
) -> Dict[str, object]:
    """
    Decode `frame_bytes` strictly in RAM, locate the active game viewport, map all studio ROIs
    into frame-normalized coordinates, and detect occupied seats + player nickname.
    """
    if not HAS_CV2:
        raise RuntimeError("OpenCV (cv2) is required for table auto-detection.")

    buf = np.frombuffer(frame_bytes, dtype=np.uint8)
    frame = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if frame is None:
        del buf
        raise ValueError("Could not decode frame for table auto-detection.")

    try:
        fh, fw = frame.shape[:2]
        studio = "pragmatic" if studio_hint.lower() == "pragmatic" else "evolution"
        viewport, det_conf, anchors = detect_game_viewport(frame, use_ocr=use_hud_ocr)

        mapped = map_layout_to_frame(get_layout(studio), viewport)
        dealer_digital_roi = (
            map_box_to_frame(EVO_DIGITAL_DEALER_VP, viewport) if studio == "evolution" else None
        )
        player_digital_roi = (
            map_box_to_frame(EVO_DIGITAL_PLAYER_VP, viewport) if studio == "evolution" else None
        )

        detector = nickname_detector or NicknameDetector()
        seats_roi: List[Dict[str, object]] = mapped["seats_roi"]  # type: ignore[assignment]

        label_crops: Dict[str, np.ndarray] = {}
        card_occupied: List[str] = []
        gold_scores: Dict[str, float] = {}

        for seat in seats_roi:
            sid = str(seat["seat_id"])
            n_crop = _crop_norm(frame, seat["nickname_roi"])  # type: ignore[arg-type]
            c_crop = _crop_norm(frame, seat["cards_roi"])     # type: ignore[arg-type]
            label_crops[sid] = n_crop
            gold_scores[sid] = _yellow_highlight_score(n_crop)
            if segment_cards(c_crop):
                card_occupied.append(sid)

        raw_map, _ = detector.match_player_seats(label_crops, target_nickname)
        nickname_seat_map = {sid: txt for sid, txt in raw_map.items() if _is_real_nickname(txt)}

        matched_my_seats: List[str] = []
        target = target_nickname.strip()
        if target:
            matched_my_seats = [
                sid for sid, txt in nickname_seat_map.items() if _string_similarity(target, txt) >= 75.0
            ]

        occupied_seats = sorted(
            set(nickname_seat_map.keys()) | set(card_occupied),
            key=lambda s: int(s.split("_")[1]) if "_" in s and s.split("_")[1].isdigit() else 99,
        )

        # Auto-infer player_nickname when none was typed yet:
        # if exactly one nickname is on the table, or pick the gold-highlighted hero plate.
        detected_nickname = target
        if matched_my_seats:
            detected_nickname = nickname_seat_map.get(matched_my_seats[0], target)
        elif not target and nickname_seat_map:
            if len(nickname_seat_map) == 1:
                only_sid, only_name = next(iter(nickname_seat_map.items()))
                detected_nickname = only_name
                matched_my_seats = [only_sid]
            else:
                best_sid = max(nickname_seat_map.keys(), key=lambda s: gold_scores.get(s, 0.0))
                if gold_scores.get(best_sid, 0.0) >= 35.0:
                    detected_nickname = nickname_seat_map[best_sid]
                    matched_my_seats = [best_sid]

        return {
            "studio": studio,
            "ref_width": fw,
            "ref_height": fh,
            "viewport": viewport,
            "dealer_roi": mapped["dealer_roi"],
            "dealer_digital_roi": dealer_digital_roi,
            "player_digital_roi": player_digital_roi,
            "seats_roi": seats_roi,
            "auto_detected": True,
            "locked": False,
            "detection_confidence": det_conf,
            "anchors": anchors,
            "nickname_seat_map": nickname_seat_map,
            "occupied_seats": occupied_seats,
            "matched_my_seats": matched_my_seats,
            "detected_nickname": detected_nickname,
        }
    finally:
        del frame
        del buf
