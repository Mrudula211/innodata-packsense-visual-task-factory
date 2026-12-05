"""Produce, validate, and atomically publish reproducible task sets.

Every task is accepted only if two independent routes agree on the answer:
1. the semantic oracle over the typed specification (``packsense.model.reference``), and
2. the evidence reader over printed text, geometry and final pixels (``validate.evidence``).
Degraded captures descend a ladder from harsh to mild until every glyph the answer depends
on passes the legibility gate; rejected attempts are recorded with the task.
"""

import hashlib
import json
import tempfile
from pathlib import Path

from PIL import Image

from packsense.model import (
    FAMILIES,
    PACKS,
    UNKNOWN,
    VERSION,
    alternative_secret,
    identifier,
    make_case,
    question,
    reference,
)
from packsense.render import LADDER, SIZE, capture, draw_design, encode, glare_box
from validate.evidence import inspect, require

# Pre-registered before any model inference: (scene index, intervention, degraded capture).
# One intervention pair per family, all under phone-capture degradation.
FINAL_SCENES = (0, 1, 7, 3, 4)
FINAL = [(n, c, 1) for n in FINAL_SCENES for c in (0, 1)]
MUTATIONS = {
    "nutrition": "sugar",
    "declaration": "contains",
    "storage": "opened",
    "comparison": "servings",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def glare_center(spec):
    gx, gy = spec["capture"]["glare"]
    return (round(200 + gx * (SIZE[0] - 400)), round(120 + gy * (SIZE[1] - 240)))


def shoot(spec, degraded):
    """Render, capture, and verify. Returns (image, fields, seals, answer, checks, traps, capture)."""
    prompt = question(spec)
    design, fields, seals = draw_design(spec)
    flat, checks, traps = inspect(design, fields, seals, prompt)
    require(flat == reference(spec), "independent answers disagree on the flat design")
    if not degraded:
        return design, fields, seals, flat, checks, traps, {"condition": "clean"}
    rejected = []
    for use_glare in (True, False):
        for level, (scale, blur) in enumerate(LADDER):
            center = glare_center(spec) if use_glare else None
            image = capture(design, spec, level, center)
            try:
                found, checks, _ = inspect(
                    image,
                    fields,
                    seals,
                    prompt,
                    spec["capture"]["angle"],
                    scale,
                    glare_box(center) if center else None,
                )
            except ValueError as exc:
                rejected.append({"scale": scale, "blur": blur, "glare": use_glare, "reason": str(exc)})
                continue
            require(found == flat, "capture changed the evidence-derived answer")
            meta = {
                "condition": "degraded",
                "scale": scale,
                "blur": blur,
                "rotation_degrees": spec["capture"]["angle"],
                "jpeg_quality": spec["capture"]["jpeg"],
                "glare_box": glare_box(center) if center else None,
                "rejected_attempts": rejected,
            }
            return image, fields, seals, found, checks, traps, meta
    raise ValueError("no capture setting keeps the required evidence legible")


def derive(seed, family, changed, degraded):
    spec = make_case(seed, family, changed)
    image, fields, seals, found, checks, traps, meta = shoot(spec, degraded)
    if found == UNKNOWN:
        # Prove the concealed value cannot leak: a different hidden fact gives identical pixels.
        other = alternative_secret(spec)
        require(
            reference(dict(other, seal=None)) != reference(dict(spec, seal=None)),
            "the concealed fact does not matter",
        )
        alternate = shoot(other, degraded)[0]
        require(image.tobytes() == alternate.tobytes(), "hidden value leaks into image")
        checks["hidden_alternative_pixel_identical"] = True
    task_id = identifier(seed, family, changed, degraded)
    png = encode(image)
    if family == "comparison":
        answer_type = "multiple_choice"
    else:
        answer_type = "integer" if isinstance(found, int) else "label"
    record = {
        "task_id": task_id,
        "image": f"images/{task_id}.png",
        "question": question(spec),
        "answer": found,
        "answer_type": answer_type,
        "question_type": family,
        "variant": spec["variant"],
        "seed": seed,
        "generator_version": VERSION,
        "intervention": bool(changed),
        "capture": meta["condition"],
        "traps": traps,
        "checks": checks,
        "pixel_sha256": digest(image.tobytes()),
    }
    if answer_type == "multiple_choice":
        record["options"] = [f"Pack {p}" for p in PACKS]
    audit = {"spec": spec, "capture": meta, "fields": fields, "masks": seals, "png_sha256": digest(png)}
    return record, audit, png


def leaves(v, path=()):
    if isinstance(v, dict):
        for k, val in v.items():
            yield from leaves(val, path + (k,))
    else:
        yield path, v


def validate_pairs(records, audits):
    by_key = {(r["seed"], r["question_type"], r["intervention"], r["capture"]): r for r in records}
    require(len(by_key) == len(records), "duplicate scene condition")
    for (seed, family, changed, quality), r in by_key.items():
        twin = by_key.get((seed, family, not changed, quality))
        if twin:
            require(twin["answer"] != r["answer"], "twin answers do not differ")
            require(twin["question"] == r["question"], "twin questions differ")
            a, b = (audits[t["task_id"]]["spec"] for t in (r, twin))
            before, after = dict(leaves(a)), dict(leaves(b))
            diff = {k for k in before if before[k] != after[k]}
            require(len(diff) == 1, "multiple or wrong mutations")
            (path,) = diff
            if family == "sufficiency":
                require(path == ("seal",), "multiple or wrong mutations")
            else:
                require(path[0] == "products" and path[2] == MUTATIONS[family], "multiple or wrong mutations")
                if family != "comparison":
                    require(path[1] == a["target"], "mutation is not on the named pack")
        other = by_key.get((seed, family, changed, "degraded" if quality == "clean" else "clean"))
        if other:
            require(
                r["answer"] == other["answer"] and r["pixel_sha256"] != other["pixel_sha256"],
                "invalid capture pair",
            )


def plan_for(scenes, final=False):
    if final:
        return FINAL
    return [(n, c, d) for n in range(scenes) for c in range(2) for d in range(2)]


def generate(dest, seed=3100, scenes=20, final=False, single=False, family=None, degraded=False):
    """Write a task set. ``single`` builds one fresh task from ``seed`` (any family)."""
    require(scenes > 0, "scenes must be positive")
    require(family is None or family in FAMILIES, "unknown family")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if single:
        jobs = [(seed, family or FAMILIES[seed % len(FAMILIES)], False, degraded)]
    else:
        jobs = [
            (seed + n, FAMILIES[n % len(FAMILIES)], bool(c), bool(d))
            for n, c, d in plan_for(scenes, final)
        ]
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "set"
        for sub in ["images", "data"]:
            (stage / sub).mkdir(parents=True)
        records, audits = [], {}
        for job in jobs:
            record, audit, png = derive(*job)
            tid = record["task_id"]
            (stage / record["image"]).write_bytes(png)
            write_json(stage / "data" / (tid + ".json"), audit)
            records.append(record)
            audits[tid] = audit
        validate_pairs(records, audits)
        (stage / "tasks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
        if dest.exists():
            require(dest.is_dir(), "output is a file")
            old = {f.relative_to(dest): digest(f.read_bytes()) for f in dest.rglob("*") if f.is_file()}
            new = {f.relative_to(stage): digest(f.read_bytes()) for f in stage.rglob("*") if f.is_file()}
            require(old == new, "output exists with different contents; choose a fresh directory")
        else:
            stage.rename(dest)
    return records


def validate(folder):
    """Regenerate every task from its seed and compare records, pixels, files and twins."""
    folder = Path(folder)
    records = rows(folder / "tasks.jsonl")
    require(bool(records), "empty task set")
    audits = {}
    for r in records:
        expected, manifest, _ = derive(r["seed"], r["question_type"], r["intervention"], r["capture"] == "degraded")
        require(r == json.loads(json.dumps(expected)), "record differs from regenerated task")
        p = folder / r["image"]
        with Image.open(p) as im:
            require(digest(im.convert("RGB").tobytes()) == r["pixel_sha256"], "image pixels changed")
        audit = json.loads((folder / "data" / (r["task_id"] + ".json")).read_text(encoding="utf-8"))
        require(audit["png_sha256"] == digest(p.read_bytes()), "PNG digest mismatch")
        fresh = json.loads(json.dumps({k: v for k, v in manifest.items() if k != "png_sha256"}))
        require({k: v for k, v in audit.items() if k != "png_sha256"} == fresh, "manifest mismatch")
        audits[r["task_id"]] = audit
    validate_pairs(records, audits)
    return len(records)
