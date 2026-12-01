import pathlib
import sys
from types import SimpleNamespace as NS

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import router  # noqa: E402

INV = router.invoices()


def truth_as_extraction(v, **over):
    d = {"invoice_number": v["truth"]["invoice_number"], "lines": [dict(l) for l in v["truth"]["lines"]],
         "subtotal": v["truth"]["subtotal"], "tax": v["truth"]["tax"], "total": v["truth"]["total"], "confidence": "high"}
    d.update(over)
    return d


def test_data_is_consistent():
    assert len(INV) == 40
    assert all((router.ROOT / v["photo"]).exists() and v["quality"] in ("scan", "phone", "rough") for v in INV)
    for v in INV:
        assert router.checks(truth_as_extraction(v)) == [], v["id"]
        assert router.is_correct(truth_as_extraction(v), v["truth"])


def test_checks_catch_amount_due_mistake():
    v = next(x for x in INV if "prev_balance" in x["traps"])
    bad = truth_as_extraction(v, total=v["truth"]["total"] + 100)
    assert router.checks(bad) and not router.is_correct(bad, v["truth"])


def test_checks_catch_dropped_line():
    v = INV[0]
    d = truth_as_extraction(v)
    d["lines"] = d["lines"][1:]
    assert router.checks(d)


def test_right_totals_wrong_qty_and_price_is_wrong():
    v = INV[0]
    d = truth_as_extraction(v)
    true_line = v["truth"]["lines"][0]
    # line_total kept identical to truth (as it would be if the model just mis-split qty x price),
    # but qty and unit_price are wrong -- this must be caught for inventory purposes.
    d["lines"][0] = dict(true_line, qty=true_line["qty"] + 5, unit_price=true_line["unit_price"] - 0.70)
    assert not router.is_correct(d, v["truth"])


def test_return_as_positive_qty_negative_price_is_correct():
    v = next(x for x in INV if "return" in x["traps"])
    d = truth_as_extraction(v)
    for l in d["lines"]:
        if l["qty"] < 0:
            l["unit_price"] = -l["unit_price"]
            l["qty"] = 1
    assert router.is_correct(d, v["truth"])


def test_swapped_prices_same_totals_is_wrong():
    v = INV[0]
    d = truth_as_extraction(v)
    l0, l1 = d["lines"][0], d["lines"][1]
    l0["qty"], l1["qty"] = l1["qty"], l0["qty"]
    l0["unit_price"], l1["unit_price"] = l1["unit_price"], l0["unit_price"]
    l0["line_total"], l1["line_total"] = l1["line_total"], l0["line_total"]
    assert not router.is_correct(d, v["truth"])


def test_routing_rules():
    v = INV[0]
    good = {"data": truth_as_extraction(v, confidence="medium")}
    out, esc = router.route(good, lambda: "STRONG", "checks")
    assert not esc and out is good
    out, esc = router.route(good, lambda: "STRONG", "confidence")
    assert esc and out == "STRONG"


def test_extract_uses_forced_tool():
    seen = {}

    class C:
        def __init__(self):
            self.messages = self

        def create(self, **kw):
            seen.update(kw)
            return NS(usage=NS(input_tokens=900, output_tokens=400),
                      content=[NS(type="tool_use", input=truth_as_extraction(INV[0]))])
    r = router.extract(C(), router.CHEAP, INV[0])
    assert seen["messages"][0]["content"][0]["type"] == "image"
    assert seen["tool_choice"]["name"] == "record_invoice" and r["cost"] > 0
