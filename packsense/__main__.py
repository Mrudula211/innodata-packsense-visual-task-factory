"""Command-line entry point for generation, verification, inference, and review."""

import argparse
import sys
from pathlib import Path

from packsense.factory import generate, validate


def main():
    cli = argparse.ArgumentParser(prog="python -m packsense", description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate", help="build a validated task set")
    gen.add_argument("output", type=Path)
    gen.add_argument("--seed", type=int, default=3100)
    gen.add_argument(
        "--scenes", type=int, default=20, help="each scene produces four conditions"
    )
    mode = gen.add_mutually_exclusive_group()
    mode.add_argument(
        "--final", action="store_true", help="use the ten preselected conditions"
    )
    mode.add_argument("--single", action="store_true")
    val = sub.add_parser(
        "validate", help="rebuild and verify each record, image and twin"
    )
    val.add_argument("tasks", type=Path)
    run = sub.add_parser(
        "evaluate", help="run blind multimodal inference and save raw receipts"
    )
    run.add_argument("tasks", type=Path)
    run.add_argument("output", type=Path)
    run.add_argument("--model", required=True)
    run.add_argument("--endpoint", default="https://openrouter.ai/api/v1")
    run.add_argument(
        "--approve-usd", type=float, help="approved maximum for an event run"
    )
    run.add_argument("--limits", type=Path, help="evaluation limits for an event run")
    run.add_argument("--no-image", action="store_true")
    demo = sub.add_parser("demo", help="build a portable interactive HTML walkthrough")
    demo.add_argument("tasks", type=Path)
    demo.add_argument("output", type=Path)
    demo.add_argument(
        "--results", type=Path, action="append", help="repeat to compare recorded runs"
    )
    demo.add_argument(
        "--embed-images",
        action="store_true",
        help="embed the PNGs for a single-file offline reviewer",
    )
    args = cli.parse_args()
    if args.command == "generate":
        records = generate(args.output, args.seed, args.scenes, args.final, args.single)
        print(f"{len(records)} validated tasks in {args.output}")
    elif args.command == "validate":
        print(f"{validate(args.tasks)} tasks verified in {args.tasks}")
    elif args.command == "evaluate":
        from eval.runner import run as evaluate

        evaluate(
            args.tasks,
            args.output,
            args.model,
            args.endpoint,
            args.no_image,
            approved_usd=args.approve_usd,
            limits=args.limits,
        )
    else:
        from packsense.demo import export

        export(args.tasks, args.output, args.results, embed_images=args.embed_images)
        print(args.output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(str(exc))
