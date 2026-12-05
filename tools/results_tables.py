"""Fill the README's marked result blocks from results/*/summary.json, so numbers never drift.

    python tools/results_tables.py          # rewrite README.md in place
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILIES = ("nutrition", "comparison", "declaration", "storage", "sufficiency")


def load(name):
    path = ROOT / "results" / name / "summary.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def frac(x):
    return f"{x['correct']}/{x['total']}" if x and x["total"] else "–"


def pct(x):
    if not x or not x["total"]:
        return "–"
    lo, hi = x["ci95"]
    return f"{x['rate']:.0%} [{lo:.0%}–{hi:.0%}]"


def short(model):
    return model.split("/")[-1].replace("-Instruct-GGUF", "").replace("-Instruct", "")


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)] + ["| " + " | ".join(r) + " |" for r in rows])


def overview(name, blind=None):
    s, b = load(name), (load(blind) if blind else {})
    head = ["Model", "Accuracy · 95% CI", "Intervention twins both right", "Abstained when concealed",
            "Abstained when answerable"]
    if b:
        head.append("Same questions, no image")
    rows = []
    for model, m in s.items():
        a = m["abstention"]
        cells = [
            f"`{model}`",
            f"{frac(m['accuracy'])} · {pct(m['accuracy'])}",
            frac(m["intervention_pairs_both_correct"]),
            frac(a["recall_on_concealed"]),
            frac(a["over_abstention_on_answerable"]),
        ]
        if b:
            cells.append(frac(b[model]["accuracy"]) if model in b else "not run")
        rows.append(cells)
    return table(head, rows)


def families(name):
    s = load(name)
    models = list(s)
    rows = [[f] + [frac(s[m]["by_family"].get(f)) for m in models] for f in FAMILIES]
    rows += [[f"*{c} capture*"] + [frac(s[m]["by_capture"].get(c)) for m in models] for c in ("clean", "degraded")]
    rows.append(["*clean & degraded twin both right*"] + [frac(s[m]["capture_pairs_both_correct"]) for m in models])
    return table(["Family"] + [short(m) for m in models], rows)


def taxonomy(name):
    s = load(name)
    models = list(s)
    kinds = sorted(
        {k for m in models for k in s[m]["error_taxonomy"]},
        key=lambda k: -sum(s[m]["error_taxonomy"].get(k, 0) for m in models),
    )
    rows = [[f"`{k}`"] + [str(s[m]["error_taxonomy"].get(k, 0)) for m in models] for k in kinds]
    return table(["Error type"] + [short(m) for m in models], rows)


BLOCKS = {
    "final": lambda: overview("final", "final-no-image"),
    "full": lambda: overview("full"),
    "full-families": lambda: families("full"),
    "full-taxonomy": lambda: taxonomy("full"),
}


def main():
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    for key, build in BLOCKS.items():
        text = re.sub(
            rf"(<!-- results:{key} -->\n).*?(<!-- /results:{key} -->)",
            lambda m, build=build: m[1] + build() + "\n" + m[2],
            text,
            flags=re.S,
        )
    readme.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
