"""Build a static, offline reviewer that needs no web server or browser permissions."""

import base64
import json
import os
from pathlib import Path

from packsense.factory import digest, rows


def review_replies(folder, results):
    """Read current receipts or legacy JSONL responses for the requested dataset."""
    if isinstance(results, (str, Path)):
        results = [results]
    replies = {}
    for directory in results or []:
        directory = Path(directory)
        if (directory / "receipts.json").exists():
            run = json.loads((directory / "run.json").read_text(encoding="utf-8"))
            if run["manifest_sha256"] != digest((folder / "tasks.jsonl").read_bytes()):
                raise ValueError("Selected results belong to a different task manifest")
            records = json.loads(
                (directory / "receipts.json").read_text(encoding="utf-8")
            )
            if [r["task_id"] for r in records] != run["task_ids"]:
                raise ValueError("Incomplete or inconsistent run receipts")
            for r in records:
                if r["model_id"] != run["model_id"] or r.get(
                    "input_mode", "image"
                ) != run.get("input_mode", "image"):
                    raise ValueError("Receipt identity differs from run configuration")
                replies.setdefault(r["task_id"], []).append(
                    dict(
                        model=r["model_id"],
                        mode=r.get("input_mode", "image"),
                        response=r["raw_response"],
                        correct=r["correct"],
                        status=r["status"],
                        observed_text=r.get("observed_text"),
                    )
                )
        else:
            for r in rows(directory / "responses.jsonl"):
                replies.setdefault(r["task_id"], []).append(
                    dict(
                        model=r["model"],
                        response=r["response"],
                        correct={"0": False, "1": True}.get(r["correct"]),
                        status=r["status"],
                    )
                )
    return replies


def export(folder, output, results=None, *, embed_images=False):
    folder, output = Path(folder), Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    replies = review_replies(folder, results)
    items = []
    for r in rows(folder / "tasks.jsonl"):
        audit = json.loads(
            (folder / "data" / (r["task_id"] + ".json")).read_text(encoding="utf-8")
        )
        spec = audit["spec"]
        product = spec["products"][spec["target"]]
        if r["question_type"] == "nutrition":
            reason = f"{product['servings']} servings × {product['sugar']} g per serving = {r['answer']} g."
        elif r["answer"] == "CANNOT DETERMINE":
            reason = "The seal covers the entire declaration. A second render with a different hidden declaration has identical pixels."
        elif r["question_type"] == "storage":
            reason = f"The after-opening row on Pack {spec['target']} reads “{product['opened']}”."
        else:
            reason = f"The Contains line on Pack {spec['target']} reads {product['contains']}. The shared-facility row has a different meaning."
        image = folder / r["image"]
        if embed_images:
            src = "data:image/png;base64," + base64.b64encode(
                image.read_bytes()
            ).decode("ascii")
        else:
            src = Path(os.path.relpath(image, output.parent)).as_posix()
        items.append(
            dict(
                **r,
                src=src,
                reason=reason,
                replies=replies.get(r["task_id"], []),
            )
        )
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    output.write_text(
        template.replace("/*TASKS*/[]", json.dumps(items).replace("<", "\\u003c")),
        encoding="utf-8",
    )
