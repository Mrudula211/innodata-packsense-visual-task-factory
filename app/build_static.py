"""Build the live prototype as a static site (for free static hosting such as a static Hugging Face Space).

    python app/build_static.py out/site

Same pages as app/server.py. Instead of generating on request, it generates and validates a gallery
of fresh tasks (every family, both captures) at build time; each page shows its build and validation proof.
"""

import json
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app.server as server  # noqa: E402
from packsense.demo import export  # noqa: E402
from packsense.model import FAMILIES  # noqa: E402

SEEDS = (4242, 7001, 9310)


def relink(doc, depth=0):
    up = "../" * depth
    doc = doc.replace("href='/'", f"href='{up}index.html'")
    doc = doc.replace("href='/reported'", f"href='{up}reported.html'").replace("href=/reported", f"href={up}reported.html")
    doc = doc.replace("href='/benchmark'", f"href='{up}benchmark.html'").replace("href=/benchmark", f"href={up}benchmark.html")
    return doc.replace("src=/photo/", f"src={up}photo/")


def main(out):
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    (out / "fresh").mkdir(parents=True)
    # reviewers, with images next to them
    for name, results in (("final", "reported"), ("full", "benchmark")):
        shutil.copytree(ROOT / "tasks" / name, out / "data" / name)
        export(out / "data" / name, out / f"{results}.html", [ROOT / "results" / name])
    shutil.copytree(ROOT / "validation_realworld", out / "photo", ignore=shutil.ignore_patterns("*.py", "results"))
    # gallery of fresh tasks, each generated and re-validated now
    cards = []
    for family in FAMILIES:
        for seed in SEEDS:
            for degraded in (True, False):
                t0 = time.monotonic()
                doc = server.fresh({"seed": [str(seed)], "family": [family], "degraded": ["1" if degraded else "0"]})
                key = f"{seed}-{family}-{'phone' if degraded else 'clean'}"
                (out / "fresh" / f"{key}.html").write_text(relink(doc, 1), encoding="utf-8")
                ok = "re-validated" in doc
                cards.append((family, seed, degraded, key, ok))
                print(key, "ok" if ok else "REJECTED", f"{time.monotonic() - t0:.1f}s", flush=True)
    gallery = "".join(
        f"<a class=tile href='fresh/{k}.html'><b>{f}</b><span>seed {s} · {'phone' if d else 'clean'}</span>"
        f"<em>{'validated ✓' if ok else 'rejected by validation'}</em></a>"
        for f, s, d, k, ok in cards)
    section = (
        "<h2>1 · Freshly generated tasks</h2><div class=card><p class=note style='margin:0 0 12px'>Each task below was "
        "generated from its seed by the real pipeline, proven by both oracles and re-validated from the seed when this "
        "site was built. Run <code>python app/server.py</code> (or the Docker <code>fresh</code> command) to generate "
        "any seed on demand.</p><div class=tiles>" + gallery + "</div></div>"
        "<style>.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:8px}"
        ".tile{display:block;background:#fff;border:1px solid #dde2ea;border-radius:10px;padding:10px;text-decoration:none;"
        "color:#0f1016}.tile:hover{border-color:#176eb8}.tile b{display:block;text-transform:capitalize}"
        ".tile span{display:block;font-size:13px;color:#5b616d}.tile em{font-size:12px;color:#1f7a4d;font-style:normal}"
        "code{background:#eef1f5;padding:1px 5px;border-radius:4px}</style>")
    landing = server.landing().replace("Everything below runs the real pipeline, live.",
                                       "Every page below was produced by the real pipeline.")
    landing = re.sub(r"<h2>1 · Generate a fresh task, live</h2>.*?</form></div>", lambda m: section, landing, flags=re.S)
    try_card = ("<h2>Try your own package photo</h2><div class=card style='background:#fdf3ea'><p style='margin:0 0 12px'>"
                "Upload a photo of any real label, ask a question, and a vision model answers with the PACKSENSE "
                "protocol, including the honest <b>CANNOT DETERMINE</b>. Free models available; the photo and your "
                "OpenRouter key go straight from your browser to OpenRouter.</p>"
                "<a class='btn orange' href=try.html>Try your photo →</a></div>")
    landing = landing.replace("<h2>2 · Explore the results</h2>", try_card + "<h2>2 · Explore the results</h2>", 1)
    landing = landing.replace("<a href='/benchmark'>Benchmark</a>",
                              "<a href='/benchmark'>Benchmark</a><a href='try.html'>Try your photo</a>", 1)
    (out / "index.html").write_text(relink(landing), encoding="utf-8")
    from eval.runner import PROMPT_TEMPLATE, SYSTEM
    page = (ROOT / "app" / "try.html").read_text(encoding="utf-8")
    page = page.replace('/*SYSTEM*/""', json.dumps(SYSTEM)).replace('/*TEMPLATE*/""', json.dumps(PROMPT_TEMPLATE))
    (out / "try.html").write_text(page, encoding="utf-8")
    print(out, len(cards), "fresh tasks")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "out/site")
