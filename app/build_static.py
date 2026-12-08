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
    doc = doc.replace("href='/'", f"href='{up}index.html'").replace("href='/#generate'", f"href='{up}index.html#generate'")
    doc = doc.replace("href='try.html'", f"href='{up}try.html'").replace("href='/try.html'", f"href='{up}try.html'")
    doc = doc.replace("href='/reported'", f"href='{up}reported.html'").replace("href=/reported", f"href={up}reported.html")
    doc = doc.replace("href='/benchmark'", f"href='{up}benchmark.html'").replace("href=/benchmark", f"href={up}benchmark.html")
    doc = doc.replace("live server · tasks generated and validated on demand",
                      "static mirror · pages pre-built by the real pipeline")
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
        server.add_nav(out / f"{results}.html", active="rep" if name == "final" else "bench")
        page = out / f"{results}.html"
        page.write_text(relink(page.read_text(encoding="utf-8")), encoding="utf-8")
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
    (out / "index.html").write_text(relink(server.landing(gallery=gallery)), encoding="utf-8")
    (out / "hero.png").write_bytes(server.hero()["png"])
    (out / "try.html").write_text(relink(server.try_page(static=True)), encoding="utf-8")
    print(out, len(cards), "fresh tasks")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "out/site")
