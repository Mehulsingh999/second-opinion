"""Independent OCR check: is each extracted price actually printed next to that item's description?

A same-model second read can repeat the model's own pairing mistake -- it isn't independent evidence.
This runs a separate, non-LLM OCR engine (rapidocr_onnxruntime) over the photo and checks each
extracted price against the printed row it actually sits on.
"""
from __future__ import annotations

import io

_ENGINE = None
_IMPORT_ERROR = None


def _get_engine():
    global _ENGINE, _IMPORT_ERROR
    if _ENGINE is not None or _IMPORT_ERROR is not None:
        return _ENGINE
    try:
        from rapidocr_onnxruntime import RapidOCR
        _ENGINE = RapidOCR()
    except Exception as e:  # pragma: no cover - exercised only when the package is missing/broken
        _IMPORT_ERROR = e
    return _ENGINE


def _num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def group_rows(boxes) -> list[str]:
    """Group OCR text boxes into printed rows and sort each row left to right.

    boxes: an iterable of (box_points, text), where box_points is the 4 (x, y) corners RapidOCR
    returns (ignoring its confidence score). Boxes whose vertical center is within ~60% of the
    median box height belong to the same row -- this tolerates a photo tilted a few degrees.
    """
    items = []
    for box, text in boxes:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        items.append({"cy": sum(ys) / len(ys), "h": max(ys) - min(ys), "cx": min(xs), "text": text})
    if not items:
        return []

    heights = sorted(b["h"] for b in items if b["h"] > 0) or [1.0]
    thresh = heights[len(heights) // 2] * 0.6

    items.sort(key=lambda b: b["cy"])
    rows = []
    for b in items:
        best, best_dist = None, None
        for row in rows:
            d = abs(b["cy"] - row["cy"])
            if d <= thresh and (best_dist is None or d < best_dist):
                best, best_dist = row, d
        if best is None:
            rows.append({"cy": b["cy"], "boxes": [b]})
        else:
            best["boxes"].append(b)
            best["cy"] = sum(x["cy"] for x in best["boxes"]) / len(best["boxes"])

    rows.sort(key=lambda r: r["cy"])
    out = []
    for row in rows:
        row["boxes"].sort(key=lambda b: b["cx"])
        out.append(" ".join(b["text"] for b in row["boxes"]))
    return out


def ocr_rows(image_bytes: bytes) -> list[str]:
    """Run OCR on the photo and return its printed rows, top to bottom.

    Returns [] (with a printed warning) if OCR isn't installed or fails on this image -- the app
    must never crash, and must never pretend to have checked something it couldn't.
    """
    engine = _get_engine()
    if engine is None:
        print(f"ocr_check: OCR unavailable ({_IMPORT_ERROR}); skipping independent row check.")
        return []
    try:
        import numpy as np
        from PIL import Image

        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        result, _elapse = engine(np.array(img))
    except Exception as e:
        print(f"ocr_check: OCR failed ({e}); skipping independent row check.")
        return []
    if not result:
        return []
    return group_rows([(box, text) for box, text, _score in result])


def _normalize_price_text(s: str) -> str:
    return str(s).replace("O", "0").replace("l", "1").replace("$", "").replace(",", "").replace(" ", "")


def pairing_problems(extraction: dict, rows: list[str]) -> list[str]:
    """Check each extracted line's price against the OCR'd row it's actually printed on.

    For each line: find the OCR row containing its price (matched after normalizing O->0, l->1 and
    stripping "$", spaces and commas on both sides). If that row's text doesn't contain the first
    word of the line's description, the model paired the price with the wrong item. If OCR never
    finds the price at all, the line is skipped -- OCR can miss text, and a miss is not evidence of
    a pairing error.
    """
    problems = []
    for l in extraction.get("lines") or []:
        price_str = f"{abs(_num(l.get('line_total'))):.2f}"
        desc = str(l.get("description") or "")
        first_word = desc.split()[0].lower() if desc.split() else ""

        found_row = None
        for row in rows:
            if price_str in _normalize_price_text(row):
                found_row = row
                break
        if found_row is None:
            continue

        if len(first_word) >= 3 and first_word not in found_row.lower():
            actual = found_row.split()[0] if found_row.split() else "?"
            problems.append(f"price {price_str} is printed next to {actual}, not {desc}")
    return problems
