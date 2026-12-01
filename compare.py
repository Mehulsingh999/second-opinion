"""Run all 40 invoices through 4 strategies and print the table for the post.

Each invoice is read ONCE by each model; the routers reuse those results, so the comparison is fair
and you don't pay twice.

  python compare.py          # shows the estimated cost and asks first
  python compare.py --yes
"""
from __future__ import annotations

import argparse
import json
import sys

import router


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="only the first N invoices (for a quick test)")
    a = ap.parse_args()
    inv = router.invoices()[: a.limit or None]
    est = len(inv) * (1800 * 1.0 + 700 * 5.0 + 1800 * 3.0 + 700 * 15.0) / 1_000_000
    print(f"{len(inv)} invoices, read once by {router.CHEAP} and once by {router.STRONG}. Estimated cost: ${est:.2f}")
    if not a.yes and input("Run it? [y/N] ").strip().lower() != "y":
        sys.exit("Cancelled. Nothing was spent.")

    client = router.get_client()
    rows = []
    for v in inv:
        try:
            c = router.extract(client, router.CHEAP, v)
            c2 = router.extract_second(client, router.CHEAP, v)
            s = router.extract(client, router.STRONG, v)
        except Exception as e:
            hint = ("\nThat model name isn't available on your account. Set CHEAP_MODEL or STRONG_MODEL in .env "
                    "to a model you can use.") if "not_found" in str(e) or "NotFound" in type(e).__name__ else ""
            sys.exit(f"Stopped on {v['id']}: {type(e).__name__}: {e}{hint}\nRun python diagnose.py")
        cp, sp = router.checks(c["data"]), router.checks(s["data"])
        ap = router.agree(c["data"], c2["data"])
        row = {"id": v["id"], "traps": v["traps"], "quality": v["quality"], "cheap": c, "cheap_second": c2, "strong": s,
               "cheap_problems": cp, "agree_problems": ap,
               "cheap_ok": router.is_correct(c["data"], v["truth"]), "strong_ok": router.is_correct(s["data"], v["truth"])}
        rows.append(row)
        print(f"  {v['id']} {v['quality']:<5} cheap={'ok   ' if row['cheap_ok'] else 'WRONG'} conf={c['data'].get('confidence', '?'):<6} "
              f"checks={'pass' if not cp else 'FAIL'}  agree={'yes ' if not ap else 'NO  '}  strong={'ok' if row['strong_ok'] else 'WRONG'}  "
              f"traps={','.join(v['traps']) or '-'}")

    def summarize(name):
        ok = cost = secs = esc = 0
        for r in rows:
            if name == "cheap_only":
                good, c, t, e = r["cheap_ok"], r["cheap"]["cost"], r["cheap"]["seconds"], False
            elif name == "strong_only":
                good, c, t, e = r["strong_ok"], r["strong"]["cost"], r["strong"]["seconds"], False
            elif name == "router_checks_agree":
                e = bool(r["cheap_problems"]) or bool(r["agree_problems"])
                good = r["strong_ok"] if e else r["cheap_ok"]
                c = r["cheap"]["cost"] + r["cheap_second"]["cost"] + (r["strong"]["cost"] if e else 0)
                t = r["cheap"]["seconds"] + r["cheap_second"]["seconds"] + (r["strong"]["seconds"] if e else 0)
            else:
                e = (r["cheap"]["data"].get("confidence") != "high") if name == "router_confidence" else bool(r["cheap_problems"])
                good = r["strong_ok"] if e else r["cheap_ok"]
                c = r["cheap"]["cost"] + (r["strong"]["cost"] if e else 0)
                t = r["cheap"]["seconds"] + (r["strong"]["seconds"] if e else 0)
            ok, cost, secs, esc = ok + good, cost + c, secs + t, esc + e
        n = len(rows)
        return ok, n, cost / n * 1000, secs / n, esc

    wrong_cheap = [r for r in rows if not r["cheap_ok"]]
    print("\n| Strategy | Correct | Cost per 1,000 invoices | Avg seconds | Sent to strong model |")
    print("| --- | --- | --- | --- | --- |")
    for name in router.STRATEGIES:
        ok, n, c, t, e = summarize(name)
        print(f"| {name} | {ok}/{n} | ${c:,.2f} | {t:.1f} | {e}/{n} |")
    print(f"\nCheap model wrong on {len(wrong_cheap)} invoices.")
    print(f"  ...it said 'high' confidence on {sum(r['cheap']['data'].get('confidence') == 'high' for r in wrong_cheap)} of them.")
    print(f"  ...code checks caught {sum(bool(r['cheap_problems']) for r in wrong_cheap)} of them.")
    pairing_caught = sum(1 for r in rows if not r["cheap_ok"] and not r["cheap_problems"] and bool(r["agree_problems"]))
    print(f"Pairing errors caught by second read: {pairing_caught}")
    print("\nBy photo quality (correct out of total):")
    print("| Quality | Haiku | Sonnet | Router (checks) | Escalated |")
    print("| --- | --- | --- | --- | --- |")
    for q in ("scan", "phone", "rough"):
        rs = [r for r in rows if r["quality"] == q]
        if not rs:
            continue
        rc = sum((r["strong_ok"] if r["cheap_problems"] else r["cheap_ok"]) for r in rs)
        print(f"| {q} | {sum(r['cheap_ok'] for r in rs)}/{len(rs)} | {sum(r['strong_ok'] for r in rs)}/{len(rs)} | "
              f"{rc}/{len(rs)} | {sum(bool(r['cheap_problems']) for r in rs)}/{len(rs)} |")
    silent = [r for r in rows if not r["cheap_ok"] and not r["cheap_problems"]]
    print(f"Cheap-model mistakes the checks MISSED: {len(silent)} {[r['id'] for r in silent]}")
    false_alarm = sum(bool(r["cheap_problems"]) and r["cheap_ok"] for r in rows)
    print(f"Checks failed on {false_alarm} invoices the cheap model actually got right (false alarms).")
    import pathlib
    pathlib.Path("results").mkdir(exist_ok=True)
    pathlib.Path("results/run.json").write_text(json.dumps(rows, indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
