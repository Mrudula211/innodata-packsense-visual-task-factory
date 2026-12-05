"""Build a static, offline reviewer that needs no web server or browser permissions."""

import base64
import json
import os
from pathlib import Path

from packsense.factory import rows
from packsense.model import PACKS, UNKNOWN, kind, per_100g, total_sugar


def review_replies(results):
    replies = {}
    for directory in results or []:
        for r in rows(Path(directory) / "responses.jsonl"):
            replies.setdefault(r["task_id"], []).append(
                dict(
                    model=r["model"],
                    response=r["response"],
                    correct={"0": False, "1": True}.get(r["correct"]),
                    status=r["status"],
                )
            )
    return replies


def explain(record, spec):
    """A one-paragraph, human-readable derivation of the reference answer."""
    t = spec["target"]
    p = spec["products"][t]
    k = kind(spec)
    if record["answer"] == UNKNOWN:
        hidden = "serving count" if spec["seal"] == "servings" else "Contains declaration"
        return (
            f"The seal covers Pack {t}'s entire {hidden} and no other printed route recovers it. "
            "Rendering a different hidden value produces pixel-identical images."
        )
    if k == "nutrition":
        route = (
            f"net weight {p['servings'] * p['serving_size']} g ÷ serving size {p['serving_size']} g"
            if p["show_net"]
            else "the printed serving count"
        )
        return (
            f"Pack {t}: {p['servings']} servings (from {route}) × {p['sugar']} g sugar per serving "
            f"= {record['answer']} g. The per-100 g column ({per_100g(p['sugar'], p['serving_size']):g} g) is a distractor."
        )
    if k == "comparison":
        parts = [
            f"{c}: {spec['products'][c]['servings']} × {spec['products'][c]['sugar']} g = {total_sugar(spec['products'][c])} g"
            for c in PACKS
        ]
        return "Whole-pack totals — " + "; ".join(parts) + f". Pack {record['answer']} is highest."
    if k == "storage":
        return f"The After opening row on Pack {t} reads “{p['opened']}”; neighbouring packs say otherwise."
    return (
        f"Pack {t}'s Contains line reads {', '.join(p['contains'])}. Its "
        f"{spec['trace_label'].lower()} line ({', '.join(p['traces'])}) is a precautionary statement, not a declaration."
    )


def export(folder, output, results=None, *, embed_images=False):
    folder, output = Path(folder), Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    replies = review_replies(results)
    items = []
    for r in rows(folder / "tasks.jsonl"):
        audit = json.loads((folder / "data" / (r["task_id"] + ".json")).read_text(encoding="utf-8"))
        image = folder / r["image"]
        if embed_images:
            src = "data:image/png;base64," + base64.b64encode(image.read_bytes()).decode("ascii")
        else:
            src = Path(os.path.relpath(image, output.parent)).as_posix()
        items.append(dict(**r, src=src, reason=explain(r, audit["spec"]), replies=replies.get(r["task_id"], [])))
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    output.write_text(template.replace("/*TASKS*/[]", json.dumps(items).replace("<", "\\u003c")), encoding="utf-8")
