"""streamlit run app.py  — pick an invoice PHOTO, read it with the cheap model, let code decide whether to escalate."""
import html
import json
import pathlib

import streamlit as st

import ocr_check
import router

st.set_page_config(page_title="Photo Router", page_icon="📷", layout="centered")
INK, PAPER, CARD, LINE = "#1C1B19", "#F5F1E8", "#FBF8F2", "#D9D2C3"
GREEN, RED, GREY, GOLD = "#1F5C4A", "#B4442A", "#6B665C", "#B8912F"

st.html(f"""<style>
@import url('https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');
header[data-testid="stHeader"], footer, #MainMenu {{display:none!important}}
.stApp {{background:{PAPER}}}
.block-container {{max-width:1120px!important;padding-top:2.2rem!important}}
html, body, [class*="st-"] {{font-family:Inter,sans-serif}}
[data-testid="stIconMaterial"], .material-symbols-rounded, .material-icons, span[class*="material"] {{
  font-family: "Material Symbols Rounded", "Material Icons" !important;
}}
.kicker {{font:500 11px 'JetBrains Mono',monospace;letter-spacing:.22em;color:{GREY};text-transform:uppercase}}
.title {{font:400 66px/1 'Instrument Serif',serif;color:{INK};margin:10px 0 6px}}
.lede {{font:italic 400 21px/1.35 'Instrument Serif',serif;color:#4a463f;max-width:780px}}
.rule {{height:1px;background:{LINE};margin:26px 0}}
.paper {{background:#fff;border:1px solid {LINE};border-radius:14px;padding:20px 24px;font:500 13px/1.55 'JetBrains Mono',monospace;
        color:{INK};white-space:pre;overflow-x:auto}}
.tag {{display:inline-block;font:600 10.5px 'JetBrains Mono',monospace;letter-spacing:.12em;text-transform:uppercase;
       padding:5px 10px;border-radius:999px;margin:0 6px 10px 0;background:#ECE6D9;color:{GREY}}}
.step {{background:{CARD};border:1px solid {LINE};border-radius:14px;padding:18px 20px;height:100%}}
.step.good {{border:1.5px solid {GREEN}}} .step.bad {{border:1.5px solid {RED}}}
.sname {{font:600 11px 'JetBrains Mono',monospace;letter-spacing:.16em;text-transform:uppercase;color:{GREY}}}
.verdict {{font:400 32px/1.05 'Instrument Serif',serif;margin:10px 0 12px}}
.row {{font:500 12.5px/1.7 'JetBrains Mono',monospace;color:{INK};border-top:1px solid {LINE};padding:8px 0}}
.row .k {{color:{GREY}}}
.prob {{font:500 12px/1.5 'JetBrains Mono',monospace;color:{RED};padding:3px 0}}
.okline {{font:500 12px 'JetBrains Mono',monospace;color:{GREEN};padding:3px 0}}
.board {{width:100%;border-collapse:collapse;font:500 13px 'JetBrains Mono',monospace;background:{CARD};border:1px solid {LINE}}}
.board th {{text-align:left;font-size:10.5px;letter-spacing:.14em;text-transform:uppercase;color:{GREY};padding:12px 14px;
            border-bottom:1px solid {LINE};font-weight:600}}
.board td {{padding:13px 14px;border-bottom:1px solid {LINE};color:{INK}}}
.big {{font:400 28px 'Instrument Serif',serif}}
.foot {{font:500 11px 'JetBrains Mono',monospace;letter-spacing:.14em;color:{GREY};text-align:center;margin:40px 0 10px;text-transform:uppercase}}
div.stButton > button {{background:{INK};color:{PAPER};border:none;border-radius:999px;padding:.55rem 1.6rem;
        font:600 12px 'JetBrains Mono',monospace;letter-spacing:.16em;text-transform:uppercase}}
div.stButton > button:hover {{background:#000;color:#fff}}
</style>""")

st.html(f"""<div class="kicker">Build 10 · Vision routing</div><div class="title">Photo Router</div>
<div class="lede">Real bills arrive as phone photos: tilted, blurry, smudged. A cheap model reads first.
Plain code decides when it got something wrong, and only then pays for the strong one.</div><div class="rule"></div>""")

inv = router.invoices()
always_strong = st.sidebar.checkbox("Always use the strong model (testing)",
                                     help="Also run Sonnet even when nothing failed, to see how it reads this photo.")
source = st.radio("Source", ["Sample photos", "Upload your own"], horizontal=True)

v = None
if source == "Sample photos":
    i = st.selectbox("Supplier invoice", range(len(inv)), key="inv",
                     format_func=lambda k: f"{inv[k]['id']} · {inv[k]['quality'].upper()} photo · {inv[k]['supplier']}")
    v = inv[i]
    tags = f'<span class="tag" style="background:#1C1B19;color:#F5F1E8">{v["quality"]} photo</span>' + "".join(
        f'<span class="tag">{html.escape(t.replace("_", " "))}</span>' for t in v["traps"])
    st.html(tags)
    st.image(str(router.ROOT / v["photo"]), caption="What the model sees", width="stretch")
else:
    up = st.file_uploader("Upload an invoice photo", type=["jpg", "jpeg", "png", "webp"])
    if up is not None:
        try:
            jpeg_bytes, media_type = router.prepare_upload(up.getvalue(), up.name)
            v = {"id": f"upload:{up.file_id}", "quality": "upload", "traps": [], "supplier": up.name,
                 "image_bytes": jpeg_bytes, "media_type": media_type}
            st.html('<span class="tag" style="background:#1C1B19;color:#F5F1E8">uploaded photo</span>')
            st.image(jpeg_bytes, caption="What the model sees", width="stretch")
        except Exception as e:
            st.error(f"Couldn't open that image: {type(e).__name__}: {e}")

if v is not None and st.button("Read this photo"):
    with st.spinner("Cheap model reading the photo..."):
        try:
            c = router.get_client()
            cheap = router.extract(c, router.CHEAP, v)
            probs = router.checks(cheap["data"])
            raw_bytes = v["image_bytes"] if "image_bytes" in v else (router.ROOT / v["photo"]).read_bytes()
            ocr_text_rows = ocr_check.ocr_rows(raw_bytes)
            ocr_checked = bool(ocr_text_rows)
            ocr_problems = ocr_check.pairing_problems(cheap["data"], ocr_text_rows) if ocr_checked else []
            escalate = bool(probs) or (ocr_checked and bool(ocr_problems))
            strong = router.extract(c, router.STRONG, v) if (escalate or always_strong) else None
            st.session_state["res"] = (v["id"], cheap, probs, ocr_checked, ocr_problems, escalate, strong)
        except Exception as e:
            st.error(f"{type(e).__name__}: {e}")
            st.info("Run  python diagnose.py  in the terminal. If it's a model name, set CHEAP_MODEL in .env.")
            st.stop()


def fmt(x):
    return f"{x:,.2f}" if isinstance(x, (int, float)) else html.escape(str(x))


def card(title, ex, ok, extra=""):
    d = ex["data"]
    if ok is None:
        word, color, cls = "Read.", INK, ""
    else:
        word, color, cls = ("Correct.", GREEN, "good") if ok else ("Wrong.", RED, "bad")
    rows = "".join(f'<div class="row"><span class="k">{k}</span> {fmt(d.get(k))}</div>'
                   for k in ("subtotal", "tax", "total", "confidence"))
    return (f'<div class="step {cls}"><div class="sname">{title}</div><div class="verdict" style="color:{color}">{word}</div>'
            f'{rows}<div class="row"><span class="k">lines</span> {len(d.get("lines") or [])} · '
            f'<span class="k">cost/1k</span> ${ex["cost"] * 1000:,.2f}</div>{extra}</div>')


def line_items_table(ex):
    rows = "".join(
        f'<tr><td>{html.escape(str(l.get("description", "")))}</td><td>{fmt(l.get("qty"))}</td>'
        f'<td>{fmt(l.get("unit_price"))}</td><td>{fmt(l.get("line_total"))}</td></tr>'
        for l in (ex["data"].get("lines") or []))
    return f'<table class="board"><tr><th>Description</th><th>Qty</th><th>Unit</th><th>Line total</th></tr>{rows}</table>'


saved = st.session_state.get("res")
if v is not None and saved and saved[0] == v["id"]:
    _, cheap, probs, ocr_checked, ocr_problems, escalate, strong = saved
    truth = v.get("truth")
    st.html('<div class="rule"></div>')
    c1, c2, c2b, c3 = st.columns(4, gap="small")
    cheap_ok = router.is_correct(cheap["data"], truth) if truth else None
    c1.html(card(f"01 · {router.CHEAP}", cheap, cheap_ok))

    reasons = [r for r, on in (("checks failed", bool(probs)), ("OCR mismatch", ocr_checked and bool(ocr_problems))) if on]
    why = f' <span style="font-size:12px;color:{GREY}">({" · ".join(reasons)})</span>' if reasons else ""
    checks_html = "".join(f'<div class="prob">✕ {html.escape(p)}</div>' for p in probs) or \
        '<div class="okline">✓ every line = qty × price</div><div class="okline">✓ lines add up to subtotal</div>' \
        '<div class="okline">✓ subtotal + tax = total</div>'
    word, color, cls = ("Escalate.", RED, "bad") if escalate else ("Accept.", GREEN, "good")
    c2.html(f'<div class="step {cls}"><div class="sname">02 · Code checks</div><div class="verdict" style="color:{color}">{word}{why}</div>'
            f'{checks_html}<div class="row"><span class="k">cost</span> $0.00 · no model</div></div>')

    if not ocr_checked:
        c2b.html(f'<div class="step"><div class="sname">02b · OCR row check</div>'
                 f'<div class="verdict" style="color:{GREY}">Not available.</div>'
                 f'<div class="row">OCR returned no text for this photo (not installed, or unreadable). '
                 f'Falling back to code checks only.</div></div>')
    else:
        ocr_html = "".join(f'<div class="prob">✕ {html.escape(p)}</div>' for p in ocr_problems) or \
            '<div class="okline">✓ every price is printed next to its own item</div>'
        word2, color2, cls2 = ("Mismatch.", RED, "bad") if ocr_problems else ("Rows match.", GREEN, "good")
        c2b.html(f'<div class="step {cls2}"><div class="sname">02b · OCR row check</div>'
                 f'<div class="verdict" style="color:{color2}">{word2}</div>{ocr_html}'
                 f'<div class="row">independent of the model · no Claude call</div></div>')

    if strong:
        strong_ok = router.is_correct(strong["data"], truth) if truth else None
        forced = '<div class="row" style="color:' + GOLD + '">forced by the testing toggle</div>' if not escalate else ""
        c3.html(card(f"03 · {router.STRONG}", strong, strong_ok, forced))
    else:
        c3.html(f'<div class="step"><div class="sname">03 · Strong model</div><div class="verdict" style="color:{GREY}">Not needed.</div>'
                f'<div class="row">Checks and the OCR row check passed, so the cheap answer is used. '
                f'Saved the strong model call.</div></div>')

    final_ex, final_name = (strong, router.STRONG) if strong else (cheap, router.CHEAP)
    st.html(f'<div class="rule"></div><div class="kicker" style="margin-bottom:12px">Final line items · {final_name}</div>'
            f'{line_items_table(final_ex)}')

run = pathlib.Path("results/run.json")
if run.exists():
    rows = json.loads(run.read_text(encoding="utf-8"))
    n = len(rows)
    has_second = n > 0 and all("cheap_second" in r for r in rows)
    # router_checks_ocr has no historical data in run.json (compare.py doesn't run OCR), so it's left
    # out of this table rather than silently aliased to router_checks's numbers.
    strategies = [s for s in router.STRATEGIES if s != "router_checks_ocr"]
    if not has_second:
        strategies = [s for s in strategies if s != "router_checks_agree"]

    def stat(name):
        ok = cost = esc = 0
        for r in rows:
            if name == "cheap_only":
                g, c, e = r["cheap_ok"], r["cheap"]["cost"], 0
            elif name == "strong_only":
                g, c, e = r["strong_ok"], r["strong"]["cost"], 0
            elif name == "router_checks_agree":
                e = bool(r["cheap_problems"]) or bool(r["agree_problems"])
                g = r["strong_ok"] if e else r["cheap_ok"]
                c = r["cheap"]["cost"] + r["cheap_second"]["cost"] + (r["strong"]["cost"] if e else 0)
            else:
                e = (r["cheap"]["data"].get("confidence") != "high") if name == "router_confidence" else bool(r["cheap_problems"])
                g, c = (r["strong_ok"] if e else r["cheap_ok"]), r["cheap"]["cost"] + (r["strong"]["cost"] if e else 0)
            ok, cost, esc = ok + g, cost + c, esc + e
        return ok, cost / n * 1000, esc
    labels = {"cheap_only": "Cheap model only", "strong_only": "Strong model only",
              "router_confidence": "Router · model's confidence", "router_checks": "Router · code checks",
              "router_checks_agree": "Router · same-model second read (not independent)"}
    body = ""
    for name in strategies:
        ok, c, e = stat(name)
        body += (f'<tr><td>{labels[name]}</td><td><span class="big">{ok}/{n}</span></td><td>${c:,.2f}</td>'
                 f'<td>{e}/{n}</td></tr>')
    st.html(f'<div class="rule"></div><div class="kicker" style="margin-bottom:12px">Full run · {n} invoices</div>'
            f'<table class="board"><tr><th>Strategy</th><th>Correct</th><th>Cost per 1,000 invoices</th>'
            f'<th>Sent to strong model</th></tr>{body}</table>')

st.html('<div class="foot">Python · Claude Haiku + Sonnet vision · structured outputs · Streamlit</div>')
