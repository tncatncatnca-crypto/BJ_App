"""Studio table layouts expressed in *viewport-relative* normalized coordinates.

A layout describes where the dealer hand and the 7 seat card zones / nickname plates sit inside the
game viewport (0.0-1.0 of the viewport, not of the full shared screen). The auto-detector maps these
into frame-normalized ROIs once it knows where the game viewport is.
"""
from __future__ import annotations

from typing import Dict, List, Optional

Box = Dict[str, float]


def default_evolution_seats_roi() -> List[Dict[str, object]]:
    """Normalized 7-seat curved betting arc for live Evolution Classic Blackjack (inset from discard tray & shoe)."""
    xs = [0.11, 0.225, 0.34, 0.452, 0.565, 0.68, 0.795]
    ys = [0.63, 0.68, 0.72, 0.74, 0.72, 0.68, 0.63]
    seats: List[Dict[str, object]] = []
    for idx, (x, y) in enumerate(zip(xs, ys), start=1):
        seats.append({
            "seat_index": idx,
            "seat_id": f"seat_{idx}",
            "cards_roi": {"x": round(x, 4), "y": round(y, 4), "w": 0.095, "h": 0.12},
            "nickname_roi": {"x": round(x, 4), "y": round(y + 0.125, 4), "w": 0.095, "h": 0.038},
        })
    return seats


def default_pragmatic_seats_roi() -> List[Dict[str, object]]:
    """Normalized 7-seat arc approximation for 1080p Pragmatic Play Live Blackjack."""
    xs = [0.07, 0.20, 0.33, 0.455, 0.58, 0.705, 0.83]
    ys = [0.58, 0.63, 0.67, 0.69, 0.67, 0.63, 0.58]
    seats: List[Dict[str, object]] = []
    for idx, (x, y) in enumerate(zip(xs, ys), start=1):
        seats.append({
            "seat_index": idx,
            "seat_id": f"seat_{idx}",
            "cards_roi": {"x": round(x, 4), "y": round(y, 4), "w": 0.095, "h": 0.125},
            "nickname_roi": {"x": round(x, 4), "y": round(y + 0.13, 4), "w": 0.095, "h": 0.038},
        })
    return seats


DEALER_ROI: Dict[str, Box] = {
    "evolution": {"x": 0.42, "y": 0.46, "w": 0.16, "h": 0.13},
    "pragmatic": {"x": 0.42, "y": 0.44, "w": 0.16, "h": 0.13},
}


def get_layout(studio: str) -> Dict[str, object]:
    """Return the viewport-relative layout for a studio ('custom' falls back to Evolution)."""
    key = "pragmatic" if studio == "pragmatic" else "evolution"
    seats = default_pragmatic_seats_roi() if key == "pragmatic" else default_evolution_seats_roi()
    return {"studio": key, "dealer_roi": dict(DEALER_ROI[key]), "seats_roi": seats}


def map_box_to_frame(box: Box, viewport: Box) -> Box:
    """Map a viewport-relative box into frame-normalized coordinates (clamped to the frame)."""
    x = viewport["x"] + float(box["x"]) * viewport["w"]
    y = viewport["y"] + float(box["y"]) * viewport["h"]
    w = float(box["w"]) * viewport["w"]
    h = float(box["h"]) * viewport["h"]
    w = min(1.0, max(0.005, w))
    h = min(1.0, max(0.005, h))
    x = min(1.0 - w, max(0.0, x))
    y = min(1.0 - h, max(0.0, y))
    return {"x": round(x, 5), "y": round(y, 5), "w": round(w, 5), "h": round(h, 5)}


def map_layout_to_frame(layout: Dict[str, object], viewport: Box) -> Dict[str, object]:
    """Map a whole viewport-relative layout into frame-normalized ROIs."""
    seats_out: List[Dict[str, object]] = []
    for seat in layout["seats_roi"]:  # type: ignore[union-attr]
        seats_out.append({
            "seat_index": seat["seat_index"],
            "seat_id": seat["seat_id"],
            "cards_roi": map_box_to_frame(seat["cards_roi"], viewport),
            "nickname_roi": map_box_to_frame(seat["nickname_roi"], viewport),
        })
    return {
        "studio": layout["studio"],
        "dealer_roi": map_box_to_frame(layout["dealer_roi"], viewport),  # type: ignore[arg-type]
        "seats_roi": seats_out,
    }


def clamp_viewport(vp: Optional[Box]) -> Box:
    """Sanitize a viewport box; None means the entire frame."""
    if not vp:
        return {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}
    w = min(1.0, max(0.05, float(vp["w"])))
    h = min(1.0, max(0.05, float(vp["h"])))
    return {
        "x": min(1.0 - w, max(0.0, float(vp["x"]))),
        "y": min(1.0 - h, max(0.0, float(vp["y"]))),
        "w": w,
        "h": h,
    }
