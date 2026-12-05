"""Run a bounded PACKSENSE evaluation or inspect a deployment without inference."""

import argparse
import json
from pathlib import Path

from .providers.albef import ALBEFVQA
from .providers.ocr import TesseractOCR
from .providers.base import Mock
from .providers.bedrock_provider import BedrockVision
from .providers.groq_provider import GroqVision
from .providers.huggingface_qwen import QwenVL
from .providers.huggingface_smolvlm import SmolVLM
from .runner import FAILED, SKIPPED, preflight, quote, run

PROVIDERS = {
    p.name: p for p in (SmolVLM, QwenVL, GroqVision, BedrockVision, TesseractOCR, ALBEFVQA, Mock)
}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["check", "quote", "run"])
    cli.add_argument("provider", choices=PROVIDERS)
    cli.add_argument(
        "--blank-image",
        action="store_true",
        help="use a white image of identical dimensions for every question",
    )
    cli.add_argument("--tasks", type=Path, default=Path("tasks/final"))
    cli.add_argument("--output", type=Path)
    cli.add_argument("--count", type=int, default=5)
    cli.add_argument("--config", type=Path, default=Path("evaluation-limits.json"))
    cli.add_argument("--approve-usd", type=float)
    args = cli.parse_args()
    provider = PROVIDERS[args.provider]()
    settings = json.loads(args.config.read_text())["evaluation"]
    if not 0 < args.count <= settings["max_tasks_per_run"]:
        cli.error("count outside configured limits")
    if args.action == "check":
        reason = preflight(provider)
        print(reason or "Available")
        return int(bool(reason))
    if args.action == "quote":
        if not provider.paid:
            cli.error("quote applies to hosted providers")
        print(
            f"Maximum estimated USD for {args.count} requests: {quote(provider.model_id, settings, args.count)[1]:.8f}"
        )
        return 0
    if not args.output:
        cli.error("run requires a fresh --output directory")
    report = run(
        args.tasks,
        args.output,
        provider,
        settings,
        args.count,
        args.approve_usd,
        blank_image=args.blank_image,
    )
    print(json.dumps(report, indent=2))
    return int(any(s in report["statuses"] for s in (FAILED, SKIPPED)))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc))
