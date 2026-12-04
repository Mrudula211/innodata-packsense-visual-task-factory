import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from eval.runner import messages, metrics, normalize
from packsense.factory import derive, generate, rows, validate, validate_pairs
from packsense.model import alternative_secret, make_case, question, reference
from packsense.render import draw_scene
from validate.evidence import inspect


class FactoryTests(unittest.TestCase):
    def test_determinism_and_semantic_balance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = generate(root / "a", 101, 4)
            self.assertEqual(a, generate(root / "b", 101, 4))
            for file in (root / "a").rglob("*"):
                if file.is_file():
                    self.assertEqual(
                        file.read_bytes(),
                        (root / "b" / file.relative_to(root / "a")).read_bytes(),
                    )
            self.assertEqual(16, validate(root / "a"))
            self.assertEqual(
                {"YES", "NO"},
                {r["answer"] for r in a if r["question_type"] == "declaration"},
            )

    def test_different_output_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "set"
            first = generate(dest, 22, single=True)
            with self.assertRaisesRegex(ValueError, "different contents"):
                generate(dest, 23, single=True)
            self.assertEqual(first, rows(dest / "tasks.jsonl"))

    def test_rejects_modified_answer_manifest_and_image(self):
        for field in ("answer", "manifest", "image"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "set"
                (r,) = generate(dest, single=True)
                if field == "answer":
                    r["answer"] += 1
                    (dest / "tasks.jsonl").write_text(json.dumps(r), encoding="utf-8")
                elif field == "manifest":
                    p = next((dest / "data").glob("*.json"))
                    d = json.loads(p.read_text(encoding="utf-8"))
                    d["spec"]["target"] = "X"
                    p.write_text(json.dumps(d), encoding="utf-8")
                else:
                    p = dest / r["image"]
                    Image.new("RGB", (1200, 788)).save(p)
                with self.assertRaises(ValueError):
                    validate(dest)

    def test_rejects_erased_strokes(self):
        s = make_case(42, "nutrition", False)
        im, fields, seals = draw_scene(s, False)
        val = next(
            f for f in fields if f["pack"] == s["target"] and f["key"] == "sugar"
        )
        ImageDraw.Draw(im).rectangle(val["box"], fill="white")
        with self.assertRaisesRegex(ValueError, "glyph mismatch"):
            inspect(im, fields, seals, question(s))

    def test_rejects_partial_and_fictitious_masks(self):
        s = make_case(98, "sufficiency", True)
        im, fields, masks = draw_scene(s, False)
        l, t, _r, b = masks[0]
        with self.assertRaisesRegex(ValueError, "partial"):
            inspect(im, fields, [[l, t, l + 35, b]], question(s))
        clear, _, _ = draw_scene(dict(s, seal=None), False)
        with self.assertRaisesRegex(ValueError, "seal missing"):
            inspect(clear, fields, masks, question(s))

    def test_alternate_hidden_fact_is_pixel_identical(self):
        for d in (False, True):
            s = make_case(345, "sufficiency", True)
            other = alternative_secret(s)
            self.assertNotEqual(
                reference(dict(s, seal=None)), reference(dict(other, seal=None))
            )
            self.assertEqual(
                draw_scene(s, d)[0].tobytes(), draw_scene(other, d)[0].tobytes()
            )

    def test_twin_rejects_extra_changed_fact(self):
        records, audits = [], {}
        for changed in (False, True):
            r, a, _ = derive(250, "storage", changed, False)
            records.append(r)
            audits[r["task_id"]] = a
        audits[records[1]["task_id"]]["spec"]["brand"] = "extra change"
        with self.assertRaisesRegex(ValueError, "mutations"):
            validate_pairs(records, audits)


class EvaluationTests(unittest.TestCase):
    def test_strict_scoring(self):
        for raw, expected in [
            ("07 grams.", "7"),
            (" Yes! ", "YES"),
            ("CANNOT DETERMINE", "CANNOT DETERMINE"),
            ("yes or no", None),
            ("12 or 72", None),
            ("Yesterday", None),
            ("2.5", None),
        ]:
            self.assertEqual(expected, normalize(raw))

    def test_blind_request(self):
        msg = messages("Which pack?", b"pixels")
        self.assertEqual(["text", "image_url"], [p["type"] for p in msg[1]["content"]])
        self.assertEqual(
            [{"type": "text", "text": "Which pack?"}],
            messages("Which pack?")[1]["content"],
        )
        self.assertNotIn("task_id", str(msg))
        self.assertNotIn("seed", str(msg))

    def test_abstention_and_false_assurance_denominators(self):
        ts = [
            {
                "task_id": str(i),
                "seed": 4,
                "question_type": "sufficiency",
                "intervention": bool(i % 2),
                "capture": "clean" if i < 2 else "degraded",
            }
            for i in range(4)
        ]
        rs = [
            {
                "task_id": str(i),
                "question_type": "sufficiency",
                "ref_answer": ref,
                "parsed": pred,
                "correct": str(int(ref == pred)),
                "status": "ok",
            }
            for i, (ref, pred) in enumerate(
                [
                    ("YES", "YES"),
                    ("CANNOT DETERMINE", "NO"),
                    ("YES", "CANNOT DETERMINE"),
                    ("CANNOT DETERMINE", "CANNOT DETERMINE"),
                ]
            )
        ]
        summary = metrics(ts, rs)
        self.assertEqual(0.5, summary["accuracy"]["rate"])
        self.assertEqual(0.5, summary["abstention_precision"]["rate"])
        self.assertEqual(0.5, summary["abstention_recall"]["rate"])
        self.assertEqual(0.25, summary["false_assurance"]["rate"])
        self.assertEqual(0, summary["intervention_pairs_both_correct"]["n"])
