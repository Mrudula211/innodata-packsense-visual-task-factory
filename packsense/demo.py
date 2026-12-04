"""Build a static, offline reviewer that needs no web server or browser permissions."""

import json
import os
from pathlib import Path

from packsense.factory import rows


def export(folder, output, results=None):
    folder, output = Path(folder), Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    replies = rows(Path(results) / "responses.jsonl") if results else []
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
        items.append(
            dict(
                **r,
                src=Path(
                    os.path.relpath(folder / r["image"], output.parent)
                ).as_posix(),
                reason=reason,
                replies=[
                    {
                        "model": p["model"],
                        "response": p["response"],
                        "correct": p["correct"],
                    }
                    for p in replies
                    if p["task_id"] == r["task_id"]
                ],
            )
        )
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    output.write_text(
        template.replace("/*TASKS*/[]", json.dumps(items).replace("<", "\\u003c")),
        encoding="utf-8",
    )
