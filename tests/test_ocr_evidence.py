import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from packsense.demo import review_replies
from packsense.factory import generate
from src.evaluation.providers.base import Mock
from src.evaluation.providers.ocr import read_answer
from src.evaluation.runner import run


class OpticalEvidenceTests(unittest.TestCase):
    def test_identity_binding_and_missing_declaration(self):
        question = "Does the Contains line on Pack A list soy?"
        left = "PACK B 4 servings per pack\nContains SOY"
        right = "PACKA 5 servings per pack\nShared facility SOY\nContains MILK"
        self.assertEqual("NO", read_answer([left, right], question))
        self.assertEqual("NO", read_answer([right, left], question))
        self.assertEqual(
            "CANNOT DETERMINE",
            read_answer([left, right.split("Contains")[0]], question),
        )
        self.assertEqual("CANNOT DETERMINE", read_answer([right, right], question))
        self.assertEqual("CANNOT DETERMINE", read_answer(["", ""], question))

    def test_arithmetic_and_storage_read_only_requested_row(self):
        label = "PACK A 4 servings per pack\nFibre 9 g\nTotal sugars 2g\nBefore opening Refrigerate\nAfter opening Cool, dry place"
        self.assertEqual("8", read_answer([label], "How many grams in Pack A?"))
        self.assertEqual(
            "NO",
            read_answer([label], "Does Pack A instruct the reader to refrigerate it?"),
        )

    def test_blank_control_pixels_and_reviewer_dataset_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (task,) = generate(root / "tasks", single=True)
            settings = json.loads(Path("evaluation-limits.json").read_text())[
                "evaluation"
            ]
            provider = Mock()
            with patch.object(provider, "evaluate", wraps=provider.evaluate) as spy:
                run(
                    root / "tasks",
                    root / "result",
                    provider,
                    settings,
                    1,
                    blank_image=True,
                )
            (png, question), _ = spy.call_args
            self.assertEqual(question, task["question"])
            with Image.open(io.BytesIO(png)) as im:
                self.assertEqual(im.getextrema(), ((255, 255),) * 3)
                self.assertFalse(im.info)
            (reply,) = review_replies(root / "tasks", root / "result")[task["task_id"]]
            self.assertEqual(reply["mode"], "blank-image")
            self.assertEqual(reply["status"], "MOCK_EVALUATION")
            generate(root / "other", seed=99, single=True)
            with self.assertRaisesRegex(ValueError, "different task manifest"):
                review_replies(root / "other", root / "result")
