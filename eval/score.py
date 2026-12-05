"""Score responses.jsonl against tasks.jsonl: accuracy, paired metrics, abstention, error taxonomy.

Every wrong answer is classified. When it equals an answer that a specific shortcut would
produce (recorded per task by the independent evidence reader as ``traps``), the error is
attributed to that shortcut, e.g. reading the per-100 g column or the precautionary line.
"""

import collections
import json
import math
from pathlib import Path

from eval.runner import normalize
from packsense.factory import rows
from packsense.model import UNKNOWN


def wilson(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0, centre - half), 3), round(min(1, centre + half), 3)]


def ratio(k, n):
    return {"correct": k, "total": n, "rate": round(k / n, 3) if n else None, "ci95": wilson(k, n)}


def classify(task, r):
    if r["error"]:
        return "incomplete_response"
    if r["correct"] == "1":
        return None
    parsed, ref = r["parsed"], normalize(task["answer"])
    if not parsed:
        return "unparseable_reply"
    if ref == UNKNOWN:
        return "answered_despite_concealed_evidence"
    if parsed == UNKNOWN:
        return "abstained_on_answerable_task"
    for name, value in task.get("traps", {}).items():
        if normalize(value) == parsed:
            return "trap:" + ("wrong_pack" if name.startswith("wrong_pack") else name)
    return "other_misreading"


def score_model(tasks, results):
    by_id = {t["task_id"]: t for t in tasks}
    ok = [r for r in results if not r["error"]]

    def acc(rs):
        return ratio(sum(r["correct"] == "1" for r in rs), len(rs))

    def group(key):
        out = collections.defaultdict(list)
        for r in ok:
            out[str(by_id[r["task_id"]][key])].append(r)
        return {k: acc(v) for k, v in sorted(out.items())}

    def pairs(axis):
        bucket = collections.defaultdict(dict)
        other = "capture" if axis == "intervention" else "intervention"
        for r in ok:
            t = by_id[r["task_id"]]
            bucket[(t["seed"], t["question_type"], t[other])][t[axis]] = r
        complete = [list(p.values()) for p in bucket.values() if len(p) == 2]
        return ratio(sum(all(x["correct"] == "1" for x in p) for p in complete), len(complete))

    concealed = [r for r in ok if normalize(r["ref_answer"]) == UNKNOWN]
    answerable = [r for r in ok if normalize(r["ref_answer"]) != UNKNOWN]
    abstained = [r for r in ok if r["parsed"] == UNKNOWN]
    errors = collections.Counter(
        c for r in results if (c := classify(by_id[r["task_id"]], r))
    )
    return {
        "responses": len(results),
        "incomplete": len(results) - len(ok),
        "accuracy": acc(ok),
        "by_family": group("question_type"),
        "by_capture": group("capture"),
        "by_intervention": group("intervention"),
        "intervention_pairs_both_correct": pairs("intervention"),
        "capture_pairs_both_correct": pairs("capture"),
        "abstention": {
            "recall_on_concealed": ratio(sum(r["parsed"] == UNKNOWN for r in concealed), len(concealed)),
            "precision": ratio(sum(normalize(r["ref_answer"]) == UNKNOWN for r in abstained), len(abstained)),
            "over_abstention_on_answerable": ratio(
                sum(r["parsed"] == UNKNOWN for r in answerable), len(answerable)
            ),
        },
        "error_taxonomy": dict(errors.most_common()),
    }


def score(task_folder, results_folder):
    tasks = rows(Path(task_folder) / "tasks.jsonl")
    results = rows(Path(results_folder) / "responses.jsonl")
    models = list(dict.fromkeys(r["model"] for r in results))
    summary = {m: score_model(tasks, [r for r in results if r["model"] == m]) for m in models}
    out = Path(results_folder)
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (out / "report.md").write_text(report(summary), encoding="utf-8")
    return summary


def pct(x):
    if x["rate"] is None:
        return "n/a"
    lo, hi = x["ci95"]
    return f"{x['correct']}/{x['total']} ({x['rate']:.0%}, 95% CI {lo:.0%}–{hi:.0%})"


def report(summary):
    lines = ["# Evaluation report", ""]
    for model, s in summary.items():
        a = s["abstention"]
        lines += [
            f"## {model}",
            "",
            f"- Overall: {pct(s['accuracy'])}",
            f"- Incomplete responses: {s['incomplete']}",
            f"- Intervention twins both correct: {pct(s['intervention_pairs_both_correct'])}",
            f"- Clean/degraded twins both correct: {pct(s['capture_pairs_both_correct'])}",
            f"- Abstained when evidence was concealed: {pct(a['recall_on_concealed'])}",
            f"- Abstained when the answer was visible: {pct(a['over_abstention_on_answerable'])}",
            "",
            "| Family | Accuracy |",
            "| --- | --- |",
        ]
        lines += [f"| {k} | {pct(v)} |" for k, v in s["by_family"].items()]
        lines += ["", "| Capture | Accuracy |", "| --- | --- |"]
        lines += [f"| {k} | {pct(v)} |" for k, v in s["by_capture"].items()]
        lines += ["", "| Error type | Count |", "| --- | --- |"]
        lines += [f"| {k} | {v} |" for k, v in s["error_taxonomy"].items()] or ["| none | 0 |"]
        lines.append("")
    return "\n".join(lines)
