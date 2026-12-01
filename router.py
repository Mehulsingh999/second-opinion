"""Photo Router: read PHOTOS of supplier invoices with a cheap model first, escalate to a strong model only when needed.

The question: how do you KNOW the cheap model got it wrong?
  - Ask the model how confident it is           (it says "high" when it's wrong)
  - Check the numbers in code                    (lines add up? subtotal + tax = total?)
"""
from __future__ import annotations

import json
import os
import pathlib
import time

from dotenv import load_dotenv

load_dotenv()
ROOT = pathlib.Path(__file__).resolve().parent
CHEAP = os.getenv("CHEAP_MODEL", "claude-haiku-4-5")
STRONG = os.getenv("STRONG_MODEL", "claude-sonnet-4-6")
# $ per 1M tokens (input, output). Update if your models or prices differ.
PRICES = {CHEAP: (1.00, 5.00), STRONG: (3.00, 15.00)}
TOL = 0.02
STRATEGIES = ["cheap_only", "strong_only", "router_confidence", "router_checks", "router_checks_agree",
              "router_checks_ocr"]

TOOL = {
    "name": "record_invoice",
    "description": "Record the supplier invoice exactly as printed.",
    "input_schema": {
        "type": "object",
        "properties": {
            "invoice_number": {"type": "string"},
            "lines": {"type": "array", "items": {"type": "object", "properties": {
                "description": {"type": "string"}, "qty": {"type": "number"},
                "unit_price": {"type": "number"}, "line_total": {"type": "number"},
                "printed_row": {"type": "string",
                                "description": "The exact text of this row as printed, left to right, including its price."}},
                "required": ["description", "qty", "unit_price", "line_total", "printed_row"]}},
            "subtotal": {"type": "number"},
            "tax": {"type": "number"},
            "total": {"type": "number", "description": "Invoice total. NOT 'amount due' if a previous balance is added."},
            "confidence": {"type": "string", "enum": ["low", "medium", "high"],
                           "description": "How sure you are that every number is right."},
        },
        "required": ["invoice_number", "lines", "subtotal", "tax", "total", "confidence"],
    },
}
SYSTEM = ("You extract supplier invoices for a store from photos. Record every line, including returns and discounts as "
          "negative amounts. The photo may be tilted, blurry, smudged or stained, and printed text may contain scanning "
          "errors (O for 0, l for 1): read carefully. Wrapped descriptions belong to the line above. Read the invoice "
          "row by row, top to bottom. Each item's price is on the SAME printed row as its description. Never move a "
          "price to a different row. If a row shows no quantity, use qty 1.")


def invoices() -> list[dict]:
    return json.loads((ROOT / "data" / "invoices.json").read_text(encoding="utf-8"))


def get_client():
    import anthropic
    key = (os.getenv("ANTHROPIC_API_KEY") or "").strip().strip('"').strip("'").strip()
    return anthropic.Anthropic(api_key=key or None, max_retries=3, timeout=120)


def prepare_upload(raw_bytes: bytes, name: str) -> tuple[bytes, str]:
    """Normalize an uploaded photo: fix phone-camera rotation, drop alpha, cap size."""
    import io

    from PIL import Image, ImageOps

    img = Image.open(io.BytesIO(raw_bytes))
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGB")
    img.thumbnail((1600, 1600))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85)
    return out.getvalue(), "image/jpeg"


def image_block(v: dict) -> dict:
    """v is either a sample invoice (has "photo") or an upload (has "image_bytes" + "media_type")."""
    import base64
    if "image_bytes" in v:
        data = base64.standard_b64encode(v["image_bytes"]).decode()
        media_type = v.get("media_type", "image/jpeg")
    else:
        data = base64.standard_b64encode((ROOT / v["photo"]).read_bytes()).decode()
        media_type = "image/jpeg"
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}}


def extract(client, model: str, v: dict) -> dict:
    """v is one invoice from data/invoices.json, or an uploaded photo. The model only sees the photo, never the text."""
    t0 = time.time()
    r = client.messages.create(model=model, max_tokens=1500, system=SYSTEM, tools=[TOOL],
                               tool_choice={"type": "tool", "name": "record_invoice"},
                               messages=[{"role": "user", "content": [image_block(v),
                                                                      {"type": "text", "text": "Record this invoice."}]}])
    block = next(b for b in r.content if getattr(b, "type", "") == "tool_use")
    pin, pout = PRICES.get(model, (3.00, 15.00))
    return {"model": model, "data": dict(block.input), "seconds": time.time() - t0,
            "cost": (r.usage.input_tokens * pin + r.usage.output_tokens * pout) / 1_000_000}


def extract_second(client, model: str, v: dict) -> dict:
    """A second, independent read of the same photo: list prices top to bottom and pair each with its row's item.
    Used to catch pairing errors (right prices, wrong item) that checks() can't see because the math still works out.
    """
    t0 = time.time()
    r = client.messages.create(model=model, max_tokens=1500, system=SYSTEM, tools=[TOOL],
                               tool_choice={"type": "tool", "name": "record_invoice"},
                               messages=[{"role": "user", "content": [image_block(v),
                                                                      {"type": "text", "text": "List every PRICE on this invoice "
                                                                       "from top to bottom. For each price, record the item "
                                                                       "printed on the same row."}]}])
    block = next(b for b in r.content if getattr(b, "type", "") == "tool_use")
    pin, pout = PRICES.get(model, (3.00, 15.00))
    return {"model": model, "data": dict(block.input), "seconds": time.time() - t0,
            "cost": (r.usage.input_tokens * pin + r.usage.output_tokens * pout) / 1_000_000}


def _num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def _first_word(desc) -> str:
    words = str(desc or "").split()
    return words[0].lower() if words else ""


def checks(d: dict) -> list[str]:
    """Plain-code sanity checks. No model involved. Returns the problems found (empty = passes)."""
    problems = []
    lines = d.get("lines") or []
    if not lines:
        return ["no lines"]
    for i, l in enumerate(lines, 1):
        q, u, t = _num(l.get("qty")), _num(l.get("unit_price")), _num(l.get("line_total"))
        if not abs(q * u - t) <= TOL:
            problems.append(f"line {i}: {q:g} x {u:.2f} != {t:.2f}")
        row = l.get("printed_row")
        if row:
            row_clean = str(row).replace("$", "").replace(",", "").replace(" ", "")
            price_str = f"{abs(t):.2f}"
            first_word = _first_word(l.get("description"))
            price_on_row = price_str in row_clean
            desc_on_row = len(first_word) < 3 or first_word in str(row).lower()
            if not price_on_row or not desc_on_row:
                problems.append(f"line {i}: price {price_str} is not on the same printed row as "
                                 f"'{l.get('description', '')}'")
    s = sum(_num(l.get("line_total")) for l in lines)
    if not abs(s - _num(d.get("subtotal"))) <= TOL:
        problems.append(f"lines add up to {s:.2f}, subtotal says {_num(d.get('subtotal')):.2f}")
    if not abs(_num(d.get("subtotal")) + _num(d.get("tax")) - _num(d.get("total"))) <= TOL:
        problems.append(f"subtotal + tax != total ({_num(d.get('total')):.2f})")
    return problems


def is_correct(d: dict, truth: dict) -> bool:
    """Every number matches the truth: totals, number of lines, each line's total/qty/unit_price, and pairing.

    qty and unit_price are compared by absolute value: a return can be written as qty 1 x -2.38
    or qty -1 x 2.38, and both are the same line. Lines are matched up by sorting both lists on
    (line_total, abs(qty), abs(unit_price)); right numbers attached to the wrong item (same totals,
    swapped prices) are still wrong, so each matched pair must also agree on description.
    """
    for k in ("subtotal", "tax", "total"):
        if not abs(_num(d.get(k)) - truth[k]) <= 0.01:
            return False
    got_lines = d.get("lines") or []
    want_lines = truth["lines"]
    if len(got_lines) != len(want_lines):
        return False

    def got_key(l):
        return (round(_num(l.get("line_total")), 2), round(abs(_num(l.get("qty"))), 2),
                round(abs(_num(l.get("unit_price"))), 2))

    def want_key(l):
        return (round(l["line_total"], 2), round(abs(l["qty"]), 2), round(abs(l["unit_price"]), 2))

    got = sorted(got_lines, key=got_key)
    want = sorted(want_lines, key=want_key)
    for g, w in zip(got, want):
        gk, wk = got_key(g), want_key(w)
        if not all(abs(gk[j] - wk[j]) <= 0.01 for j in range(3)):
            return False
        first_word = _first_word(w.get("description"))
        if first_word and first_word not in str(g.get("description") or "").lower():
            return False
    return True


def agree(a: dict, b: dict) -> list[str]:
    """Differences between two independent reads of the same invoice, keyed by first word of description.

    Catches pairing errors (right prices, wrong item) that checks() can't see because the math still
    works out: if the two reads pair a price to a different item, they disagree here even though each
    read is internally consistent.
    """
    def line_map(d):
        m = {}
        for l in d.get("lines") or []:
            fw = _first_word(l.get("description"))
            if fw:
                m[fw] = round(_num(l.get("line_total")), 2)
        return m

    ma, mb = line_map(a), line_map(b)
    diffs = []
    for k in sorted(set(ma) | set(mb)):
        va, vb = ma.get(k), mb.get(k)
        if va is None or vb is None or abs(va - vb) > 0.01:
            diffs.append(f"{k}: {va if va is not None else '?'} vs {vb if vb is not None else '?'}")
    return diffs


def route(cheap: dict, strong_fn, rule: str) -> tuple[dict, bool]:
    """Returns (final extraction, escalated?)."""
    if rule == "confidence":
        escalate = cheap["data"].get("confidence") != "high"
    else:  # checks
        escalate = bool(checks(cheap["data"]))
    return (strong_fn(), True) if escalate else (cheap, False)
