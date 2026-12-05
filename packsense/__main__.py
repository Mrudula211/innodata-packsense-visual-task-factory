"""Command-line entry point: generate, validate, evaluate, score, reproduce, fresh, demo."""

import argparse
import filecmp
import os
import sys
from pathlib import Path

from packsense.factory import generate, validate
from packsense.model import FAMILIES

ROOT = Path(__file__).resolve().parents[1]


def model_args(p):
    from eval.runner import DEFAULT_MODELS, MAX_TOKENS, OPENROUTER

    p.add_argument(
        "--model",
        action="append",
        dest="models",
        help=f"OpenRouter model id; repeat for several (default: {' and '.join(DEFAULT_MODELS)})",
    )
    p.add_argument("--endpoint", default=os.environ.get("PACKSENSE_ENDPOINT", OPENROUTER))
    p.add_argument("--max-tokens", type=int, default=MAX_TOKENS)
    p.add_argument("--workers", type=int, default=4)


def evaluate_and_score(tasks, results, args, blind=False):
    from eval.runner import DEFAULT_MODELS, run
    from eval.score import score

    rows = run(
        tasks,
        results,
        args.models or DEFAULT_MODELS,
        args.endpoint,
        blind=blind,
        max_tokens=args.max_tokens,
        workers=args.workers,
    )
    summary = score(tasks, results)
    for model, s in summary.items():
        a = s["accuracy"]
        print(f"{model}: {a['correct']}/{a['total']} correct, {s['incomplete']} incomplete")
    print(f"{len(rows)} responses -> {Path(results) / 'responses.jsonl'}; report -> {Path(results) / 'report.md'}")


def same_tree(a, b):
    """Rebuilt and shipped sets agree on records, audit data and decoded pixels.

    PNG bytes are not compared directly: zlib builds may compress identical pixels differently.
    """
    import json

    from PIL import Image

    a, b = Path(a), Path(b)
    if not filecmp.cmp(a / "tasks.jsonl", b / "tasks.jsonl", shallow=False):
        return False
    for rec in (a / "tasks.jsonl").read_text(encoding="utf-8").splitlines():
        tid = json.loads(rec)["task_id"]
        audits = [json.loads((d / "data" / f"{tid}.json").read_text(encoding="utf-8")) for d in (a, b)]
        if [{k: v for k, v in x.items() if k != "png_sha256"} for x in audits] != [
            {k: v for k, v in audits[0].items() if k != "png_sha256"}
        ] * 2:
            return False
        with Image.open(a / "images" / f"{tid}.png") as x, Image.open(b / "images" / f"{tid}.png") as y:
            if x.convert("RGB").tobytes() != y.convert("RGB").tobytes():
                return False
    return True


def main():
    cli = argparse.ArgumentParser(prog="python -m packsense", description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="build a validated task set")
    gen.add_argument("output", type=Path)
    gen.add_argument("--seed", type=int, default=3100)
    gen.add_argument("--scenes", type=int, default=20, help="each scene yields four conditions")
    mode = gen.add_mutually_exclusive_group()
    mode.add_argument("--final", action="store_true", help="the ten pre-registered reported tasks")
    mode.add_argument("--single", action="store_true", help="one fresh task from --seed")
    gen.add_argument("--family", choices=FAMILIES)
    gen.add_argument("--degraded", action="store_true")

    val = sub.add_parser("validate", help="rebuild and verify every record, image and twin")
    val.add_argument("tasks", type=Path)

    ev = sub.add_parser("evaluate", help="blind multimodal inference, then scoring")
    ev.add_argument("tasks", type=Path)
    ev.add_argument("output", type=Path)
    ev.add_argument("--no-image", action="store_true", help="text-only control")
    model_args(ev)

    sc = sub.add_parser("score", help="score an existing responses.jsonl")
    sc.add_argument("tasks", type=Path)
    sc.add_argument("results", type=Path)

    rep = sub.add_parser("reproduce", help="rebuild the 10 reported tasks, then evaluate and score them")
    rep.add_argument("--out", type=Path, default=Path("/out"))
    model_args(rep)

    fr = sub.add_parser("fresh", help="build one new task from a seed, then evaluate and score it")
    fr.add_argument("--out", type=Path, default=Path("/out"))
    fr.add_argument("--seed", type=int, default=777)
    fr.add_argument("--family", choices=FAMILIES)
    fr.add_argument("--degraded", action="store_true")
    model_args(fr)

    demo = sub.add_parser("demo", help="build an offline HTML reviewer")
    demo.add_argument("tasks", type=Path)
    demo.add_argument("output", type=Path)
    demo.add_argument("--results", type=Path, action="append")
    demo.add_argument("--embed-images", action="store_true")

    args = cli.parse_args()
    if args.command == "generate":
        records = generate(
            args.output, args.seed, args.scenes, args.final, args.single, args.family, args.degraded
        )
        print(f"{len(records)} validated tasks in {args.output}")
    elif args.command == "validate":
        print(f"{validate(args.tasks)} tasks verified in {args.tasks}")
    elif args.command == "evaluate":
        evaluate_and_score(args.tasks, args.output, args, blind=args.no_image)
    elif args.command == "score":
        from eval.score import score

        score(args.tasks, args.results)
        print(Path(args.results) / "report.md")
    elif args.command == "reproduce":
        tasks = args.out / "tasks" / "final"
        generate(tasks, final=True)
        shipped = ROOT / "tasks" / "final"
        if shipped.exists():
            if same_tree(tasks, shipped):
                print("rebuilt tasks/final matches the shipped copy (records, audit data and pixels)")
            else:
                print("WARNING: rebuilt tasks differ from the shipped tasks/final on this platform; "
                      "evaluating the rebuilt, independently validated copy", file=sys.stderr)
        evaluate_and_score(tasks, args.out / "results" / "final", args)
    elif args.command == "fresh":
        tasks = args.out / "tasks" / f"fresh-{args.seed}"
        records = generate(tasks, args.seed, single=True, family=args.family, degraded=args.degraded)
        print(f"fresh task {records[0]['task_id']}: {records[0]['question']}")
        evaluate_and_score(tasks, args.out / "results" / f"fresh-{args.seed}", args)
    else:
        from packsense.demo import export

        export(args.tasks, args.output, args.results, embed_images=args.embed_images)
        print(args.output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(str(exc))
