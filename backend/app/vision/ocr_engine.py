"""Process-wide, lazily-created RapidOCR (ONNX) engine shared by card-rank and nickname reading.

Everything runs locally and strictly on in-memory numpy arrays (no temp files, no network).
"""
from __future__ import annotations

import threading
from typing import Any, List, Optional, Tuple

import numpy as np

try:
    from rapidocr_onnxruntime import RapidOCR
    HAS_RAPIDOCR = True
except ImportError:  # pragma: no cover
    RapidOCR = None  # type: ignore
    HAS_RAPIDOCR = False

_LOCK = threading.Lock()
_ENGINE: Any = None
_LOAD_FAILED = False


def _get_engine() -> Any:
    global _ENGINE, _LOAD_FAILED
    if _ENGINE is None and not _LOAD_FAILED and HAS_RAPIDOCR:
        try:
            # Cap ONNX intra/inter threads and detector side length so small crops take ~15-28 ms
            # instead of upscaling 68px plates to 736px+ and thrashing all CPU cores (~1600 ms).
            _ENGINE = RapidOCR(
                intra_op_num_threads=2,
                inter_op_num_threads=1,
                det_limit_side_len=384,
                det_limit_type="max",
                use_cls=False,
            )
        except Exception:  # pragma: no cover - model load failure degrades to template-only
            _LOAD_FAILED = True
    return _ENGINE


def ocr_available() -> bool:
    return _get_engine() is not None


def warmup_ocr() -> bool:
    """Eagerly load ONNX OCR weights at app startup so the first live vision frame stays < 50 ms."""
    return _get_engine() is not None


def run_ocr(img: np.ndarray, **kwargs: Any) -> List[Tuple[str, float]]:
    """Run RapidOCR and return [(text, score)] (empty on any failure / when unavailable).

    ``use_det=False`` treats the whole image as one text line (used for single rank glyph crops).
    """
    engine = _get_engine()
    if engine is None or img is None or img.size == 0:
        return []
    try:
        with _LOCK:
            result, _ = engine(img, **kwargs)
    except Exception:
        return []
    out: List[Tuple[str, float]] = []
    for item in result or []:
        try:
            if kwargs.get("use_det") is False:
                text, score = item[0], item[1]
            else:
                text, score = item[1], item[2]
            text = str(text).strip()
            if text:
                out.append((text, float(score)))
        except Exception:
            continue
    return out


def run_ocr_boxes(img: np.ndarray) -> List[Tuple[str, float, Tuple[int, int, int, int]]]:
    """Full detect+recognize pass returning [(text, score, (x0, y0, x1, y1))] in image pixels."""
    engine = _get_engine()
    if engine is None or img is None or img.size == 0:
        return []
    try:
        with _LOCK:
            result, _ = engine(img)
    except Exception:
        return []
    out: List[Tuple[str, float, Tuple[int, int, int, int]]] = []
    for item in result or []:
        try:
            pts = np.asarray(item[0], dtype=np.float32)
            x0, y0 = pts.min(axis=0)
            x1, y1 = pts.max(axis=0)
            out.append((str(item[1]).strip(), float(item[2]), (int(x0), int(y0), int(x1), int(y1))))
        except Exception:
            continue
    return out
