import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import ocr_check  # noqa: E402

# The real Walmart receipt that exposed the bug: Haiku (on both the first AND a same-model second
# read) attached these three prices to the wrong items. These are the rows an independent OCR engine
# actually reads off the photo.
ROW1_WORDS = ["EQ", "NICO", "LOZ", "068113114797", "32.98", "N"]
ROW2_WORDS = ["SONOMA", "PEPP", "083041500999", "F", "6.88", "O"]
ROW3_WORDS = ["UDIS", "GLUTEN", "069899781033", "F", "9.18", "O"]


def _box(x0, y0, w=50, h=20):
    return [[x0, y0], [x0 + w, y0], [x0 + w, y0 + h], [x0, y0 + h]]


def _row_boxes(words, y0, x_start=10, step=60, h=20, slant=1):
    # a little per-word y jitter simulates a photo tilted a few degrees
    return [(_box(x_start + i * step, y0 + i * slant, w=step - 5, h=h), w) for i, w in enumerate(words)]


def fake_boxes():
    return _row_boxes(ROW1_WORDS, y0=100) + _row_boxes(ROW2_WORDS, y0=160) + _row_boxes(ROW3_WORDS, y0=220)


def test_group_rows_reconstructs_printed_rows_from_tilted_boxes():
    rows = ocr_check.group_rows(fake_boxes())
    assert rows == [
        "EQ NICO LOZ 068113114797 32.98 N",
        "SONOMA PEPP 083041500999 F 6.88 O",
        "UDIS GLUTEN 069899781033 F 9.18 O",
    ]


def _extraction(prices):
    # descriptions as the model would plausibly write them -- not the raw OCR row text -- each
    # starting with the item's name (>=3 letters) so it can anchor against the printed row.
    lines = [
        {"description": "Nico Lozenges", "qty": 1, "unit_price": prices[0], "line_total": prices[0]},
        {"description": "Sonoma Pepper Jack", "qty": 1, "unit_price": prices[1], "line_total": prices[1]},
        {"description": "Udis Gluten Free Bread", "qty": 1, "unit_price": prices[2], "line_total": prices[2]},
    ]
    return {"lines": lines, "subtotal": sum(prices), "tax": 0, "total": sum(prices), "confidence": "high"}


def test_pairing_problems_catches_swapped_prices():
    rows = ocr_check.group_rows(fake_boxes())
    swapped = _extraction([6.88, 9.18, 32.98])  # right prices, wrong items -- the actual bug
    problems = ocr_check.pairing_problems(swapped, rows)
    assert problems == [
        "price 6.88 is printed next to SONOMA, not Nico Lozenges",
        "price 9.18 is printed next to UDIS, not Sonoma Pepper Jack",
        "price 32.98 is printed next to EQ, not Udis Gluten Free Bread",
    ]


def test_pairing_problems_passes_correct_pairing():
    rows = ocr_check.group_rows(fake_boxes())
    correct = _extraction([32.98, 6.88, 9.18])
    assert ocr_check.pairing_problems(correct, rows) == []
