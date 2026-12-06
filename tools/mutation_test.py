"""Mutation testing: prove the checks catch deliberately broken code and deliberately corrupted data.

    python tools/mutation_test.py            # about 5 minutes; writes evidence/mutation_report.md

Part A (code mutants): each mutant plants one bug in a private copy of the source tree and runs the
full unittest suite there. A mutant is *killed* when at least one test fails.

Part B (data corruption): each case corrupts a private copy of tasks/final in one way and runs
``validate``. A case is *caught* when validation raises.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, PngImagePlugin  # noqa: E402

from packsense.factory import rows, validate  # noqa: E402

# (id, file, original, mutated, what the bug means)
MUTANTS = [
    ("M01", "packsense/model.py", 'return p["sugar"] * p["servings"]',
     'return p["sugar"] * (p["servings"] + 1)', "oracle A: off-by-one in whole-pack sugar"),
    ("M02", "packsense/model.py", 'return max(PACKS, key=lambda c: total_sugar(s["products"][c]))',
     'return min(PACKS, key=lambda c: total_sugar(s["products"][c]))', "oracle A: comparison picks the least sugar"),
    ("M03", "packsense/model.py", 'if s["seal"] in ("servings", "contains"):\n        return UNKNOWN',
     'if False:\n        return UNKNOWN', "oracle A: ignores concealment (never CANNOT DETERMINE)"),
    ("M04", "validate/evidence.py", "MIN_IOU = 0.73", "MIN_IOU = 0.0", "oracle B: accepts any glyph damage"),
    ("M05", "validate/evidence.py", 'require(covered == 1, "partial evidence cover")',
     'require(True, "partial evidence cover")', "oracle B: accepts half-covered evidence"),
    ("M06", "validate/evidence.py", 'require(ranked[0] > ranked[1], "tied comparison")',
     'require(ranked[0] >= ranked[1], "tied comparison")', "oracle B: allows tied comparison winners"),
    ("M07", "packsense/factory.py", 'require(image.tobytes() == alternate.tobytes(), "hidden value leaks into image")',
     'require(True, "hidden value leaks into image")', "concealment proof disabled"),
    ("M08", "packsense/factory.py", 'require(len(diff) == 1, "multiple or wrong mutations")',
     'require(len(diff) >= 1, "multiple or wrong mutations")', "twins may differ in several facts"),
    ("M09", "packsense/factory.py", 'require(twin["answer"] != r["answer"], "twin answers do not differ")',
     'require(True, "twin answers do not differ")', "twins with identical answers accepted"),
    ("M10", "packsense/factory.py",
     'require(digest(im.convert("RGB").tobytes()) == r["pixel_sha256"], "image pixels changed")',
     'require(True, "image pixels changed")', "validate ignores edited pixels"),
    ("M11", "packsense/factory.py", 'require(audit["png_sha256"] == digest(p.read_bytes()), "PNG digest mismatch")',
     'require(True, "PNG digest mismatch")', "validate ignores edited PNG bytes"),
    ("M12", "packsense/factory.py", 'require(r == json.loads(json.dumps(expected)), "record differs from regenerated task")',
     'require(True, "record differs from regenerated task")', "validate ignores edited records"),
    ("M13", "eval/runner.py", 'err = "api_error" if status != "ok" else ("length" if finish == "length" else "")',
     'err = "api_error" if status != "ok" else ""', "truncated replies scored as wrong answers"),
    ("M14", "eval/runner.py", 'if digest(rgb.tobytes()) != expected_sha:',
     'if False:', "model may receive pixels that were never validated"),
    ("M15", "eval/score.py", "def wilson(k, n, z=1.96):", "def wilson(k, n, z=1.0):", "confidence intervals too narrow"),
    ("M16", "eval/score.py", 'return "trap:" + ("wrong_pack" if name.startswith("wrong_pack") else name)',
     'return "other_misreading"', "error taxonomy loses shortcut attribution"),
]

COPY = ("packsense", "validate", "eval", "tests", "assets", "tasks")


def run_mutant(m, base):
    mid, rel, old, new, _ = m
    work = Path(tempfile.mkdtemp(prefix=f"mut_{mid}_", dir=base))
    for d in COPY:
        if (ROOT / d).exists():
            shutil.copytree(ROOT / d, work / d, ignore=shutil.ignore_patterns("__pycache__"))
    path = work / rel
    src = path.read_text(encoding="utf-8")
    if src.count(old) != 1:
        return mid, "invalid", f"pattern found {src.count(old)} times"
    path.write_text(src.replace(old, new), encoding="utf-8")
    t = time.monotonic()
    p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=work,
                       capture_output=True, text=True)
    out = p.stderr + p.stdout
    failed = [ln.split("(")[0].replace("FAIL: ", "").replace("ERROR: ", "").strip()
              for ln in out.splitlines() if ln.startswith(("FAIL:", "ERROR:"))]
    verdict = "killed" if p.returncode else "SURVIVED"
    return mid, verdict, f"{', '.join(failed[:3]) or '-'} ({time.monotonic() - t:.0f} s)"


def corruptions():
    """(id, description, function(folder)) — each corrupts one thing."""

    def first(folder):
        return rows(folder / "tasks.jsonl")

    def rewrite(folder, recs):
        (folder / "tasks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")

    def edit_record(fn):
        def go(folder):
            recs = first(folder)
            fn(recs[0])
            rewrite(folder, recs)
        return go

    def paint_evidence(folder):
        r = first(folder)[0]
        x0, y0, x1, y1 = r["checks"]["required_boxes"][0]
        with Image.open(folder / r["image"]) as im:
            im = im.convert("RGB")
        ImageDraw.Draw(im).rectangle([x0, y0, x1, y1], fill=(240, 236, 226))
        im.save(folder / r["image"])

    def add_metadata(folder):
        r = first(folder)[0]
        with Image.open(folder / r["image"]) as im:
            info = PngImagePlugin.PngInfo()
            info.add_text("answer", str(r["answer"]))
            im.save(folder / r["image"], pnginfo=info)

    def swap_images(folder):
        a, b = first(folder)[:2]
        pa, pb = folder / a["image"], folder / b["image"]
        tmp = pa.with_suffix(".tmp")
        pa.replace(tmp)
        pb.replace(pa)
        tmp.replace(pb)

    def edit_audit(folder):
        r = first(folder)[0]
        p = folder / "data" / (r["task_id"] + ".json")
        audit = json.loads(p.read_text(encoding="utf-8"))
        prod = audit["spec"]["products"][audit["spec"]["target"]]
        prod["servings"] += 1
        p.write_text(json.dumps(audit), encoding="utf-8")

    def delete_audit(folder):
        (folder / "data" / (first(folder)[0]["task_id"] + ".json")).unlink()

    def duplicate(folder):
        recs = first(folder)
        rewrite(folder, recs + [recs[0]])

    return [
        ("D01", "forge one reference answer (120 -> 121)", edit_record(lambda r: r.update(answer=r["answer"] + 1))),
        ("D02", "edit the question text", edit_record(lambda r: r.update(question=r["question"].replace("Pack B", "Pack A")))),
        ("D03", "change a recorded trap value", edit_record(lambda r: r["traps"].update({k: 0 for k in list(r["traps"])[:1]}))),
        ("D04", "paint over a required evidence glyph", paint_evidence),
        ("D05", "hide the answer in PNG metadata (pixels unchanged)", add_metadata),
        ("D06", "swap two task images", swap_images),
        ("D07", "edit the audit spec (servings + 1)", edit_audit),
        ("D08", "delete an audit file", delete_audit),
        ("D09", "duplicate a task record", duplicate),
    ]


def run_corruption(case, base):
    cid, desc, fn = case
    folder = Path(tempfile.mkdtemp(prefix=f"data_{cid}_", dir=base)) / "final"
    shutil.copytree(ROOT / "tasks/final", folder)
    fn(folder)
    try:
        validate(folder)
        return cid, desc, "ACCEPTED", "-"
    except Exception as exc:  # validation errors are ValueError; a missing file is OSError
        msg = str(exc).replace(str(folder), "<copy of tasks/final>").replace(str(folder).replace("\\", "\\\\"), "<copy of tasks/final>")
        return cid, desc, "caught", f"{type(exc).__name__}: {msg[:90]}"


def main():
    base = Path(tempfile.mkdtemp(prefix="packsense_mutation_"))
    t0 = time.monotonic()
    data = [run_corruption(c, base) for c in corruptions()]
    for d in data:
        print(*d, sep=" | ", flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        code = list(pool.map(lambda m: run_mutant(m, base), MUTANTS))
    for c in code:
        print(*c, sep=" | ", flush=True)
    shutil.rmtree(base, ignore_errors=True)
    killed = sum(v == "killed" for _, v, _ in code)
    caught = sum(v == "caught" for *_, v, _ in data)
    lines = [
        "# Mutation testing",
        "",
        "Generated by `python tools/mutation_test.py` "
        f"({time.strftime('%Y-%m-%d')}, {time.monotonic() - t0:.0f} s, Python {sys.version.split()[0]}).",
        "",
        f"**Code mutants killed: {killed}/{len(code)}. Data corruptions caught: {caught}/{len(data)}.**",
        "",
        "History. The first run ([mutation_report_round1.md](mutation_report_round1.md)) killed only 9/16 "
        "mutants. The seven survivors showed checks that existed in the code but were never exercised by a "
        "test: tied comparisons, the concealment pixel-identity proof, twins with equal answers, the pixel "
        "check and PNG check (each masked the other), the integrity check before a model request, and exact "
        "confidence-interval values. We added one test per survivor (marked in `tests/test_factory.py`); "
        "this run is against the strengthened suite.",
        "",
        "## A. Deliberately broken implementations",
        "",
        "Each mutant plants one bug in a private copy of the source and runs the full test suite. "
        "Killed means at least one test failed.",
        "",
        "| id | file | planted bug | result | first failing tests |",
        "|---|---|---|---|---|",
    ]
    meta = {m[0]: m for m in MUTANTS}
    for mid, verdict, detail in code:
        lines.append(f"| {mid} | `{meta[mid][1]}` | {meta[mid][4]} | {verdict} | {detail} |")
    lines += [
        "",
        "## B. Deliberately corrupted task data",
        "",
        "Each case corrupts one thing in a private copy of `tasks/final`, then runs `validate`.",
        "",
        "| id | corruption | result | validator message |",
        "|---|---|---|---|",
    ]
    for cid, desc, verdict, msg in data:
        lines.append(f"| {cid} | {desc} | {verdict} | `{msg}` |")
    out = ROOT / "evidence" / "mutation_report.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(out, f"killed {killed}/{len(code)}, caught {caught}/{len(data)}")
    return 0 if killed == len(code) and caught == len(data) else 1


if __name__ == "__main__":
    sys.exit(main())
