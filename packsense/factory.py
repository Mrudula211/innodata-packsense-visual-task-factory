"""Produce, validate, and atomically publish reproducible task sets."""

import hashlib
import json
import tempfile
from pathlib import Path

from PIL import Image

from packsense.model import (
    FAMILIES,
    VERSION,
    alternative_secret,
    identifier,
    make_case,
    question,
    reference,
)
from packsense.render import draw_scene, encode
from validate.evidence import inspect, require

# Frozen before model inference. Every entry is (scene index, intervention, degraded capture).
FINAL = [
    (0, 0, 0),
    (0, 1, 0),
    (1, 0, 1),
    (1, 1, 1),
    (2, 0, 1),
    (2, 1, 1),
    (3, 0, 0),
    (3, 1, 0),
    (3, 0, 1),
    (3, 1, 1),
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def rows(path):
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def derive(seed, family, changed, degraded):
    spec = make_case(seed, family, changed)
    prompt = question(spec)
    image, fields, seals = draw_scene(spec, degraded)
    found, checks = inspect(
        image,
        fields,
        seals,
        prompt,
        spec["angle"] if degraded else 0,
        spec["scale"] if degraded else 1,
    )
    require(found == reference(spec), "independent answers disagree")
    if found == "CANNOT DETERMINE":
        alternate, _, _ = draw_scene(alternative_secret(spec), degraded)
        require(image.tobytes() == alternate.tobytes(), "hidden value leaks into image")
        checks["hidden_alternative_pixel_identical"] = True
    task_id = identifier(seed, family, changed, degraded)
    png = encode(image)
    record = {
        "task_id": task_id,
        "image": f"images/{task_id}.png",
        "question": prompt,
        "answer": found,
        "answer_type": "integer" if isinstance(found, int) else "label",
        "question_type": family,
        "seed": seed,
        "generator_version": VERSION,
        "intervention": bool(changed),
        "capture": "degraded" if degraded else "clean",
        "checks": checks,
        "pixel_sha256": digest(image.tobytes()),
    }
    audit = {"spec": spec, "fields": fields, "masks": seals, "png_sha256": digest(png)}
    return record, audit, png


def validate_pairs(records, audits):
    by_key = {
        (r["seed"], r["question_type"], r["intervention"], r["capture"]): r
        for r in records
    }
    for (seed, family, changed, quality), r in by_key.items():
        twin = by_key.get((seed, family, not changed, quality))
        if twin:
            require(
                twin["answer"] != r["answer"] and twin["question"] == r["question"],
                "invalid semantic twin",
            )
            a, b = (audits[t["task_id"]]["spec"] for t in (r, twin))

            def leaves(v, path=()):
                if isinstance(v, dict):
                    for k, val in v.items():
                        yield from leaves(val, path + (k,))
                else:
                    yield path, v

            before, after = dict(leaves(a)), dict(leaves(b))
            expected = (
                ("seal",)
                if family == "sufficiency"
                else (
                    "products",
                    a["target"],
                    {
                        "nutrition": "sugar",
                        "storage": "opened",
                        "declaration": "contains",
                    }[family],
                )
            )
            require(
                {k for k in before if before[k] != after[k]} == {expected},
                "multiple or wrong mutations",
            )
        other = by_key.get(
            (seed, family, changed, "degraded" if quality == "clean" else "clean")
        )
        if other:
            require(
                r["answer"] == other["answer"]
                and r["pixel_sha256"] != other["pixel_sha256"],
                "invalid capture pair",
            )
    require(len(by_key) == len(records), "duplicate scene condition")


def generate(dest, seed=3100, scenes=20, final=False, single=False):
    require(scenes > 0, "scenes must be positive")
    plan = (
        FINAL
        if final
        else (
            [(0, 0, 0)]
            if single
            else [(n, c, d) for n in range(scenes) for c in range(2) for d in range(2)]
        )
    )
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "set"
        for sub in ["images", "data"]:
            (stage / sub).mkdir(parents=True)
        records, audits = [], {}
        for n, c, d in plan:
            record, audit, png = derive(seed + n, FAMILIES[n % 4], bool(c), bool(d))
            tid = record["task_id"]
            (stage / record["image"]).write_bytes(png)
            write_json(stage / "data" / (tid + ".json"), audit)
            records.append(record)
            audits[tid] = audit
        validate_pairs(records, audits)
        (stage / "tasks.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in records), encoding="utf-8"
        )
        if dest.exists():
            require(dest.is_dir(), "output is a file")
            old = {
                f.relative_to(dest): digest(f.read_bytes())
                for f in dest.rglob("*")
                if f.is_file()
            }
            new = {
                f.relative_to(stage): digest(f.read_bytes())
                for f in stage.rglob("*")
                if f.is_file()
            }
            require(
                old == new,
                "output exists with different contents; choose a fresh directory",
            )
        else:
            stage.rename(dest)
    return records


def validate(folder):
    folder = Path(folder)
    records = rows(folder / "tasks.jsonl")
    require(bool(records), "empty task set")
    audits = {}
    for r in records:
        expected, manifest, _ = derive(
            r["seed"], r["question_type"], r["intervention"], r["capture"] == "degraded"
        )
        require(r == expected, "record differs from regenerated task")
        p = folder / r["image"]
        with Image.open(p) as im:
            require(
                digest(im.convert("RGB").tobytes()) == r["pixel_sha256"],
                "image pixels changed",
            )
        audit = json.loads(
            (folder / "data" / (r["task_id"] + ".json")).read_text(encoding="utf-8")
        )
        require(audit["png_sha256"] == digest(p.read_bytes()), "PNG digest mismatch")
        require(
            {k: v for k, v in audit.items() if k != "png_sha256"}
            == {k: v for k, v in manifest.items() if k != "png_sha256"},
            "manifest mismatch",
        )
        audits[r["task_id"]] = audit
    validate_pairs(records, audits)
    return len(records)
