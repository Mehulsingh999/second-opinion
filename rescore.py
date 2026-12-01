"""Rescore an existing run without paying the API again.

python rescore.py

Loads results/run.json (written by compare.py) and data/invoices.json, recomputes
cheap_ok, strong_ok, cheap_problems and (when a second read was saved) agree_problems
with the current is_correct()/checks()/agree(), saves run.json, and prints the
strategy table plus a breakdown of where the cheap model went wrong and whether the
checks or the second read caught it. No API calls.
"""
from __future__ import annotations

import json
import pathlib

import router

RUN = pathlib.Path("results/run.json")


def main():
    if not RUN.exists():
        raise SystemExit(f"{RUN} not found. Run `python compare.py` first to generate it.")
    rows = json.loads(RUN.read_text(encoding="utf-8"))
    truth_by_id = {v["id"]: v["truth"] for v in router.invoices()}
    has_second = bool(rows) and all("cheap_second" in r for r in rows)

    for r in rows:
        truth = truth_by_id[r["id"]]
        r["cheap_problems"] = router.checks(r["cheap"]["data"])
        r["cheap_ok"] = router.is_correct(r["cheap"]["data"], truth)
        r["strong_ok"] = router.is_correct(r["strong"]["data"], truth)
        if "cheap_second" in r:
            r["agree_problems"] = router.agree(r["cheap"]["data"], r["cheap_second"]["data"])

    RUN.write_text(json.dumps(rows, indent=2, default=str), encoding="utf-8")

    strategies = router.STRATEGIES if has_second else [s for s in router.STRATEGIES if s != "router_checks_agree"]

    def summarize(name):
        ok = cost = esc = 0
        for r in rows:
            if name == "cheap_only":
                good, c, e = r["cheap_ok"], r["cheap"]["cost"], False
            elif name == "strong_only":
                good, c, e = r["strong_ok"], r["strong"]["cost"], False
            elif name == "router_checks_agree":
                e = bool(r["cheap_problems"]) or bool(r["agree_problems"])
                good = r["strong_ok"] if e else r["cheap_ok"]
                c = r["cheap"]["cost"] + r["cheap_second"]["cost"] + (r["strong"]["cost"] if e else 0)
            else:
                e = (r["cheap"]["data"].get("confidence") != "high") if name == "router_confidence" else bool(r["cheap_problems"])
                good = r["strong_ok"] if e else r["cheap_ok"]
                c = r["cheap"]["cost"] + (r["strong"]["cost"] if e else 0)
            ok, cost, esc = ok + good, cost + c, esc + e
        n = len(rows)
        return ok, n, cost / n * 1000, esc

    print(f"Rescored {len(rows)} invoices with the current is_correct()/checks()/agree(). No API calls. Saved {RUN}.\n")
    print("| Strategy | Correct | Cost per 1,000 invoices | Sent to strong model |")
    print("| --- | --- | --- | --- |")
    for name in strategies:
        ok, n, c, e = summarize(name)
        print(f"| {name} | {ok}/{n} | ${c:,.2f} | {e}/{n} |")

    wrong_cheap = [r for r in rows if not r["cheap_ok"]]
    print(f"\nHaiku wrong on {len(wrong_cheap)}")
    print(f"  ...it said 'high' confidence on {sum(r['cheap']['data'].get('confidence') == 'high' for r in wrong_cheap)} of them.")
    print(f"  ...code checks caught {sum(bool(r['cheap_problems']) for r in wrong_cheap)} of them.")
    false_alarms = [r for r in rows if bool(r["cheap_problems"]) and r["cheap_ok"]]
    print(f"  ...false alarms (checks failed but Haiku was actually right): {len(false_alarms)} {[r['id'] for r in false_alarms]}")
    missed = [r for r in wrong_cheap if not r["cheap_problems"]]
    print(f"  ...IDs the checks MISSED: {[r['id'] for r in missed]}")
    if has_second:
        pairing_caught = sum(1 for r in rows if not r["cheap_ok"] and not r["cheap_problems"] and bool(r["agree_problems"]))
        print(f"  ...pairing errors caught by second read: {pairing_caught}")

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


if __name__ == "__main__":
    main()
