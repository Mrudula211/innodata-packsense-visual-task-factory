import json
import tempfile
import unittest
from pathlib import Path
from src.evaluation.compare import compare


class PairedReportTests(unittest.TestCase):
    def test_different_modes_and_reordered_tasks(self):
        with tempfile.TemporaryDirectory() as tmp:
            left, right = [Path(tmp) / name for name in ("left", "right")]
            for path, mode, ids in (
                (left, "image", [1, 2]),
                (right, "blank-image", [2, 1]),
            ):
                path.mkdir()
                meta = dict(
                    input_mode=mode,
                    model_id="fixture",
                    model_version=None,
                    provider="fixture",
                    manifest_sha256="same",
                )
                (path / "run.json").write_text(json.dumps(dict(**meta, task_ids=ids)))
                rows = [
                    dict(
                        **meta,
                        task_id=i,
                        pixel_sha256=str(i),
                        input_png_sha256=mode,
                        correct=(i == 1 or mode == "image"),
                        status="REAL_MODEL_EVALUATION"
                    )
                    for i in ids
                ]
                (path / "receipts.json").write_text(json.dumps(rows))
            summary = compare(left, right)
            self.assertEqual((summary["both_correct"], summary["left_only"]), (1, 1))
            rows[0]["status"] = "MOCK_EVALUATION"
            (right / "receipts.json").write_text(json.dumps(rows))
            with self.assertRaisesRegex(ValueError, "real-model"):
                compare(left, right)
