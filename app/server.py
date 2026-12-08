"""PACKSENSE live prototype: a small web app over the real pipeline (standard library + Pillow).

    python app/server.py            # http://localhost:7860

* /             landing page
* /fresh        generate one new task from any seed, validate it, open it in the reviewer
* /reported     the 10 reported tasks with the recorded replies of four models
* /benchmark    the 100-task benchmark with the replies of two local models
"""

import html
import json
import os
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
from packsense.factory import generate, rows, validate  # noqa: E402
from packsense.model import FAMILIES  # noqa: E402

CACHE = Path(os.environ.get("PACKSENSE_CACHE", Path(tempfile.gettempdir()) / "packsense-app"))
CACHE.mkdir(parents=True, exist_ok=True)
STATIC = {"tasks": ROOT / "tasks", "photo": ROOT / "validation_realworld"}
REPO = "https://github.com/Mrudula211/innodata-packsense-visual-task-factory"
LOCK = threading.Lock()
TYPES = {".png": "image/png", ".html": "text/html; charset=utf-8", ".json": "application/json"}

STYLE = """
:root{--ink:#0f1016;--muted:#5b616d;--blue:#176eb8;--green:#1f7a4d;--orange:#dc8335;--red:#b83a30;
--card:#f3f6fa;--line:#dde2ea;--bg:#fff}
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,Segoe UI,Roboto,sans-serif;color:var(--ink);background:var(--bg)}
header{background:#0f1016;color:#fff;padding:18px 24px}header b{letter-spacing:.08em}
header a{color:#e0edac;text-decoration:none;margin-left:18px;font-size:14px}
main{max-width:1080px;margin:0 auto;padding:28px 18px 60px}
h1{font-size:34px;margin:6px 0 4px}h2{font-size:22px;margin:34px 0 12px}
.lead{color:var(--muted);font-size:18px;margin:0 0 22px;max-width:800px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}
.card{background:var(--card);border-radius:14px;padding:18px}
.card h3{margin:0 0 6px;font-size:18px}.card p{margin:0 0 12px;color:var(--muted);font-size:14px}
.btn{display:inline-block;background:var(--blue);color:#fff;border:0;border-radius:999px;padding:10px 18px;
font-weight:600;font-size:15px;text-decoration:none;cursor:pointer}.btn.green{background:var(--green)}
.btn.orange{background:var(--orange)}
label{font-size:14px;color:var(--muted);display:block;margin:8px 0 4px}
input,select{font:inherit;padding:8px 10px;border:1px solid var(--line);border-radius:8px;width:100%;background:#fff}
.row{display:flex;gap:10px;align-items:end;flex-wrap:wrap}.row>div{flex:1;min-width:140px}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{border-bottom:1px solid var(--line);padding:7px 6px;text-align:left}
.flow{display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:14px;font-weight:600}
.flow span{background:var(--card);border-radius:999px;padding:6px 12px}.flow i{color:var(--muted);font-style:normal}
.note{font-size:13px;color:var(--muted)}img.photo{width:100%;max-width:260px;border-radius:10px;border:1px solid var(--line)}
"""

BANNER_STYLE = """
.ps-banner{background:#eaf5ee;border-bottom:1px solid #cfe6d8;padding:12px 18px;font:14px/1.5 system-ui,Segoe UI,sans-serif;color:#0f1016}
.ps-banner b{color:#1f7a4d}.ps-banner a{color:#176eb8}
.ps-chips span{display:inline-block;background:#fff;border:1px solid #cfe6d8;border-radius:999px;padding:2px 10px;
margin:4px 6px 0 0;font-size:13px}.ps-chips span.trap{border-color:#efc9c4;color:#b83a30}
"""


def page(title, body):
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,"
            f"initial-scale=1'><title>{html.escape(title)}</title><style>{STYLE}</style></head><body>"
            f"<header><b>PACKSENSE</b><a href='/'>Home</a><a href='/reported'>Reported set</a>"
            f"<a href='/benchmark'>Benchmark</a><a href='try.html'>Try your photo</a>"
            f"<a href='{REPO}' target=_blank>GitHub</a></header>"
            f"<main>{body}</main></body></html>")


def summary(name):
    path = ROOT / "results" / name / "summary.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def landing():
    fin = summary("final")
    rows_html = "".join(
        f"<tr><td>{html.escape(m.split('/')[-1].split(':')[0])}</td><td><b>{v['accuracy']['correct']}/"
        f"{v['accuracy']['total']}</b></td><td>{v['intervention_pairs_both_correct']['correct']}/"
        f"{v['intervention_pairs_both_correct']['total']}</td></tr>"
        for m, v in sorted(fin.items(), key=lambda kv: -kv[1]["accuracy"]["correct"]))
    fam_opts = "".join(f"<option value={f}>{f}</option>" for f in FAMILIES)
    probe_files = list((ROOT / "validation_realworld" / "results").glob("*.json"))
    probe = json.loads(probe_files[0].read_text(encoding="utf-8")) if probe_files else {"answers": []}
    probe_ok = sum(a["verdict"] == "correct" for a in probe["answers"])
    body = f"""
<h1>Can AI read a food label?</h1>
<p class=lead>PACKSENSE is a <b>visual task factory</b>. It generates photos of look-alike food cartons, asks
questions whose answers are <b>proven by code</b> (two independent oracles), and explains every model error by the
shortcut that caused it. Everything below runs the real pipeline, live.</p>
<div class=flow><span>Seed</span><i>→</i><span>Typed spec</span><i>→</i><span>Render + phone capture</span><i>→</i>
<span>Pixel evidence reader</span><i>→</i><span>Oracles agree?</span><i>→</i><span>Validated task</span><i>→</i>
<span>Blind model test</span><i>→</i><span>Error taxonomy</span></div>

<h2>Start here: 3 steps, 2 minutes</h2>
<div class=grid style="margin:0 0 6px">
<div class=card style="border-left:5px solid var(--green)"><h3>① Generate</h3><p style="margin:0">Create a brand-new
task from any seed. Watch it get proven and re-validated.</p></div>
<div class=card style="border-left:5px solid var(--blue)"><h3>② Answer, then reveal</h3><p style="margin:0">Open the
reported set, answer like a shopper, then see the proof and how 4 AI models did.</p></div>
<div class=card style="border-left:5px solid var(--orange)"><h3>③ Try your own photo</h3><p style="margin:0">Upload a
real package label and test a vision model on it.</p></div>
</div>

<h2 id=generate>1 · Generate a fresh task, live</h2>
<div class=card><form action=/fresh method=get onsubmit="var b=this.querySelector('button');b.disabled=true;b.textContent='Generating + validating… (up to ~40 s)';document.getElementById('wait').style.display='block'">
<div class=row><div><label>Seed (any whole number)</label><input name=seed type=number value=4242 min=0 max=999999999></div>
<div><label>Question family</label><select name=family><option value="">any (from seed)</option>{fam_opts}</select></div>
<div><label>Capture</label><select name=degraded><option value=1>phone capture (glare, blur, tilt, JPEG)</option>
<option value=0>clean</option></select></div>
<div style="flex:0"><button class="btn green" type=submit>Generate</button></div></div>
<p class=note style="margin-top:10px">Builds the scene, renders it, runs the capture ladder, proves the answer with
both oracles, then re-validates the result from its seed. Takes about 5–40 s on this free server (clean
captures are fastest); a seed you have already generated opens instantly. Seeds that cannot be proven legible are
rejected, and the page tells you why.</p><p id=wait style='display:none;margin:8px 0 0;color:#1f7a4d;font-weight:600'>⏳ Building the scene, running the capture ladder, proving the answer with both oracles, then re-validating from the seed… please keep this tab open.</p></form></div>

<h2>Try your own package photo</h2><div class=card style='background:#fdf3ea'><p style='margin:0 0 12px'>
Upload a photo of any real label, ask a question, and a vision model answers with the PACKSENSE protocol, including
the honest <b>CANNOT DETERMINE</b>. Free models available; the photo and your OpenRouter key go straight from your
browser to OpenRouter.</p><a class='btn orange' href=try.html>Try your photo →</a></div>

<h2>2 · Explore the results</h2>
<div class=grid>
<div class=card><h3>Reported set</h3><p>10 pre-registered tasks with twins and a sealed fact, and the recorded replies
of 4 models. Answer first, then reveal the proof.</p><a class=btn href=/reported>Open reviewer</a></div>
<div class=card><h3>100-task benchmark</h3><p>5 families × twins × clean/phone capture, with the replies of two local
VLMs and every error classified.</p><a class=btn href=/benchmark>Open benchmark</a></div>
<div class=card><h3>Source &amp; evidence</h3><p>Code, Docker reproduce, 24 tests, mutation testing (16/16 planted
bugs caught), metrics and the design document.</p><a class="btn orange" href="{REPO}" target=_blank>GitHub</a></div>
</div>

<h2>Leaderboard (reported set, 10 tasks)</h2>
<table><tr><th>Model</th><th>Correct</th><th>Both twins right</th></tr>{rows_html}</table>
<p class=note>Without the image, the small models score 2/10 and 1/10: the answers come from the pixels.</p>

<h2>Real-world check</h2>
<div class=row style="align-items:start"><div style="flex:0 0 260px"><img class=photo src=/photo/bottle_label.png
alt="Phone photo of a real bottle label"></div><div><p>The same failure modes on a real phone photo of a real label:
two companies with two licence numbers (binding), and an MRP and date printed elsewhere (CANNOT DETERMINE).
Qwen3-VL-2B: <b>{probe_ok}/{len(probe['answers'])}</b>. It answered the manufacturing date with “2015”, the year on a
neighbouring ISO line, and added a digit to the barcode.</p></div></div>
<p class=note style="margin-top:30px">Team Regnum Carya · Innodata AI Hackathon 2026 · Track 2</p>
"""
    return page("PACKSENSE · live prototype", body)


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
            return page("Seed rejected", f"<h1>Seed {seed} was rejected</h1><p class=lead>The factory refuses to "
                        f"ship a task it cannot prove. Reason: <b>{html.escape(str(exc))}</b></p>"
                        f"<a class=btn href='/'>Try another seed</a>")
        tmp = CACHE / f"{key}.tmp.html"
        export(folder, tmp, embed_images=True)
    r = rows(folder / "tasks.jsonl")[0]
    audit = json.loads((folder / "data" / (r["task_id"] + ".json")).read_text(encoding="utf-8"))
    rejected = len(audit["capture"].get("rejected_attempts", []))
    traps = "".join(f"<span class=trap>trap: {html.escape(k.replace('_', ' '))} → {html.escape(str(v))}</span>"
                    for k, v in r.get("traps", {}).items())
    sealed = "<span>hidden value proven pixel-identical</span>" if r["answer"] == "CANNOT DETERMINE" else ""
    banner = (nav_bar(REVIEW_HINT.replace("pick a task in the <b>Task</b> menu (or Previous / Next), ", ""))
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


def try_page():
    """Upload-your-own-photo page, filled with the benchmark's exact prompt."""
    from eval.runner import PROMPT_TEMPLATE, SYSTEM
    doc = (ROOT / "app" / "try.html").read_text(encoding="utf-8")
    return doc.replace('/*SYSTEM*/""', json.dumps(SYSTEM)).replace('/*TEMPLATE*/""', json.dumps(PROMPT_TEMPLATE))


NAV_STYLE = """
.ps-nav{background:#0f1016;padding:14px 22px;font:15px/1.4 system-ui,Segoe UI,Roboto,sans-serif;display:flex;flex-wrap:wrap;
gap:6px 18px;align-items:center}.ps-nav b{color:#fff;letter-spacing:.08em;margin-right:6px}
.ps-nav a{color:#e0edac;text-decoration:none;font-size:14px}.ps-nav a:hover{text-decoration:underline}
.ps-hint{background:#fdf3ea;border-bottom:1px solid #f1d9c0;padding:10px 22px;font:14px/1.5 system-ui,Segoe UI,sans-serif;color:#0f1016}
.ps-hint b{color:#b3601c}
"""


def nav_bar(hint=""):
    """The site menu injected at the top of the reviewer and fresh-task pages."""
    links = [("/", "Home"), ("/#generate", "Generate a task"), ("/reported", "Reported set (10 tasks, 4 models)"),
             ("/benchmark", "Benchmark (100 tasks)"), ("try.html", "Try your own photo"), (REPO, "GitHub")]
    menu = "".join(f"<a href='{h}'{' target=_blank' if h == REPO else ''}>{t}</a>" for h, t in links)
    tip = f"<div class=ps-hint>{hint}</div>" if hint else ""
    return f"<style>{NAV_STYLE}</style><nav class=ps-nav><b>PACKSENSE</b>{menu}</nav>{tip}"


REVIEW_HINT = ("<b>How to use:</b> pick a task in the <b>Task</b> menu (or Previous / Next), type your answer and press "
               "<b>Score</b>, then <b>Reveal evidence</b> to see the proven answer, its derivation, the green evidence "
               "boxes and what each AI model replied. <b>Change one fact</b> opens the counterfactual twin.")


def add_nav(path, hint=REVIEW_HINT):
    doc = Path(path).read_text(encoding="utf-8")
    Path(path).write_text(doc.replace("<body>", "<body>" + nav_bar(hint), 1), encoding="utf-8")


def build_reviews():
    for name, out in (("final", "final_review.html"), ("full", "full_review.html")):
        if not (ROOT / "tasks" / name / "tasks.jsonl").exists():
            continue
        results = ROOT / "results" / name
        export(ROOT / "tasks" / name, ROOT / "tasks" / out, [results] if (results / "responses.jsonl").exists() else None)
        add_nav(ROOT / "tasks" / out)


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="text/html; charset=utf-8", cache=False):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if cache:
            self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()
        self.wfile.write(data)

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
        if parts == ["try.html"]:
            return self.send(200, try_page())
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
        self.send(404, page("Not found", "<h1>Not found</h1><a class=btn href='/'>Home</a>"))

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
    # Warm the cache for the form's default values so the first "Generate" click is instant.
    threading.Thread(target=fresh, args=({"seed": ["4242"], "family": [""], "degraded": ["1"]},), daemon=True).start()
    port = int(os.environ.get("PORT", "7860"))
    print(f"PACKSENSE app on http://0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
