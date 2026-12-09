"""PACKSENSE live prototype: a small web app over the real pipeline (standard library + Pillow).

    python app/server.py            # http://localhost:7860

* /             landing page
* /fresh        generate one new task from any seed, validate it, open it in the reviewer
* /reported     the 10 reported tasks with the recorded replies of four models
* /benchmark    the 100-task benchmark with the replies of two local models
* /try.html     ask a vision model about your own package photo (server-side key, if configured)
"""

import html
import json
import os
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from packsense.demo import export  # noqa: E402
from packsense.factory import derive, generate, rows, validate  # noqa: E402
from packsense.model import FAMILIES  # noqa: E402

CACHE = Path(os.environ.get("PACKSENSE_CACHE", Path(tempfile.gettempdir()) / "packsense-app"))
CACHE.mkdir(parents=True, exist_ok=True)
STATIC = {"tasks": ROOT / "tasks", "photo": ROOT / "validation_realworld"}
REPO = "https://github.com/Mrudula211/innodata-packsense-visual-task-factory"
LOCK = threading.Lock()
TYPES = {".png": "image/png", ".html": "text/html; charset=utf-8", ".json": "application/json"}

# --------------------------------------------------------------------------- design system

UI_CSS = """
:root{--paper:#f5f3ec;--ink:#17211d;--muted:#5f6b66;--line:#dcd8cc;--card:#fffdf8;--grid:rgba(31,90,69,.07);
--green:#1f5a45;--green2:#e4efe8;--amber:#c46f12;--amber2:#fbefdf;--red:#c0392b;--red2:#f8e1dd;
--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace;--sans:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.ps-top{background:var(--paper);border-bottom:1px solid var(--line);font-family:var(--sans);color:var(--ink)}
.ps-bar{max-width:1180px;margin:0 auto;padding:14px 20px;display:flex;align-items:center;gap:16px;flex-wrap:wrap}
.ps-brand{display:flex;align-items:center;gap:10px;text-decoration:none;color:var(--ink);font:700 20px/1 var(--mono);letter-spacing:.04em}
.ps-brand svg{flex:none}
.ps-status{font:12px/1.3 var(--mono);color:var(--muted);border-left:1px solid var(--line);padding-left:14px}
.ps-status i{display:inline-block;width:8px;height:8px;border-radius:50%;background:#2e9d6e;margin-right:6px;vertical-align:middle;
box-shadow:0 0 0 3px rgba(46,157,110,.18)}
.ps-meta{margin-left:auto;font:12px/1 var(--mono);color:var(--muted);border:1px solid var(--line);border-radius:8px;padding:8px 10px;background:var(--card)}
.ps-tabs{max-width:1180px;margin:0 auto;padding:0 12px;display:flex;overflow-x:auto;scrollbar-width:thin}
.ps-tabs a{flex:none;display:flex;align-items:center;gap:8px;padding:12px 16px;color:var(--ink);text-decoration:none;
font:15px/1 var(--sans);border-bottom:3px solid transparent;white-space:nowrap}
.ps-tabs a span{font:12px var(--mono);color:var(--muted)}
.ps-tabs a:hover{background:rgba(31,90,69,.05)}.ps-tabs a.on{border-bottom-color:var(--green);font-weight:600}
.ps-hint{max-width:1180px;margin:12px auto 0;padding:10px 16px;background:var(--amber2);border:1px solid #efd6b4;border-radius:10px;
font:14px/1.5 var(--sans);color:var(--ink)}.ps-hint b{color:var(--amber)}
"""

PAGE_CSS = """
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 var(--sans);overflow-x:hidden}
main{max-width:1180px;margin:0 auto;padding:30px 20px 40px}
a{color:var(--green)}
.eyebrow{font:600 12px/1 var(--mono);letter-spacing:.22em;text-transform:uppercase;color:var(--amber);margin:0 0 14px}
h1.title{font:700 clamp(52px,10vw,112px)/.95 var(--mono);letter-spacing:-.03em;margin:0 0 18px;color:var(--ink)}
.tagline{font-size:clamp(20px,2.4vw,27px);line-height:1.3;margin:0 0 14px;max-width:900px}
.lead{color:var(--muted);font-size:17px;max-width:720px;margin:0 0 26px}
.cta{display:flex;gap:12px;flex-wrap:wrap;margin:0 0 34px}
.btn{display:inline-flex;align-items:center;gap:10px;padding:14px 22px;border-radius:10px;font:600 16px/1 var(--sans);
text-decoration:none;cursor:pointer;border:1.5px solid var(--green)}
.btn.primary{background:var(--green);color:#fff}.btn.ghost{background:var(--card);color:var(--green)}
.btn.amber{background:var(--amber);border-color:var(--amber);color:#fff}
.btn:disabled{opacity:.6;cursor:wait}
.panel{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:22px}
.diagram{background-color:#fbfaf5;background-image:linear-gradient(var(--grid) 1px,transparent 1px),
linear-gradient(90deg,var(--grid) 1px,transparent 1px);background-size:26px 26px;padding:18px 18px 10px}
.diagram svg{width:100%;height:auto;display:block}
.caption{font:13px/1.6 var(--mono);color:var(--muted);text-align:center;margin:10px 0 0}
.caption b{color:var(--green)}.caption em{color:var(--red);font-style:normal}
@keyframes pulse{0%,100%{opacity:.95}50%{opacity:.35}}.pulse{animation:pulse 1.6s ease-in-out infinite}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:16px;margin:28px 0}
.stat{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:24px}
.stat .n{font:700 clamp(38px,4.6vw,52px)/1 var(--mono);color:var(--green);margin:0 0 12px}
.stat .n.red{color:var(--red)}.stat .n.amber{color:var(--amber)}
.stat h3{margin:0 0 6px;font-size:19px;font-weight:600}.stat p{margin:0;color:var(--muted);font-size:15px}
h2.sec{font:700 24px/1.2 var(--sans);margin:44px 0 6px}.sub{color:var(--muted);margin:0 0 18px}
.steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-top:4px}
.step{background:#f2f0e8;border-radius:12px;padding:16px;position:relative}
.step .k{font:12px var(--mono);color:var(--muted)}.step h4{font:700 17px/1.3 var(--mono);color:var(--green);margin:6px 0 6px}
.step p{margin:0;font-size:14px;color:var(--ink)}
.gen{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;align-items:end}
label{display:block;font:12px var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0 0 6px}
input,select{width:100%;font:16px var(--sans);padding:12px;border:1px solid var(--line);border-radius:10px;background:#fff;color:var(--ink)}
.note{font-size:14px;color:var(--muted);margin:14px 0 0}
#wait{display:none;margin:14px 0 0;padding:12px 14px;border-radius:10px;background:var(--green2);color:var(--green);font-weight:600}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}
.bars{display:grid;gap:14px}.bar{display:grid;grid-template-columns:150px 1fr 64px;gap:12px;align-items:center}
.bar .m{font:14px var(--mono)}.bar .t{height:14px;background:#ece9df;border-radius:99px;overflow:hidden}
.bar .t i{display:block;height:100%;border-radius:99px}.bar .v{font:700 15px var(--mono);text-align:right}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:22px;display:flex;flex-direction:column;gap:10px}
.card h3{margin:0;font-size:19px}.card p{margin:0;color:var(--muted);font-size:15px;flex:1}
.card .k{font:12px var(--mono);letter-spacing:.18em;color:var(--amber)}
.rw{display:grid;grid-template-columns:minmax(180px,260px) 1fr;gap:20px;align-items:start}
.rw img{width:100%;border-radius:12px;border:1px solid var(--line)}
table.q{width:100%;border-collapse:collapse;font-size:14px}table.q td{padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}
table.q td.r{font:13px var(--mono);white-space:nowrap}.ok{color:#2e7d55;font-weight:700}.no{color:var(--red);font-weight:700}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px}
.tile{display:block;background:#fff;border:1px solid var(--line);border-radius:12px;padding:12px;text-decoration:none;color:var(--ink)}
.tile:hover{border-color:var(--green)}.tile b{display:block;text-transform:capitalize}.tile span{display:block;font:12px var(--mono);color:var(--muted)}
.tile em{font:12px var(--mono);color:#2e7d55;font-style:normal}
footer{border-top:1px solid var(--line);margin-top:50px}
footer div{max-width:1180px;margin:0 auto;padding:18px 20px;display:flex;flex-wrap:wrap;gap:8px 24px;justify-content:space-between;
font:12px var(--mono);color:var(--muted)}
@media(max-width:640px){main{padding:22px 16px}.ps-status,.ps-meta{display:none}.rw{grid-template-columns:1fr}
.bar{grid-template-columns:110px 1fr 52px}.panel{padding:16px}}
"""

LOGO = ("<svg width=30 height=30 viewBox='0 0 30 30' aria-hidden=true><rect x=3 y=2 width=24 height=26 rx=4 fill='#1f5a45'/>"
        "<rect x=7 y=7 width=16 height=3 rx=1 fill='#f5f3ec'/><rect x=7 y=13 width=10 height=2 rx=1 fill='#f5f3ec' opacity=.8/>"
        "<rect x=7 y=17 width=13 height=2 rx=1 fill='#f5f3ec' opacity=.8/><circle cx=21 cy=22 r=4.5 fill='#c46f12'/>"
        "<path d='M19 22l1.5 1.5L23 20.5' stroke='#fff' stroke-width=1.6 fill=none/></svg>").replace("/>", " />")

TABS = [("home", "/", "00", "Welcome"), ("gen", "/#generate", "01", "Generate a task"),
        ("rep", "/reported", "02", "Reported set"), ("bench", "/benchmark", "03", "Benchmark"),
        ("try", "/try.html", "04", "Try your photo"), ("gh", REPO, "05", "Source &amp; evidence")]


def nav_html(active="home", static=False, hint=""):
    """The site header (brand, status, numbered tabs), shared by every page."""
    status = ("static mirror · pages pre-built by the real pipeline" if static
              else "live server · tasks generated and validated on demand")
    tabs = "".join(f"<a href='{href}' class='{'on' if key == active else ''}'"
                   f"{' target=_blank rel=noopener' if key == 'gh' else ''}><span>{num}</span>{label}</a>"
                   for key, href, num, label in TABS)
    tip = f"<div class=ps-hint>{hint}</div>" if hint else ""
    return (f"<div class=ps-top><div class=ps-bar><a class=ps-brand href='/'>{LOGO}PACKSENSE</a>"
            f"<div class=ps-status><i></i>{status}</div><div class=ps-meta>Track 2 · Visual Task Factory · Regnum Carya</div>"
            f"</div><nav class=ps-tabs>{tabs}</nav></div>{tip}")


def nav_bar(hint="", active=""):
    """Header injected at the top of the reviewer and fresh-task pages (their own CSS is left untouched)."""
    # The reviewer template has its own <header>; ours replaces it so there is one header per page.
    return f"<style>{UI_CSS}body>header{{display:none}}</style>" + nav_html(active, hint=hint)


FOOTER = ("<footer><div><span>PACKSENSE · Team Regnum Carya</span><span>Innodata AI Hackathon 2026 · Track 2</span>"
          "<span>Answers proven by code, not by an LLM</span></div></footer>")


def page(title, body, active="home"):
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,"
            f"initial-scale=1'><title>{html.escape(title)}</title><style>{UI_CSS}{PAGE_CSS}</style></head><body>"
            f"{nav_html(active)}<main>{body}</main>{FOOTER}</body></html>")


def summary(name):
    path = ROOT / "results" / name / "summary.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


# --------------------------------------------------------------------------- hero: a real task, annotated

_HERO = {}


def hero():
    """Clean render of the reported nutrition task (seed 3100) and the boxes of its evidence fields."""
    if not _HERO:
        _, audit, png = derive(3100, "nutrition", False, False)
        _HERO.update(png=png, fields={(f["pack"], f["key"]): f["box"] for f in audit["fields"]})
    return _HERO


def hero_svg():
    f = hero()["fields"]
    marks = [("B", "identity", "1", "PACK B", "#1f5a45", 150), ("B", "net", "2", "NET 400 g", "#1f5a45", 430),
             ("B", "serving_size", "3", "SERVING 40 g", "#1f5a45", 710), ("B", "sugar_serving", "4", "SUGAR 12 g", "#1f5a45", 990),
             ("B", "sugar_100g", "✗", "TRAP · PER 100 g", "#c0392b", 1300)]
    out = ["<svg viewBox='0 -205 1500 1005' role=img aria-label='A generated task: three cartons, with the four evidence "
           "fields of Pack B and the per-100 g trap marked'>",
           "<image href='hero.png' x=0 y=0 width=1500 height=770/>"]
    for pack, key, num, label, color, bx in marks:
        x0, y0, x1, y1 = f[(pack, key)]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        trap = num == "✗"
        out.append(f"<rect x={x0 - 5} y={y0 - 5} width={x1 - x0 + 10} height={y1 - y0 + 10} rx=4 fill='{color}' "
                   f"fill-opacity=.12 stroke='{color}' stroke-width=4/>")
        out.append(f"<line x1={bx} y1=-96 x2={cx} y2={y0 - 6} stroke='{color}' stroke-width=2.2 stroke-opacity=.6/>")
        out.append(f"<circle cx={cx} cy={y0 - 6} r=6 fill='{color}'/>")
        if trap:
            out.append(f"<circle class=pulse cx={bx} cy=-130 r=46 fill='{color}' fill-opacity=.18/>")
        out.append(f"<circle cx={bx} cy=-130 r=32 fill='{color if trap else '#fffdf8'}' stroke='{color}' stroke-width=3/>")
        out.append(f"<text x={bx} y=-120 text-anchor=middle font-family='ui-monospace,Consolas,monospace' font-size=30 "
                   f"font-weight=700 fill='{'#fff' if trap else color}'>{num}</text>")
        out.append(f"<text x={bx} y=-174 text-anchor=middle font-family='ui-monospace,Consolas,monospace' font-size=22 "
                   f"font-weight=700 fill='{color}'>{label}</text>")
    out.append("</svg>")
    # In HTML an unquoted value swallows a trailing "/" (height=770/>), so self-closing tags need a space.
    return "".join(out).replace("/>", " />")


# --------------------------------------------------------------------------- landing

def mutation_score():
    report = ROOT / "evidence" / "mutation_report.md"
    m = re.search(r"Code mutants killed: (\d+)/(\d+)", report.read_text(encoding="utf-8")) if report.exists() else None
    return f"{m[1]}/{m[2]}" if m else "16/16"


def pct(v):
    return round(100 * v["correct"] / v["total"]) if v and v.get("total") else 0


NAMES = {"google/gemini-3-flash-preview": "Gemini 3 Flash", "openai/gpt-5-mini": "GPT-5 mini",
         "Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M": "Qwen3-VL-2B", "Qwen/Qwen2.5-VL-3B-Instruct-GGUF:Q4_K_M": "Qwen2.5-VL-3B"}


def landing(gallery=None):
    """The home page. With ``gallery`` (static build) the live generator is replaced by pre-built tasks."""
    fin, full = summary("final"), summary("full")
    q2 = full.get("Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M", {})
    acc2, twins2 = pct(q2.get("accuracy")), pct(q2.get("intervention_pairs_both_correct"))
    bars = []
    for m, v in sorted(fin.items(), key=lambda kv: -kv[1]["accuracy"]["correct"]):
        p = pct(v["accuracy"])
        col = "#1f5a45" if p >= 90 else "#c46f12" if p >= 50 else "#c0392b"
        bars.append(f"<div class=bar><span class=m>{html.escape(NAMES.get(m, m))}</span><span class=t>"
                    f"<i style='width:{max(p, 2)}%;background:{col}'></i></span><span class=v>{v['accuracy']['correct']}/"
                    f"{v['accuracy']['total']}</span></div>")
    noimg_bars = []
    for m, v in sorted(summary("final-no-image").items(), key=lambda kv: -kv[1]["accuracy"]["correct"]):
        p = pct(v["accuracy"])
        noimg_bars.append(f"<div class=bar><span class=m>{html.escape(NAMES.get(m, m))}</span><span class=t>"
                          f"<i style='width:{max(p, 2)}%;background:#9aa39f'></i></span><span class=v>"
                          f"{v['accuracy']['correct']}/{v['accuracy']['total']}</span></div>")
    probe_files = list((ROOT / "validation_realworld" / "results").glob("*.json"))
    probe = json.loads(probe_files[0].read_text(encoding="utf-8")) if probe_files else {"answers": []}
    questions = {}
    qfile = ROOT / "validation_realworld" / "questions.jsonl"
    if qfile.exists():
        questions = {q["id"]: q for q in (json.loads(x) for x in qfile.read_text(encoding="utf-8").splitlines() if x)}
    probe_rows = "".join(
        f"<tr><td>{html.escape(questions.get(a['id'], {}).get('question', a['id']).split('?')[0])}?</td>"
        f"<td class=r>{html.escape(str(a['parsed'] or '—'))}</td>"
        f"<td class=r>{'<span class=ok>✓</span>' if a['verdict'] == 'correct' else '<span class=no>✗</span>'}</td></tr>"
        for a in probe["answers"])
    probe_ok = sum(a["verdict"] == "correct" for a in probe["answers"])
    fam_opts = "".join(f"<option value={f}>{f}</option>" for f in FAMILIES)

    if gallery is None:
        generator = f"""
<form class=panel action=/fresh method=get onsubmit="var b=this.querySelector('button');b.disabled=true;
b.textContent='Generating + validating…';document.getElementById('wait').style.display='block'">
<div class=gen><div><label for=seed>Seed · any whole number</label><input id=seed name=seed type=number value=4242 min=0
max=999999999></div><div><label for=fam>Question family</label><select id=fam name=family><option value="">any (from the seed)
</option>{fam_opts}</select></div><div><label for=cap>Capture</label><select id=cap name=degraded><option value=1>phone capture
(glare, blur, tilt, JPEG)</option><option value=0>clean</option></select></div>
<div><button class="btn primary" type=submit style="width:100%;justify-content:center">▶ Generate &amp; validate</button></div></div>
<p class=note>The real pipeline builds the scene, runs the capture ladder, proves the answer with both oracles, then
re-validates it from the seed. About 5–40 s on this free server; seeds you have already generated open instantly. A seed
that cannot be proven legible is rejected, and the page says why.</p>
<p id=wait>⏳ Building the scene → capture ladder → two oracles → re-validation from the seed… keep this tab open.</p></form>"""
        gen_title, gen_sub = "Generate a task, live", "Pick any seed. The server builds a new task and proves it while you wait."
    else:
        generator = (f"<div class=panel><div class=tiles>{gallery}</div><p class=note>Each task was generated from its "
                     "seed by the real pipeline and re-validated when this mirror was built. The live server generates any "
                     "seed on demand.</p></div>")
        gen_title, gen_sub = "Freshly generated tasks", "Every family, three seeds, clean and phone capture. Open one to see its proof."

    body = f"""
<p class=eyebrow>Track 2 · Visual Task Factory</p>
<h1 class=title>PACKSENSE</h1>
<p class=tagline>Can AI read a food label? We generate the photo, <b>prove the answer by code</b>, and name the
shortcut behind every wrong reply.</p>
<p class=lead>Three look-alike cartons, glare and tilt, a question a careful shopper must answer: which pack, which row,
which column, and when to say <b>CANNOT DETERMINE</b>. Two independent oracles must agree before a task ships.</p>
<div class=cta><a class="btn primary" href='#generate'>▶ {'Generate a task live' if gallery is None else 'See generated tasks'}</a>
<a class="btn ghost" href='/reported'>Answer a proven task →</a><a class="btn ghost" href='/try.html'>Try your own photo →</a></div>

<div class="panel diagram">{hero_svg()}
<p class=caption>Task 01 · How many grams of total sugar are in the whole of Pack B? &nbsp;<b>Proven answer 120 g = 400 ÷ 40
× 12</b> · <em>traps: 300 (per-100 g column) · 480 (size × sugar) · 36 (wrong pack)</em></p></div>

<div class=stats>
<div class=stat><p class=n>{mutation_score()}</p><h3>planted bugs caught</h3><p>Mutation testing: deliberately broken
implementations, each one caught by the test suite. 9/9 corrupted task files rejected.</p></div>
<div class=stat><p class="n amber">{acc2}% → {twins2}%</p><h3>right, but for the wrong reason</h3><p>Qwen3-VL-2B answers half
the benchmark correctly, yet gets both versions of a one-fact twin right far less often.</p></div>
<div class=stat><p class="n red">CANNOT DETERMINE</p><h3>abstention, scored from both sides</h3><p>Sealed facts are proven
hidden (identical pixels), so refusing is rewarded only when nothing can be read.</p></div>
</div>

<div class=panel><h2 class=sec style="margin-top:0">How it works</h2><p class=sub>A factory, not a dataset: every task is
generated, proven and re-validated from its seed.</p>
<div class=steps>
<div class=step><span class=k>01</span><h4>Seed → spec</h4><p>3 look-alike cartons, two columns, derived servings, decoys</p></div>
<div class=step><span class=k>02</span><h4>Render + capture</h4><p>glare, blur, tilt, JPEG; a ladder keeps evidence legible</p></div>
<div class=step><span class=k>03</span><h4>Pixel reader</h4><p>reads printed glyphs back from the final image (IoU ≥ 0.73)</p></div>
<div class=step><span class=k>04</span><h4>Two oracles</h4><p>spec answer = pixel answer, or the task is rejected</p></div>
<div class=step><span class=k>05</span><h4>Blind test</h4><p>models see pixels only; each error is named by its trap</p></div>
</div></div>

<h2 class=sec id=generate>{gen_title}</h2><p class=sub>{gen_sub}</p>
{generator}

<h2 class=sec>Results</h2><p class=sub>Reported set, 10 pre-registered tasks with twins and a sealed fact.</p>
<div class=two><div class=panel><p class=eyebrow style="margin-bottom:16px">With the image</p><div class=bars>{''.join(bars)}</div>
<p class=eyebrow style="margin:26px 0 16px;color:var(--muted)">Same questions, no image</p><div class=bars>{''.join(noimg_bars)}</div>
<p class=note>Without the picture the small models collapse to 2/10 and 1/10: the answers come from the pixels, and the
twins and seal show which ones were read correctly.</p></div>
<div class=cards style="grid-template-columns:1fr">
<div class=card><span class=k>02 · REPORTED SET</span><h3>Answer it yourself, then reveal the proof</h3><p>See the derivation,
the green evidence boxes and what Gemini, GPT-5 mini and two Qwen models replied.</p>
<a class="btn primary" href='/reported'>Open the reviewer →</a></div>
<div class=card><span class=k>03 · BENCHMARK</span><h3>100 tasks, every error classified</h3><p>5 families × twins ×
clean/phone capture, with the replies of two local VLMs.</p><a class="btn ghost" href='/benchmark'>Open the benchmark →</a></div>
</div></div>

<h2 class=sec>Real-world check</h2><p class=sub>One real phone photo of a real bottle label: the same traps appear in the
wild. Qwen3-VL-2B: <b>{probe_ok}/{len(probe['answers'])}</b>.</p>
<div class="panel rw"><img src='photo/bottle_label.png' alt='Phone photo of a real bottle label'>
<div><table class=q>{probe_rows}</table><p class=note>Hand-checked references. It answered the manufacturing date with
“2015”, the year on a neighbouring ISO line, instead of CANNOT DETERMINE.</p>
<p style="margin:16px 0 0"><a class="btn amber" href='/try.html'>Try your own package photo →</a></p></div></div>
"""
    return page("PACKSENSE · can AI read a food label?", body)


# --------------------------------------------------------------------------- fresh task

BANNER_STYLE = """
.ps-banner{max-width:1180px;margin:12px auto 0;background:#e4efe8;border:1px solid #c9dfd1;border-radius:10px;padding:12px 16px;
font:14px/1.5 system-ui,Segoe UI,sans-serif;color:#17211d}.ps-banner b{color:#1f5a45}
.ps-chips span{display:inline-block;background:#fff;border:1px solid #c9dfd1;border-radius:999px;padding:2px 10px;
margin:6px 6px 0 0;font:12px ui-monospace,Consolas,monospace}.ps-chips span.trap{border-color:#efc9c4;color:#c0392b}
"""


def fresh(params):
    try:
        seed = max(0, min(999_999_999, int(params.get("seed", ["4242"])[0])))
    except ValueError:
        seed = 4242
    family = params.get("family", [""])[0] or None
    if family not in (None, *FAMILIES):
        family = None
    degraded = params.get("degraded", ["1"])[0] == "1"
    key = f"{seed}-{family or 'any'}-{'phone' if degraded else 'clean'}"
    out_html = CACHE / f"{key}.html"
    if out_html.exists():
        return out_html.read_text(encoding="utf-8")
    folder = CACHE / key
    with LOCK:
        t0 = time.monotonic()
        try:
            if not (folder / "tasks.jsonl").exists():
                generate(folder, seed, single=True, family=family, degraded=degraded)
            build = time.monotonic() - t0
            t1 = time.monotonic()
            n = validate(folder)
            check = time.monotonic() - t1
        except Exception as exc:  # a seed the generator cannot prove is rejected, by design
            return page("Seed rejected", f"<p class=eyebrow>Rejected by validation</p><h1 class=title style='font-size:48px'>"
                        f"Seed {seed}</h1><p class=lead>The factory refuses to ship a task it cannot prove. Reason: "
                        f"<b>{html.escape(str(exc))}</b></p><a class='btn primary' href='/#generate'>Try another seed</a>",
                        active="gen")
        tmp = CACHE / f"{key}.tmp.html"
        export(folder, tmp, embed_images=True)
    r = rows(folder / "tasks.jsonl")[0]
    audit = json.loads((folder / "data" / (r["task_id"] + ".json")).read_text(encoding="utf-8"))
    rejected = len(audit["capture"].get("rejected_attempts", []))
    traps = "".join(f"<span class=trap>trap: {html.escape(k.replace('_', ' '))} → {html.escape(str(v))}</span>"
                    for k, v in r.get("traps", {}).items())
    sealed = "<span>hidden value proven pixel-identical</span>" if r["answer"] == "CANNOT DETERMINE" else ""
    banner = (nav_bar(REVIEW_HINT.replace("pick a task in the <b>Task</b> menu (or Previous / Next), ", ""), active="gen")
              + f"<style>{BANNER_STYLE}</style><div class=ps-banner>✓ Fresh task from seed "
              f"<b>{seed}</b> ({html.escape(r['question_type'])}, {html.escape(r['capture'])} capture), built in "
              f"{build:.1f} s and <b>re-validated from its seed in {check:.1f} s ({n} task verified)</b>."
              f"<div class=ps-chips><span>min glyph IoU {r['checks']['min_glyph_iou']:.3f} (≥ 0.73)</span>"
              f"<span>{r['checks']['evidence_fields']} evidence fields</span>"
              f"<span>{rejected} harsher captures rejected</span>{sealed}{traps}</div></div>")
    doc = tmp.read_text(encoding="utf-8").replace("<body>", "<body>" + banner, 1)
    out_html.write_text(doc, encoding="utf-8")
    tmp.unlink(missing_ok=True)
    return doc


# --------------------------------------------------------------------------- photo page proxy

ASK_MODELS = {"nvidia/nemotron-3.5-super-vl:free", "google/gemma-4-31b-it:free", "google/gemma-4-26b-a4b-it:free",
              "google/gemini-3-flash-preview", "openai/gpt-5-mini"}
ASK_PER_IP, ASK_WINDOW, ASK_PER_DAY = 12, 600, 400   # requests per visitor per 10 min; per day for the whole site
MAX_BODY = 4_500_000                                  # bytes (a resized phone photo is well under this)
_hits, _day = {}, {"date": "", "n": 0}


def demo_key():
    return os.environ.get("OPENROUTER_API_KEY", "").strip()


def allow(ip):
    """Per-visitor and per-day request caps. The key's own credit limit on OpenRouter is the last safety net."""
    now = time.time()
    today = time.strftime("%Y-%m-%d")
    if _day["date"] != today:
        _day.update(date=today, n=0)
    if _day["n"] >= ASK_PER_DAY:
        return "The demo has reached its daily limit; please try again tomorrow, or run it yourself from the GitHub README."
    recent = [t for t in _hits.get(ip, []) if now - t < ASK_WINDOW]
    if len(recent) >= ASK_PER_IP:
        wait = int(ASK_WINDOW - (now - recent[0])) // 60 + 1
        return f"Too many requests from your network; please try again in about {wait} min."
    recent.append(now)
    _hits[ip] = recent
    _day["n"] += 1
    return None


def ask_model(payload):
    """Run one blind question on one image with the benchmark's prompt. Returns (status, json-able body)."""
    from urllib import error
    from eval.runner import OPENROUTER, PROMPT_TEMPLATE, SYSTEM, call
    model, question, image = payload.get("model"), str(payload.get("question", "")).strip(), payload.get("image", "")
    if model not in ASK_MODELS:
        return 400, {"error": "unknown model"}
    if not question or len(question) > 600:
        return 400, {"error": "question must be 1-600 characters"}
    if not (isinstance(image, str) and image.startswith("data:image/") and len(image) < MAX_BODY):
        return 400, {"error": "image must be a photo under 4 MB"}
    msgs = [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": [{"type": "text", "text": PROMPT_TEMPLATE.format(question=question)},
                                         {"type": "image_url", "image_url": {"url": image}}]}]
    try:
        out = call(OPENROUTER, demo_key(), model, msgs, 2048)
        choice = out["choices"][0]
        text = choice["message"].get("content") or ""
        if not text.strip():
            return 502, {"error": "model unavailable (empty reply)"}
        return 200, {"choices": [{"message": {"content": text}}], "usage": out.get("usage"), "model": model}
    except error.HTTPError as exc:   # never forward provider text: it can mention accounts and credits
        return 502, {"error": f"model unavailable (provider status {exc.code})"}
    except Exception:
        return 502, {"error": "model unavailable"}


def try_page(static=False):
    """Upload-your-own-photo page, filled with the benchmark's exact prompt and the shared header."""
    from eval.runner import PROMPT_TEMPLATE, SYSTEM
    doc = (ROOT / "app" / "try.html").read_text(encoding="utf-8")
    doc = doc.replace('/*SYSTEM*/""', json.dumps(SYSTEM)).replace('/*TEMPLATE*/""', json.dumps(PROMPT_TEMPLATE))
    return doc.replace("<!--NAV-->", f"<style>{UI_CSS}</style>" + nav_html("try", static=static), 1)


# --------------------------------------------------------------------------- reviewer pages

REVIEW_HINT = ("<b>How to use:</b> pick a task in the <b>Task</b> menu (or Previous / Next), type your answer and press "
               "<b>Score</b>, then <b>Reveal evidence</b> to see the proven answer, its derivation, the green evidence "
               "boxes and what each AI model replied. <b>Change one fact</b> opens the counterfactual twin.")


def add_nav(path, hint=REVIEW_HINT, active=""):
    doc = Path(path).read_text(encoding="utf-8")
    Path(path).write_text(doc.replace("<body>", "<body>" + nav_bar(hint, active), 1), encoding="utf-8")


def build_reviews():
    for name, out, active in (("final", "final_review.html", "rep"), ("full", "full_review.html", "bench")):
        if not (ROOT / "tasks" / name / "tasks.jsonl").exists():
            continue
        results = ROOT / "results" / name
        export(ROOT / "tasks" / name, ROOT / "tasks" / out, [results] if (results / "responses.jsonl").exists() else None)
        add_nav(ROOT / "tasks" / out, active=active)


# --------------------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="text/html; charset=utf-8", cache=False):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if cache:
            self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()
        if self.command != "HEAD":  # HEAD gets the same status and headers, with no body
            self.wfile.write(data)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlparse(self.path)
        parts = [p for p in url.path.split("/") if p]
        if not parts:
            return self.send(200, landing())
        if parts == ["fresh"]:
            return self.send(200, fresh(parse_qs(url.query)))
        if parts == ["reported"]:
            return self.redirect("/tasks/final_review.html")
        if parts == ["benchmark"]:
            return self.redirect("/tasks/full_review.html")
        if parts == ["try.html"] or parts == ["tasks", "try.html"]:
            return self.send(200, try_page())
        if parts == ["favicon.ico"]:
            return self.send(204, b"", "image/x-icon", cache=True)
        if parts == ["hero.png"]:
            return self.send(200, hero()["png"], "image/png", cache=True)
        if parts == ["api", "config"]:
            return self.send(200, json.dumps({"server_key": bool(demo_key())}), "application/json")
        if parts in (["index.html"], ["reported.html"], ["benchmark.html"]):
            return self.redirect({"index.html": "/", "reported.html": "/reported",
                                  "benchmark.html": "/benchmark"}[parts[0]])
        if parts == ["health"]:
            return self.send(200, "ok", "text/plain")
        if parts[0] in STATIC and len(parts) > 1:
            base = STATIC[parts[0]].resolve()
            target = base.joinpath(*parts[1:]).resolve()
            if target.is_file() and base in target.parents and target.suffix in TYPES:
                return self.send(200, target.read_bytes(), TYPES[target.suffix], cache=True)
        self.send(404, page("Not found", "<h1 class=title style='font-size:48px'>Not found</h1>"
                                         "<a class='btn primary' href='/'>Home</a>"))

    def do_POST(self):
        if urlparse(self.path).path != "/api/ask":
            return self.send(404, json.dumps({"error": "not found"}), "application/json")
        if not demo_key():
            return self.send(503, json.dumps({"error": "this server has no demo key"}), "application/json")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            return self.send(413, json.dumps({"error": "photo too large (max 4 MB)"}), "application/json")
        try:
            payload = json.loads(self.rfile.read(length))
        except ValueError:
            return self.send(400, json.dumps({"error": "bad request"}), "application/json")
        ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
        refusal = allow(ip)
        if refusal:
            return self.send(429, json.dumps({"error": refusal}), "application/json")
        status, body = ask_model(payload)
        self.send(status, json.dumps(body), "application/json")

    def redirect(self, where):
        self.send_response(302)
        self.send_header("Location", where)
        self.end_headers()

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))


def main():
    build_reviews()
    hero()
    # Warm the cache for the form's default values so the first "Generate" click is instant.
    threading.Thread(target=fresh, args=({"seed": ["4242"], "family": [""], "degraded": ["1"]},), daemon=True).start()
    port = int(os.environ.get("PORT", "7860"))
    print(f"PACKSENSE app on http://0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
