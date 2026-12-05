"""Validate a frozen selection, collect blind replies, then score them independently."""

import json
from io import BytesIO
import time
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from statistics import mean

from PIL import Image

from eval.runner import atomic_json, metrics, normalize, ratio
from packsense.factory import digest, validate
from packsense.render import encode
from packsense.model import make_case, reference
from .providers.base import Unavailable
from .costs import authorize, cost, quote

REAL = "REAL_MODEL_EVALUATION"
MOCK = "MOCK_EVALUATION"
FAILED = "FAILED_EVALUATION"
SKIPPED = "SKIPPED_EVALUATION"


def prepare(folder, count):
    manifest = folder / "tasks.jsonl"
    snapshot = manifest.read_bytes()
    validate(folder)
    if snapshot != manifest.read_bytes():
        raise ValueError("Task manifest changed during validation")
    tasks = [json.loads(line) for line in snapshot.splitlines() if line.strip()]
    if count > len(tasks):
        raise ValueError("Requested more tasks than the validated manifest contains")
    # Freeze one representative of each family, then include the earliest remaining twin.
    first = {}
    for i, t in enumerate(tasks):
        family = t["question_type"]
        if family == "sufficiency" and t["intervention"]:
            if family not in first or not tasks[first[family]]["intervention"]:
                first[family] = i
        else:
            first.setdefault(family, i)
    indices = list(first.values()) + [
        i for i in range(len(tasks)) if i not in first.values()
    ]
    selected = [tasks[i] for i in indices[:count]]
    inputs = []
    for t in selected:
        with Image.open(folder / t["image"]) as im:
            rgb = im.convert("RGB")
            pixels = rgb.tobytes()
            if digest(pixels) != t["pixel_sha256"]:
                raise ValueError("Image differs from validated pixels")
            # Rebuild from pixels: no filename, EXIF, text chunks or audit data.
            inputs.append(
                (encode(Image.frombytes("RGB", rgb.size, pixels)), t["question"])
            )
    return selected, inputs, digest(snapshot)


def preflight(provider):
    try:
        provider.validate_configuration()
        provider.validate_image_support()
    except Unavailable as exc:
        return str(exc)
    except Exception as exc:
        # SDK exception messages can contain headers, credentials or request bodies.
        return f"Provider preflight failed ({type(exc).__name__})"
    return None


def summarize(tasks, receipts):
    scored = []
    for task, row in zip(tasks, receipts, strict=True):
        if row["status"] == SKIPPED:
            continue
        scored.append(
            dict(
                task_id=task["task_id"],
                question_type=task["question_type"],
                ref_answer=task["answer"],
                parsed=row["normalized_answer"],
                correct=str(int(row["correct"] is True)),
                status="ok" if row["status"] != FAILED else "error",
            )
        )
    summary = metrics(tasks, scored)
    discrimination = []
    for t, row in zip(tasks, receipts, strict=True):
        if row["status"] == SKIPPED or t["question_type"] == "sufficiency":
            continue
        spec = make_case(t["seed"], t["question_type"], t["intervention"])
        distractor = dict(spec, target="A" if spec["target"] == "B" else "B")
        if reference(distractor) != t["answer"]:
            discrimination.append(row["correct"] is True)
    attempted = [r for r in receipts if r["status"] != SKIPPED]
    summary.update(
        cross_panel_reasoning_accuracy=summary["by_family"].get(
            "nutrition", ratio(0, 0)
        ),
        product_discrimination_accuracy=ratio(sum(discrimination), len(discrimination)),
        response_failure_rate=ratio(
            sum(
                r["status"] == FAILED or r["normalized_answer"] is None
                for r in attempted
            ),
            len(attempted),
        ),
        average_latency_seconds=(
            mean(r["latency_seconds"] for r in attempted) if attempted else None
        ),
        statuses=dict(Counter(r["status"] for r in receipts)),
    )
    for key in ("input_tokens", "output_tokens", "estimated_cost_usd"):
        values = [r[key] for r in attempted]
        summary[key] = (
            sum(values) if values and all(v is not None for v in values) else None
        )
        summary["known_" + key] = sum(v for v in values if v is not None)
    return summary


def run(
    folder, output, provider, settings, count=5, approved_usd=None, *, blank_image=False
):
    if type(count) is not int or not 0 < count <= settings["max_tasks_per_run"]:
        raise ValueError("Task count exceeds configured range")
    if settings["max_retries"] != 0 or settings["require_cost_approval"] is not True:
        raise ValueError("This runner requires explicit approval and zero retries")
    tasks, inputs, fingerprint = prepare(Path(folder), count)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    reason = None
    rates = estimate = None
    if provider.paid:
        try:
            rates, estimate = quote(provider.model_id, settings, count)
            authorize(settings, estimate, approved_usd)
        except Unavailable as exc:
            reason = str(exc)
    if rates:
        provider.reviewed_vision = (
            rates.get("vision_verified_on") == date.today().isoformat()
        )
    reason = reason or preflight(provider)
    if (
        not reason
        and rates
        and hasattr(provider, "region")
        and rates.get("region") != provider.region
    ):
        reason = "Price region differs from invocation region"
    if provider.paid:
        provider.remaining = 0 if reason else count
    metadata = dict(
        **provider.get_model_metadata(),
        input_mode="blank-image" if blank_image else "image",
    )
    atomic_json(
        output / "run.json",
        dict(
            **metadata,
            manifest_sha256=fingerprint,
            task_ids=[t["task_id"] for t in tasks],
            max_tasks=settings["max_tasks_per_run"],
            save_raw_responses=settings["save_raw_responses"],
            estimate_usd=estimate,
            approved_usd=approved_usd,
            preflight=reason,
        ),
    )
    receipts = []
    for task, (image, question) in zip(tasks, inputs, strict=True):
        if blank_image:
            with Image.open(BytesIO(image)) as source:
                image = encode(Image.new("RGB", source.size, "white"))
        row = dict(
            input_png_sha256=digest(image),
            **metadata,
            task_id=task["task_id"],
            pixel_sha256=task["pixel_sha256"],
            timestamp=datetime.now(UTC).isoformat(),
            status=SKIPPED,
            raw_response=None,
            normalized_answer=None,
            latency_seconds=None,
            input_tokens=None,
            output_tokens=None,
            estimated_cost_usd=None,
            correct=None,
            error=reason,
        )
        if not reason:
            started = time.perf_counter()
            try:
                reply = provider.evaluate(image, question)
                row.update(
                    raw_response=reply.text if settings["save_raw_responses"] else None,
                    input_tokens=reply.input_tokens,
                    output_tokens=reply.output_tokens,
                    estimated_cost_usd=cost(
                        rates, reply.input_tokens, reply.output_tokens
                    ),
                )
                if settings["save_raw_responses"] and reply.observed_text is not None:
                    row["observed_text"] = reply.observed_text
                if (
                    not isinstance(reply.text, str)
                    or not reply.text.strip()
                    or reply.truncated
                ):
                    row.update(
                        status=FAILED,
                        error="truncated" if reply.truncated else "empty reply",
                    )
                else:
                    row.update(
                        status=MOCK if provider.mock else REAL,
                        normalized_answer=normalize(reply.text),
                    )
            except Exception as exc:
                row.update(
                    status=FAILED, error=f"Inference failed ({type(exc).__name__})"
                )
            finally:
                row["latency_seconds"] = time.perf_counter() - started
            if row["status"] == FAILED:
                reason = "Stopped after failed request"
        receipts.append(row)
        atomic_json(output / "receipts.json", receipts)
    if provider.paid:
        provider.remaining = 0
    # Only the evaluator joins the private references after collecting all replies.
    references = []
    for task, row in zip(tasks, receipts, strict=True):
        references.append(
            dict(
                task_id=task["task_id"],
                expected_answer=task["answer"],
                question_family=task["question_type"],
                capture=task["capture"],
            )
        )
        if row["status"] in (REAL, MOCK):
            row["correct"] = row["normalized_answer"] == normalize(task["answer"])
            if not row["correct"]:
                row["error"] = (
                    "answer mismatch"
                    if row["normalized_answer"]
                    else "unparseable answer"
                )
    atomic_json(output / "references.json", references)
    atomic_json(output / "receipts.json", receipts)
    summary = dict(**metadata, **summarize(tasks, receipts))
    atomic_json(output / "summary.json", summary)
    return summary
