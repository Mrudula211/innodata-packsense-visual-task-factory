"""Compare two completed real-model runs on the same validated tasks."""

import argparse
import json
from collections import Counter
from pathlib import Path

from .runner import REAL


def load_run(directory):
    directory = Path(directory)
    metadata = json.loads((directory / "run.json").read_text())
    rows = json.loads((directory / "receipts.json").read_text())
    indexed = {r["task_id"]: r for r in rows}
    if not rows or len(indexed) != len(rows) or list(indexed) != metadata["task_ids"]:
        raise ValueError("Incomplete or duplicate task receipts")
    for r in rows:
        if r["status"] != REAL or type(r["correct"]) is not bool:
            raise ValueError(
                "Comparison requires completed, scored real-model receipts"
            )
        for key in ("provider", "model_id", "model_version", "input_mode"):
            if r.get(key) != metadata.get(key):
                raise ValueError("Receipt identity differs from run metadata")
    return metadata, indexed


def compare(left_dir, right_dir):
    left, a = load_run(left_dir)
    right, b = load_run(right_dir)
    if left["manifest_sha256"] != right["manifest_sha256"] or a.keys() != b.keys():
        raise ValueError("Comparison requires the same manifest and task IDs")
    left_mode = left.get("input_mode", "image")
    right_mode = right.get("input_mode", "image")
    counts = Counter()
    for tid, x in a.items():
        y = b[tid]
        if x["pixel_sha256"] != y["pixel_sha256"]:
            raise ValueError("Source image fingerprints differ")
        if (
            left_mode == right_mode
            and "input_png_sha256" in x
            and "input_png_sha256" in y
            and x["input_png_sha256"] != y["input_png_sha256"]
        ):
            raise ValueError("Model-facing images differ for the same input mode")
        counts[x["correct"], y["correct"]] += 1
    return dict(
        tasks=len(a),
        left=dict(model=left["model_id"], mode=left_mode),
        right=dict(model=right["model_id"], mode=right_mode),
        both_correct=counts[True, True],
        left_only=counts[True, False],
        right_only=counts[False, True],
        neither_correct=counts[False, False],
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("left_run", type=Path)
    cli.add_argument("right_run", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(compare(args.left_run, args.right_run), indent=2))
    except (ValueError, OSError, KeyError) as exc:
        cli.exit(1, f"{exc}\n")
