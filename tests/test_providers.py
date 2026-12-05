import base64
import io
from importlib.util import find_spec
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock as Spy, patch

from PIL import Image
from packsense.factory import derive
from src.evaluation.providers.base import Mock, Reply, Unavailable
from src.evaluation.providers.bedrock_provider import BedrockVision
from src.evaluation.providers.groq_provider import GroqVision
from src.evaluation.runner import FAILED, MOCK, SKIPPED, run, quote

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = json.loads((ROOT / "evaluation-limits.json").read_text())["evaluation"]


class ProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "results"

    def test_blind_smoke_matches_independently_regenerated_inputs(self):
        provider = Mock()
        with patch.object(provider, "evaluate", wraps=provider.evaluate) as spy:
            report = run(ROOT / "tasks/final", self.out, provider, SETTINGS)
        self.assertEqual({MOCK: 5}, report["statuses"])
        self.assertEqual(1, report["intervention_pairs_both_correct"]["d"])
        self.assertEqual(1, report["abstention_recall"]["d"])
        records = json.loads((self.out / "receipts.json").read_text())
        refs = json.loads((self.out / "references.json").read_text())
        tasks = {
            t["task_id"]: t
            for t in map(
                json.loads, (ROOT / "tasks/final/tasks.jsonl").read_text().splitlines()
            )
        }
        self.assertEqual(5, spy.call_count)
        for call, receipt, ref in zip(spy.call_args_list, records, refs, strict=True):
            task = tasks[receipt["task_id"]]
            record, _, png = derive(
                task["seed"],
                task["question_type"],
                task["intervention"],
                task["capture"] == "degraded",
            )
            self.assertEqual(call.args, (png, record["question"]))
            self.assertEqual(call.kwargs, {})
            self.assertFalse(Image.open(io.BytesIO(call.args[0])).info)
            self.assertNotIn("expected_answer", receipt)
            self.assertEqual(ref["expected_answer"], record["answer"])

    def test_hosted_serialization_only_transmits_blind_task(self):
        groq, bedrock = GroqVision(), BedrockVision()
        for provider in (groq, bedrock):
            provider.client = Spy()
            with self.assertRaises(Unavailable):
                provider.evaluate(b"pixels", "question")
            provider.remaining = 1
        groq.client.chat.completions.create.return_value = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="NO"), finish_reason="stop"
                )
            ],
            usage=None,
        )
        groq.evaluate(b"pixels", "question")
        parts = groq.client.chat.completions.create.call_args.kwargs["messages"][1][
            "content"
        ]
        self.assertEqual(
            parts,
            [
                {"type": "text", "text": "question"},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": "data:image/png;base64,"
                        + base64.b64encode(b"pixels").decode()
                    },
                },
            ],
        )
        bedrock.target = bedrock.model_id
        bedrock.client.converse.return_value = {
            "output": {"message": {"content": [{"text": "YES"}]}},
            "stopReason": "end_turn",
        }
        bedrock.evaluate(b"pixels", "question")
        self.assertEqual(
            bedrock.client.converse.call_args.kwargs["messages"],
            [
                {
                    "role": "user",
                    "content": [
                        {"image": {"format": "png", "source": {"bytes": b"pixels"}}},
                        {"text": "question"},
                    ],
                }
            ],
        )

    def test_closed_paid_gate_even_with_approval(self):
        p = GroqVision()
        rates = {
            p.model_id: dict(
                input_usd_per_million=1,
                output_usd_per_million=2,
                context_tokens=8192,
                verified_on=date.today().isoformat(),
            )
        }
        settings = dict(SETTINGS, hosted_rates=rates)
        self.assertGreater(quote(p.model_id, settings, 1)[1], 0)
        with patch.object(
            p, "validate_configuration", side_effect=AssertionError
        ), patch.object(p, "request") as api:
            result = run(ROOT / "tasks/final", self.out, p, settings, 1, 1)
        api.assert_not_called()
        self.assertEqual({SKIPPED: 1}, result["statuses"])
        self.assertIsNone(result["accuracy"]["rate"])

    def test_missing_modality_blocks_groq(self):
        p = GroqVision()
        p.model_info = {"id": p.model_id}
        with self.assertRaises(Unavailable):
            p.validate_image_support()

    def test_truncated_reply_persists_usage_and_stops(self):
        p = Mock()
        with patch.object(p, "evaluate", return_value=Reply("YES", 4, 2, True)) as spy:
            result = run(ROOT / "tasks/final", self.out, p, SETTINGS, 2)
        spy.assert_called_once()
        self.assertEqual({FAILED: 1, SKIPPED: 1}, result["statuses"])
        self.assertEqual(result["input_tokens"], 4)
        self.assertEqual(result["response_failure_rate"]["rate"], 1)

    def test_run_limits_and_no_overwrite(self):
        with self.assertRaises(ValueError):
            run(ROOT / "tasks/final", self.out, Mock(), SETTINGS, 6)
        self.assertFalse(self.out.exists())
        self.out.mkdir()
        with self.assertRaises(FileExistsError):
            run(ROOT / "tasks/final", self.out, Mock(), SETTINGS, 1)

    @unittest.skipUnless(find_spec("groq"), "install requirements-hosted.txt")
    def test_sdk_groq_image_request_offline(self):
        import httpx
        from groq import Groq

        def respond(request):
            self.assertEqual(
                str(request.url), "https://api.groq.com/openai/v1/chat/completions"
            )
            body = json.loads(request.content)
            self.assertEqual(body["model"], GroqVision.model_id)
            self.assertEqual(body["messages"][1]["content"][0]["text"], "question")
            return httpx.Response(
                200,
                json={
                    "id": "offline",
                    "model": body["model"],
                    "object": "chat.completion",
                    "created": 0,
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "NO"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 7,
                        "completion_tokens": 1,
                        "total_tokens": 8,
                    },
                },
            )

        p = GroqVision()
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            p.client = Groq(
                api_key="offline-test",
                base_url="https://api.groq.com",
                http_client=client,
                max_retries=0,
            )
            p.remaining = 1
            self.assertEqual(Reply("NO", 7, 1), p.evaluate(b"pixels", "question"))
            with self.assertRaises(Unavailable):
                p.evaluate(b"pixels", "question")

    @unittest.skipUnless(find_spec("boto3"), "install requirements-hosted.txt")
    def test_bedrock_sdk_shape_offline(self):
        import boto3
        from botocore.stub import Stubber
        from eval.runner import MAX_TOKENS

        p = BedrockVision()
        with patch.dict("os.environ", clear=True):
            s = boto3.Session(
                profile_name=None,
                aws_access_key_id="offline-test",
                aws_secret_access_key="offline-test",
                region_name="us-east-1",
            )
            p.client = s.client("bedrock-runtime")
        p.target = p.model_id
        params = {
            "modelId": p.model_id,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"image": {"format": "png", "source": {"bytes": b"pixels"}}},
                        {"text": "question"},
                    ],
                }
            ],
            "inferenceConfig": {"maxTokens": MAX_TOKENS, "temperature": 0},
        }
        with Stubber(p.client) as stub:
            stub.add_response(
                "converse",
                {
                    "output": {
                        "message": {"role": "assistant", "content": [{"text": "NO"}]}
                    },
                    "stopReason": "end_turn",
                    "usage": {"inputTokens": 7, "outputTokens": 1, "totalTokens": 8},
                    "metrics": {"latencyMs": 1},
                },
                params,
            )
            p.remaining = 1
            self.assertEqual(Reply("NO", 7, 1), p.evaluate(b"pixels", "question"))

    def test_budget_requires_explicit_finite_approval(self):
        from src.evaluation.costs import authorize

        enabled = dict(SETTINGS, enable_paid_inference=True)
        for value in (None, -1, 0.01, float("nan"), float("inf")):
            with self.assertRaises(Unavailable):
                authorize(enabled, 0.1, value)
        authorize(enabled, 0.1, 0.1)

    def test_valid_png_with_private_text_chunk_is_sanitized(self):
        from PIL.PngImagePlugin import PngInfo
        from packsense.factory import digest, generate
        from src.evaluation.runner import prepare

        dataset = self.out.parent / "tagged"
        (task,) = generate(dataset, single=True)
        path = dataset / task["image"]
        info = PngInfo()
        info.add_text("evaluator", "private-reference-sentinel")
        with Image.open(path) as im:
            tagged = im.copy()
        tagged.save(path, pnginfo=info)
        audit = dataset / "data" / (task["task_id"] + ".json")
        updated = json.loads(audit.read_text())
        updated["png_sha256"] = digest(path.read_bytes())
        audit.write_text(json.dumps(updated))
        _, [(png, question)], _ = prepare(dataset, 1)
        self.assertIn(b"private-reference-sentinel", path.read_bytes())
        self.assertNotIn(b"private-reference-sentinel", png)
        self.assertFalse(Image.open(io.BytesIO(png)).info)
        self.assertEqual(task["question"], question)
