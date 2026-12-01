"""Builds data/invoices.json: 40 messy supplier invoices as plain text, with the true numbers.

Six supplier layouts, plus real-world traps: case packs, discount lines, returns, a 'previous balance'
that is NOT part of the invoice total, tax-exempt items, wrapped descriptions, and OCR noise (O for 0, l for 1).
Seeded, so everyone gets the same file.  Run: python scripts/make_invoices.py
"""
import json
import pathlib
import random

R = random.Random(9)
ITEMS = [("Caramel Syrup 750ml", 6.50), ("Vanilla Syrup 750ml", 6.20), ("Peach Iced Tea 12pk", 9.80),
         ("Sparkling Water 500ml 24pk", 11.40), ("Sea Salt Chips 200g", 2.45), ("BBQ Chips 200g", 2.45),
         ("Rolled Oats 1kg", 3.10), ("Oat Milk 1L", 2.85), ("Basmati Rice 5kg", 12.90), ("Olive Oil 1L", 8.75),
         ("Dish Soap 750ml", 2.30), ("Paper Towels 6-roll", 7.60), ("Granola Bars 6pk", 3.95),
         ("Marinara Sauce 680g", 3.25), ("Penne Pasta 500g", 1.35), ("Toothpaste 120g", 2.10)]
SUPPLIERS = ["Brightvale Distributors", "Northstar Wholesale", "Lone Star Foods Supply", "Metro Pantry Co.",
             "Gulf Coast Beverage", "Red River Household"]


def money(x):
    return f"{x:,.2f}"


def noisy(s, on):
    """OCR-style noise on a printed number: 0->O, 1->l (only sometimes)."""
    if not on:
        return s
    return s.replace("0", "O", 1) if "0" in s else s.replace("1", "l", 1)


def make(i):
    sup = SUPPLIERS[i % len(SUPPLIERS)]
    layout = i % 6
    traps = set(R.sample(["case", "discount", "return", "prev_balance", "exempt", "wrap", "ocr"], k=R.randint(0, 3)))
    lines = []
    for name, price in R.sample(ITEMS, R.randint(3, 7)):
        qty = R.randint(2, 30)
        unit = round(price * R.choice([1, 1, 1.04, 0.97]), 2)
        desc = name
        if "case" in traps and not any("CS" in l["description"] for l in lines):
            qty, unit, desc = R.randint(1, 4), round(unit * 12, 2), f"{name} (CS 12/ct)"
        lines.append({"description": desc, "qty": qty, "unit_price": unit, "line_total": round(qty * unit, 2), "taxable": True})
    if "return" in traps:
        l = lines[0]
        lines.append({"description": f"RETURN - {l['description']} damaged", "qty": -1, "unit_price": l["unit_price"],
                      "line_total": -l["unit_price"], "taxable": True})
    if "discount" in traps:
        d = round(sum(l["line_total"] for l in lines) * 0.03, 2)
        lines.append({"description": "Volume discount 3%", "qty": 1, "unit_price": -d, "line_total": -d, "taxable": True})
    if "exempt" in traps:
        for l in lines[:2]:
            l["taxable"] = False
    subtotal = round(sum(l["line_total"] for l in lines), 2)
    rate = R.choice([0.0625, 0.0825])
    tax = round(sum(l["line_total"] for l in lines if l["taxable"]) * rate, 2)
    total = round(subtotal + tax, 2)
    prev = round(R.uniform(80, 900), 2) if "prev_balance" in traps else 0
    num = f"INV-{R.randint(10000, 99999)}"
    date = f"2026-11-{R.randint(1, 28):02d}"
    ocr_line = R.randrange(len(lines)) if "ocr" in traps else -1

    out = []
    if layout == 0:
        out += [sup.upper(), f"Invoice #: {num}    Date: {date}", "", f"{'QTY':>4}  {'DESCRIPTION':<34}{'UNIT':>9}{'AMOUNT':>11}"]
        for k, l in enumerate(lines):
            out.append(f"{l['qty']:>4}  {l['description'][:34]:<34}{money(l['unit_price']):>9}{noisy(money(l['line_total']), k == ocr_line):>11}")
    elif layout == 1:
        out += [f"{sup} | Bill to: Store #4 | {date}", f"Ref {num}", "-" * 60]
        for k, l in enumerate(lines):
            out.append(f"{l['description']} ... {l['qty']} @ ${money(l['unit_price'])} = ${noisy(money(l['line_total']), k == ocr_line)}")
    elif layout == 2:
        out += [f"*** {sup} ***", f"INVOICE {num}", f"Invoice date {date}", "", "Item / Description              Ext.   Qty  Price"]
        for k, l in enumerate(lines):
            d = l["description"]
            if "wrap" in traps and len(d) > 18:
                out.append(f"{d[:18]:<30}{noisy(money(l['line_total']), k == ocr_line):>8}{l['qty']:>5}  {money(l['unit_price'])}")
                out.append(f"  {d[18:]}")
            else:
                out.append(f"{d[:30]:<30}{noisy(money(l['line_total']), k == ocr_line):>8}{l['qty']:>5}  {money(l['unit_price'])}")
    elif layout == 3:
        out += [f"From: {sup}", f"No. {num} / {date}", ""]
        for k, l in enumerate(lines):
            out.append(f"- {l['qty']}x {l['description']}: unit {money(l['unit_price'])}, line {noisy(money(l['line_total']), k == ocr_line)}"
                       + ("" if l["taxable"] else " (tax exempt)"))
    elif layout == 4:
        out += [f"{sup}", f"Date {date}  Invoice {num}", "", "Description;Qty;Unit;Total"]
        for k, l in enumerate(lines):
            out.append(f"{l['description']};{l['qty']};{money(l['unit_price'])};{noisy(money(l['line_total']), k == ocr_line)}")
    else:
        out += [f"{sup} - Delivery Invoice", f"{num}", f"Delivered {date}", ""]
        for k, l in enumerate(lines):
            out.append(f"{l['description']:<36} {l['qty']:>3} x {money(l['unit_price']):>8}   {noisy(money(l['line_total']), k == ocr_line):>9}")
    if "exempt" in traps and layout != 3:
        out.append("Note: first 2 items tax exempt")
    out += ["", f"Subtotal {money(subtotal)}", f"Sales tax ({rate * 100:g}%) {money(tax)}", f"INVOICE TOTAL {money(total)}"]
    if prev:
        out += [f"Previous balance {money(prev)}", f"AMOUNT DUE {money(total + prev)}"]
    out.append("Thank you for your business")
    return {"id": f"V{i + 1:02d}", "supplier": sup, "traps": sorted(traps), "text": "\n".join(out),
            "truth": {"invoice_number": num, "subtotal": subtotal, "tax": tax, "total": total,
                      "lines": [{k: l[k] for k in ("description", "qty", "unit_price", "line_total")} for l in lines]}}


def main():
    inv = [make(i) for i in range(40)]
    out = pathlib.Path(__file__).resolve().parents[1] / "data" / "invoices.json"
    out.write_text(json.dumps(inv, indent=2), encoding="utf-8")
    from collections import Counter
    print(f"wrote {len(inv)} invoices; traps:", dict(Counter(t for x in inv for t in x["traps"])))


if __name__ == "__main__":
    main()
