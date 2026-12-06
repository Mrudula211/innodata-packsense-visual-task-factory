"""Blind multimodal inference with durable raw receipts.

The model receives only re-encoded image pixels and the question text: no task id, seed,
file name, metadata or reference answer. Replies are joined to references after inference.
Works with OpenRouter (the event endpoint) or any local OpenAI-compatible server such as
llama.cpp's ``llama-server``.
"""

import base64
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib import error, parse, request

from PIL import Image

from packsense.factory import digest, rows, validate, write_json
from packsense.model import UNKNOWN
from packsense.render import encode

OPENROUTER = "https://openrouter.ai/api/v1"
DEFAULT_MODELS = ("qwen/qwen3-vl-8b-instruct", "google/gemini-3-flash-preview")
TEMPERATURE = 0
MAX_TOKENS = 4096
RETRIES = 3
SYSTEM = (
    "You are reading photographs of product packaging. Answer only from evidence that is "
    "visible in the image. If the information needed to answer is hidden or not printed, "
    "the correct answer is CANNOT DETERMINE."
)
PROMPT_TEMPLATE = (
    "{question}\n\n"
    "You may reason briefly. End your reply with one final line of the form\n"
    "ANSWER: <your answer>"
)


def slug(model):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model)


def normalize(value):
    """Map a final answer to the canonical form used by the references, or None."""
    s = str(value).strip().upper().replace("**", "")
    s = re.sub(r"^(?:FINAL\s+)?ANSWER\s*[:\-]\s*", "", s).strip(" .!`*\"'")
    if s in ("YES", "NO", UNKNOWN):
        return s
    if re.fullmatch(r"CANNOT\s+(?:BE\s+)?DETERMINED?", s):
        return UNKNOWN
    m = re.fullmatch(r"(?:PACK\s+)?([ABC])(?:\s*\(.*\))?", s)
    if m:
        return m[1]
    m = re.fullmatch(r"(\d+)(?:\.0+)?(?:\s*(?:G|GRAMS?)(?:\s+OF\s+(?:TOTAL\s+)?SUGARS?)?)?", s)
    return str(int(m[1])) if m else None


def final_answer(text):
    """Take the last ``ANSWER:`` line; fall back to a one-line reply."""
    hits = re.findall(r"(?im)^\W*(?:final\s+)?answer\s*[:\-]\s*(.+?)\s*$", text or "")
    if hits:
        return normalize(hits[-1])
    lines = [ln for ln in (text or "").strip().splitlines() if ln.strip()]
    return normalize(lines[-1]) if len(lines) == 1 else None


def messages(question, image=None):
    parts = [{"type": "text", "text": PROMPT_TEMPLATE.format(question=question)}]
    if image is not None:
        data = base64.b64encode(image).decode("ascii")
        parts.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + data}})
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": parts}]


def blind_png(path, expected_sha):
    """Re-encode from verified pixels: no file name, text chunks or metadata reach the model."""
    with Image.open(path) as im:
        rgb = im.convert("RGB")
    if digest(rgb.tobytes()) != expected_sha:
        raise ValueError("image differs from validated pixels")
    return encode(rgb)


def call(endpoint, key, model, msgs, max_tokens):
    body = {"model": model, "temperature": TEMPERATURE, "max_tokens": max_tokens, "messages": msgs}
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = request.Request(
        endpoint.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode(),
        headers=headers,
        method="POST",
    )
    with request.urlopen(req, timeout=300) as res:
        return json.load(res)


def ask(task, image, endpoint, key, model, max_tokens, rawpath):
    """One request with bounded retries; the receipt is written atomically and reused."""
    if rawpath.exists():
        old = json.loads(rawpath.read_text(encoding="utf-8"))
        if old.get("status") == "ok" and old.get("finish_reason") != "length":
            return old
    receipt = {
        "model": model,
        "task_id": task["task_id"],
        "prompt": PROMPT_TEMPLATE.format(question=task["question"]),
        "image_sha256": digest(image) if image else None,
        "started": datetime.now(timezone.utc).isoformat(),
        "attempts": [],
    }
    start = time.monotonic()
    for attempt in range(RETRIES + 1):
        try:
            payload = call(endpoint, key, model, messages(task["question"], image), max_tokens)
            choice = payload["choices"][0]
            answer = choice["message"].get("content")
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("empty assistant response")
            receipt.update(
                status="ok",
                response=answer,
                finish_reason=choice.get("finish_reason") or "",
                served_model=payload.get("model", model),
                usage=payload.get("usage"),
                raw=payload,
            )
            break
        except (error.URLError, TimeoutError, ValueError, KeyError, IndexError, OSError) as exc:
            detail = str(exc)[:300]
            if isinstance(exc, error.HTTPError):
                detail += " " + exc.read().decode("utf-8", "replace")[:300]
            receipt["attempts"].append(detail)
            receipt.update(status="api_error", response="", finish_reason="", detail=detail)
            if attempt < RETRIES:
                time.sleep(min(30, 2 ** attempt * 2))
    receipt["elapsed_seconds"] = round(time.monotonic() - start, 3)
    tmp = rawpath.with_suffix(".tmp")
    write_json(tmp, receipt)
    tmp.replace(rawpath)
    return receipt


def row(task, model, receipt):
    status = receipt["status"]
    finish = receipt.get("finish_reason", "")
    err = "api_error" if status != "ok" else ("length" if finish == "length" else "")
    parsed = final_answer(receipt.get("response", "")) if not err else None
    ref = normalize(task["answer"])
    return {
        "model": model,
        "task_id": task["task_id"],
        "status": status,
        "parsed": parsed or "",
        "question_type": task["question_type"],
        "response": receipt.get("response", ""),
        "ref_answer": task["answer"],
        "correct": "" if err else str(int(parsed == ref)),
        "finish_reason": finish,
        "error": err,
    }


def run(folder, output, models=DEFAULT_MODELS, endpoint=OPENROUTER, *, blind=False,
        max_tokens=MAX_TOKENS, workers=4, limit=None):
    """Validate the task folder, query every model on every task, and write responses.jsonl."""
    folder, output = Path(folder), Path(output)
    validate(folder)
    tasks = rows(folder / "tasks.jsonl")[:limit]
    host = parse.urlparse(endpoint).hostname
    local = host in ("localhost", "127.0.0.1", "::1", "host.docker.internal")
    key = None if local else os.environ.get("OPENROUTER_API_KEY")
    if not local and not key:
        raise ValueError("set OPENROUTER_API_KEY (docker run -e OPENROUTER_API_KEY ...)")
    output.mkdir(parents=True, exist_ok=True)
    config = {
        "models": list(models),
        "endpoints": {m: endpoint for m in models},
        "temperature": TEMPERATURE,
        "max_tokens": max_tokens,
        "retries": RETRIES,
        "system_prompt": SYSTEM,
        "prompt_template": PROMPT_TEMPLATE,
        "answer_extraction": "last line starting with ANSWER:, normalised (see eval/runner.py)",
        "input": "question text only (no image)" if blind else "re-encoded PNG pixels + question text",
        "task_manifest_sha256": digest((folder / "tasks.jsonl").read_bytes()),
        "tasks": len(tasks),
    }
    cfg = output / "run_config.json"
    if cfg.exists():
        old = json.loads(cfg.read_text(encoding="utf-8"))
        old_models = old.pop("models")
        old.pop("model_notes", None)
        # Models may be served from different endpoints; everything else must match.
        old_endpoints = old.pop("endpoints", None) or {m: old.get("endpoint") for m in old_models}
        old.pop("endpoint", None)
        if {k: v for k, v in config.items() if k not in ("models", "endpoints")} != old:
            raise ValueError("this results directory belongs to a different run configuration")
        config["models"] = list(dict.fromkeys(old_models + list(models)))
        config["endpoints"] = {**old_endpoints, **config["endpoints"]}
    write_json(cfg, config)
    images = {t["task_id"]: None if blind else blind_png(folder / t["image"], t["pixel_sha256"]) for t in tasks}
    for model in models:
        raw = output / "raw" / slug(model)
        raw.mkdir(parents=True, exist_ok=True)

        def one(t, model=model, raw=raw):
            receipt = ask(t, images[t["task_id"]], endpoint, key, model, max_tokens, raw / (t["task_id"] + ".json"))
            print(f"{model} {t['task_id']} {receipt['status']}", flush=True)
            return receipt

        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(one, tasks))
    return collect(folder, output)


def collect(folder, output):
    """Rebuild responses.jsonl from the raw receipts of every model in run_config.json."""
    folder, output = Path(folder), Path(output)
    config = json.loads((output / "run_config.json").read_text(encoding="utf-8"))
    tasks = rows(folder / "tasks.jsonl")[: config["tasks"]]
    results = []
    for model in config["models"]:
        for t in tasks:
            path = output / "raw" / slug(model) / (t["task_id"] + ".json")
            if path.exists():
                results.append(row(t, model, json.loads(path.read_text(encoding="utf-8"))))
    (output / "responses.jsonl").write_text("".join(json.dumps(r) + "\n" for r in results), encoding="utf-8")
    errors = [r for r in results if r["error"]]
    (output / "errors.jsonl").write_text("".join(json.dumps(r) + "\n" for r in errors), encoding="utf-8")
    return results
