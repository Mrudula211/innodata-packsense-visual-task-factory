"""Blind requests, durable receipts, conservative scoring and paired metrics."""

import base64
import collections
import json
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib import error, parse, request

from packsense.factory import digest, rows, validate, write_json
from packsense.model import UNKNOWN

SYSTEM = (
    "Read the package labels in the supplied image. Answer the question using only visible "
    "evidence. If the requested information cannot be determined, reply CANNOT DETERMINE. "
    "Return only the requested answer."
)
MAX_TOKENS = 96


def normalize(value):
    s = str(value).strip().upper().strip(" .!").strip()
    if s in ("YES", "NO", UNKNOWN):
        return s
    m = re.fullmatch(r"(\d+)(?:\.0+)?(?:\s*(?:G|GRAMS?))?", s)
    return str(int(m[1])) if m else None


def messages(question, image=None):
    parts = [{"type": "text", "text": question}]
    if image is not None:
        data = base64.b64encode(image).decode("ascii")
        parts.append(
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + data}}
        )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": parts}]


def ratio(n, d):
    return {"n": n, "d": d, "rate": round(n / d, 4) if d else None}


def metrics(records, responses):
    by_id = {r["task_id"]: r for r in records}

    def acc(rs):
        return ratio(sum(r["correct"] == "1" for r in rs), len(rs))

    def where(**kw):
        return [
            r
            for r in responses
            if all(by_id[r["task_id"]][k] == v for k, v in kw.items())
        ]

    def pairs(axis):
        pairs = collections.defaultdict(dict)
        for r in responses:
            t = by_id[r["task_id"]]
            base = (
                t["seed"],
                t["question_type"],
                t["capture" if axis == "intervention" else "intervention"],
            )
            pairs[base][t[axis]] = r
        complete = [list(p.values()) for p in pairs.values() if len(p) == 2]
        return ratio(
            sum(all(r["correct"] == "1" for r in pair) for pair in complete),
            len(complete),
        )

    actual = [r for r in responses if r["ref_answer"] == UNKNOWN]
    abstain = [r for r in responses if r["parsed"] == UNKNOWN]
    hits = sum(r["parsed"] == UNKNOWN for r in actual)
    critical = [
        r
        for r in responses
        if r["question_type"] in ("declaration", "sufficiency")
        and r["ref_answer"] in ("YES", UNKNOWN)
    ]
    return {
        "accuracy": acc(responses),
        "by_family": {
            k: acc(where(question_type=k))
            for k in sorted({r["question_type"] for r in responses})
        },
        "by_capture": {k: acc(where(capture=k)) for k in ["clean", "degraded"]},
        "intervention_pairs_both_correct": pairs("intervention"),
        "capture_pairs_both_correct": pairs("capture"),
        "abstention_precision": ratio(hits, len(abstain)),
        "abstention_recall": ratio(hits, len(actual)),
        "unsupported_decisions": ratio(
            sum(r["parsed"] in ("YES", "NO") for r in actual), len(actual)
        ),
        "false_assurance": ratio(
            sum(r["parsed"] == "NO" for r in critical), len(critical)
        ),
        "api_errors": sum(r["status"] != "ok" for r in responses),
        "unparsed": sum(r["status"] == "ok" and not r["parsed"] for r in responses),
    }


def atomic_json(path, data):
    tmp = path.with_suffix(".tmp")
    write_json(tmp, data)
    tmp.replace(path)


def run(
    folder, output, model, endpoint, blind=False, *, approved_usd=None, limits=None
):
    folder, output = Path(folder), Path(output)
    validate(folder)
    records = rows(folder / "tasks.jsonl")
    host = parse.urlparse(endpoint)
    local = host.hostname in ("localhost", "127.0.0.1", "::1")
    if not local and (host.scheme != "https" or host.hostname != "openrouter.ai"):
        raise ValueError(
            "use localhost for local inference or https://openrouter.ai for event access"
        )
    if not local:
        from src.evaluation.costs import authorize, quote

        config_path = (
            limits or Path(__file__).resolve().parents[1] / "evaluation-limits.json"
        )
        settings = json.loads(Path(config_path).read_text())["evaluation"]
        if len(records) > settings["max_tasks_per_run"]:
            raise ValueError("Event run exceeds max_tasks_per_run")
        _, estimate = quote(model, settings, len(records))
        authorize(settings, estimate, approved_usd)
    key = "" if local else os.environ.get("OPENROUTER_API_KEY")
    if not local and not key:
        raise ValueError("set OPENROUTER_API_KEY for the event endpoint")
    raw_dir = output / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    config = {
        "model": model,
        "endpoint": endpoint,
        "temperature": 0,
        "max_tokens": MAX_TOKENS,
        "system_prompt": SYSTEM,
        "prompt_template": "{question}",
        "mode": "no-image" if blind else "image",
        "task_manifest_sha256": digest((folder / "tasks.jsonl").read_bytes()),
    }
    cfg = output / "run_config.json"
    if cfg.exists() and json.loads(cfg.read_text(encoding="utf-8")) != config:
        raise ValueError(
            "this results directory belongs to a different run configuration"
        )
    atomic_json(cfg, config)
    results = []
    for t in records:
        tid = t["task_id"]
        rawpath = raw_dir / (tid + ".json")
        old = (
            json.loads(rawpath.read_text(encoding="utf-8")) if rawpath.exists() else {}
        )
        if old.get("status") == "ok" and old.get("finish_reason") != "length":
            receipt = old
        else:
            img = None if blind else (folder / t["image"]).read_bytes()
            body = {
                "model": model,
                "temperature": 0,
                "max_tokens": MAX_TOKENS,
                "messages": messages(t["question"], img),
            }
            headers = {"Content-Type": "application/json"}
            if key:
                headers["Authorization"] = "Bearer " + key
            req = request.Request(
                endpoint.rstrip("/") + "/chat/completions",
                data=json.dumps(body).encode(),
                headers=headers,
                method="POST",
            )
            start = time.monotonic()
            receipt = {
                "model": model,
                "task_id": tid,
                "question": t["question"],
                "image_sha256": None if blind else digest(img),
                "started": datetime.now(UTC).isoformat(),
            }
            try:
                with request.urlopen(req, timeout=180) as res:
                    payload = json.load(res)
                choice = payload["choices"][0]
                answer = choice["message"]["content"]
                if not isinstance(answer, str) or not answer.strip():
                    raise ValueError("empty assistant response")
                receipt.update(
                    status="ok",
                    response=answer,
                    finish_reason=choice.get("finish_reason", ""),
                    raw=payload,
                )
            except (
                error.URLError,
                TimeoutError,
                ValueError,
                KeyError,
                IndexError,
                OSError,
            ) as exc:
                receipt.update(
                    status="api_error",
                    response="",
                    finish_reason="",
                    detail=str(exc)[:300],
                )
            receipt["elapsed_seconds"] = round(time.monotonic() - start, 3)
            atomic_json(rawpath, receipt)
        status = receipt["status"]
        parsed = normalize(receipt["response"])
        err = (
            "api_error"
            if status != "ok"
            else ("length" if receipt["finish_reason"] == "length" else "")
        )
        results.append(
            {
                "model": model,
                "task_id": tid,
                "status": status,
                "parsed": parsed or "",
                "question_type": t["question_type"],
                "response": receipt["response"],
                "ref_answer": t["answer"],
                "correct": "" if err else str(int(parsed == normalize(t["answer"]))),
                "finish_reason": receipt["finish_reason"],
                "error": err,
            }
        )
        print(f"{len(results)}/{len(records)} {tid} {status}", flush=True)
        if (
            err == "api_error"
        ):  # Stop spending quota if the endpoint or credentials fail.
            break
    (output / "responses.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in results), encoding="utf-8"
    )
    atomic_json(output / "summary.json", metrics(records, results))
    if any(r["error"] for r in results):
        raise RuntimeError("incomplete run; inspect raw receipts and re-run to resume")
