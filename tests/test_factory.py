"""Generator, validator and scorer tests, including adversarial corruption of every artefact."""

import collections
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from eval.runner import final_answer, messages, normalize, row
from eval.score import classify, score_model, wilson
from packsense.factory import FINAL, derive, generate, rows, validate, validate_pairs
from packsense.model import (
    FAMILIES,
    PACKS,
    UNKNOWN,
    alternative_secret,
    make_case,
    per_100g,
    question,
    reference,
    total_sugar,
)
from packsense.render import SIZE, draw_design
from validate.evidence import inspect


class GeneratorTests(unittest.TestCase):
    def test_determinism_and_full_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = generate(root / "a", 101, 5)
            self.assertEqual(a, generate(root / "b", 101, 5))
            for file in (root / "a").rglob("*"):
                if file.is_file():
                    self.assertEqual(file.read_bytes(), (root / "b" / file.relative_to(root / "a")).read_bytes())
            self.assertEqual(20, validate(root / "a"))
            self.assertEqual(set(FAMILIES), {r["question_type"] for r in a})

    def test_final_set_is_preregistered_pairs(self):
        self.assertEqual(10, len(FINAL))
        families = collections.Counter(FAMILIES[n % len(FAMILIES)] for n, _, _ in FINAL)
        self.assertEqual({f: 2 for f in FAMILIES}, dict(families))

    def test_answers_are_balanced_across_scenes(self):
        answers = collections.defaultdict(collections.Counter)
        for seed in range(3100, 3140):
            family = FAMILIES[(seed - 3100) % len(FAMILIES)]
            for changed in (False, True):
                spec = make_case(seed, family, changed)
                answers[family][str(reference(spec))] += 1
        self.assertEqual(answers["declaration"]["YES"], answers["declaration"]["NO"])
        self.assertEqual(answers["storage"]["YES"], answers["storage"]["NO"])
        self.assertEqual(8, answers["sufficiency"][UNKNOWN])
        self.assertEqual(3, len([k for k in answers["comparison"] if k in PACKS]))

    def test_comparison_defeats_shortcuts(self):
        for seed in range(3101, 3200, 5):
            for changed in (False, True):
                s = make_case(seed, "comparison", changed)
                ps = s["products"]
                winner = reference(s)
                totals = sorted((total_sugar(p) for p in ps.values()), reverse=True)
                self.assertGreaterEqual(totals[0] - totals[1], 4)
                self.assertNotEqual(winner, max(ps, key=lambda k: ps[k]["sugar"]))
                self.assertNotEqual(winner, max(ps, key=lambda k: per_100g(ps[k]["sugar"], ps[k]["serving_size"])))

    def test_output_directory_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "set"
            first = generate(dest, 22, single=True)
            with self.assertRaisesRegex(ValueError, "different contents"):
                generate(dest, 23, single=True)
            self.assertEqual(first, rows(dest / "tasks.jsonl"))


class ValidatorTests(unittest.TestCase):
    def test_rejects_tampered_answer_manifest_and_image(self):
        for field in ("answer", "manifest", "image"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "set"
                (r,) = generate(dest, 3100, single=True, family="nutrition")
                if field == "answer":
                    r["answer"] += 1
                    (dest / "tasks.jsonl").write_text(json.dumps(r), encoding="utf-8")
                elif field == "manifest":
                    p = next((dest / "data").glob("*.json"))
                    d = json.loads(p.read_text(encoding="utf-8"))
                    d["spec"]["target"] = "C" if d["spec"]["target"] != "C" else "A"
                    p.write_text(json.dumps(d), encoding="utf-8")
                else:
                    Image.new("RGB", SIZE, "white").save(dest / r["image"])
                with self.assertRaises(ValueError):
                    validate(dest)

    def test_rejects_erased_strokes(self):
        s = make_case(3100, "nutrition", False)
        im, fields, seals = draw_design(s)
        value = next(f for f in fields if f["pack"] == s["target"] and f["key"] == "sugar_serving")
        ImageDraw.Draw(im).rectangle(value["box"], fill="white")
        with self.assertRaisesRegex(ValueError, "glyph mismatch"):
            inspect(im, fields, seals, question(s))

    def test_rejects_partial_and_fictitious_seals(self):
        s = make_case(3104, "sufficiency", True)
        im, fields, masks = draw_design(s)
        left, top, _right, bottom = masks[0]
        with self.assertRaisesRegex(ValueError, "partial"):
            inspect(im, fields, [[left, top, left + 35, bottom]], question(s))
        clear, _, _ = draw_design(dict(s, seal=None))
        with self.assertRaisesRegex(ValueError, "seal missing"):
            inspect(clear, fields, masks, question(s))

    def test_concealed_value_is_pixel_identical_for_both_variants(self):
        for seed in (3104, 3109):  # nutrition and declaration sufficiency variants
            s = make_case(seed, "sufficiency", True)
            other = alternative_secret(s)
            self.assertNotEqual(reference(dict(s, seal=None)), reference(dict(other, seal=None)))
            self.assertEqual(draw_design(s)[0].tobytes(), draw_design(other)[0].tobytes())
            record, _, _ = derive(seed, "sufficiency", True, True)
            self.assertEqual(UNKNOWN, record["answer"])
            self.assertTrue(record["checks"]["hidden_alternative_pixel_identical"])

    def test_harmless_seal_keeps_task_answerable(self):
        s = make_case(3104, "sufficiency", False)
        self.assertEqual(s["seal"], "fibre")
        im, fields, masks = draw_design(s)
        answer, _, _ = inspect(im, fields, masks, question(s))
        self.assertEqual(reference(s), answer)
        self.assertIsInstance(answer, int)

    def test_twin_rejects_extra_changed_fact(self):
        records, audits = [], {}
        for changed in (False, True):
            r, a, _ = derive(3103, "storage", changed, False)
            records.append(r)
            audits[r["task_id"]] = a
        audits[records[1]["task_id"]]["spec"]["brand"] = "extra change"
        with self.assertRaisesRegex(ValueError, "mutations"):
            validate_pairs(records, audits)

    def test_degraded_capture_records_its_ladder(self):
        record, audit, _ = derive(3101, "comparison", False, True)
        self.assertEqual("degraded", record["capture"])
        self.assertIn("rejected_attempts", audit["capture"])
        self.assertGreaterEqual(record["checks"]["min_glyph_iou"], 0.73)


class EvaluationTests(unittest.TestCase):
    def test_answer_extraction(self):
        for raw, expected in [
            ("Reasoning...\nANSWER: 07 grams", "7"),
            ("**Answer:** Pack B", "B"),
            ("Final answer: cannot be determined", UNKNOWN),
            ("ANSWER: yes", "YES"),
            ("A", "A"),
            ("It could be 12 or 72", None),
            ("ANSWER: 2.5", None),
            ("ANSWER: 12\nmore text\nANSWER: 40 g", "40"),
        ]:
            self.assertEqual(expected, final_answer(raw), raw)
        self.assertEqual("120", normalize("120 grams of total sugars"))

    def test_request_is_blind(self):
        msg = messages("Which pack?", b"pixels")
        self.assertEqual(["text", "image_url"], [p["type"] for p in msg[1]["content"]])
        self.assertNotIn("task_id", json.dumps(msg))
        self.assertNotIn("seed", json.dumps(msg))
        self.assertEqual(["text"], [p["type"] for p in messages("Which pack?")[1]["content"]])

    def test_truncated_reply_is_an_error_not_a_wrong_answer(self):
        task = {"task_id": "t", "question_type": "nutrition", "answer": 30}
        r = row(task, "m/x", {"status": "ok", "response": "Thinking", "finish_reason": "length"})
        self.assertEqual(("length", ""), (r["error"], r["correct"]))

    def test_error_taxonomy_names_the_shortcut(self):
        task = {"task_id": "t", "answer": 30, "traps": {"per_100g_column_times_servings": 75}}
        ok = {"error": "", "correct": "0", "parsed": "75"}
        self.assertEqual("trap:per_100g_column_times_servings", classify(task, ok))
        concealed = {"task_id": "u", "answer": UNKNOWN, "traps": {}}
        self.assertEqual("answered_despite_concealed_evidence", classify(concealed, dict(ok, parsed="NO")))

    def test_metrics_and_confidence_interval(self):
        tasks = [
            {"task_id": str(i), "seed": 1, "question_type": "sufficiency", "intervention": bool(i % 2),
             "capture": "clean", "answer": ref, "traps": {}}
            for i, ref in enumerate(["NO", UNKNOWN])
        ]
        results = [
            {"model": "m/x", "task_id": "0", "error": "", "parsed": "NO", "correct": "1", "ref_answer": "NO"},
            {"model": "m/x", "task_id": "1", "error": "", "parsed": "NO", "correct": "0", "ref_answer": UNKNOWN},
        ]
        s = score_model(tasks, results)
        self.assertEqual(0.5, s["accuracy"]["rate"])
        self.assertEqual(0, s["abstention"]["recall_on_concealed"]["correct"])
        self.assertEqual(0, s["intervention_pairs_both_correct"]["correct"])
        self.assertEqual({"answered_despite_concealed_evidence": 1}, s["error_taxonomy"])
        lo, hi = wilson(5, 10)
        self.assertLess(lo, 0.5)
        self.assertGreater(hi, 0.5)


if __name__ == "__main__":
    unittest.main()
