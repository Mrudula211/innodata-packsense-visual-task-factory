# What the pixels changed

Two versions of the same Pack A ask whether its **Contains** line lists soy. The CPU baseline answered **NO** when the line was readable and **CANNOT DETERMINE** when the seal covered it. Both replies agree with the independently validated references. With a blank image it abstained on both questions. In the interactive reviewer, select the clean evidence-sufficiency task, reveal the evidence, and use **Move the label seal** to switch between the pair. [Visible declaration](../../tasks/final/images/ps-aeb8a9876dd1.png) · [Covered declaration](../../tasks/final/images/ps-b424aec9ec8b.png) · [Reviewer](../review.html)

## Learned visual question answering

On the ten frozen final tasks, the fine-tuned ALBEF vision-language model answered **4/10** with images and **2/10** using white images with the same questions. Two tasks were correct in both conditions, two were correct only with visible evidence, and six were wrong in both. The layout-aware OCR baseline scored **10/10** and **2/10**, respectively. All four runs used the same task IDs and scoring rules. [ALBEF image receipts](albef-final-image/receipts.json) · [ALBEF control receipts](albef-final-blank/receipts.json)

| Controlled change in the final set | Reference | ALBEF, original images | OCR with rules, original images |
| --- | --- | --- | --- |
| Increase sugar per serving on Pack A | 32 → 40 grams per pack | 0 → 0 | 32 → 40 |
| Add milk to the named declaration | NO → YES | no → no | NO → YES |
| Change storage after opening | NO → YES | no → yes | NO → YES |
| Move the seal onto the soy declaration, clean capture | NO → CANNOT DETERMINE | yes → yes | NO → CANNOT DETERMINE |
| Repeat the soy intervention, degraded capture | NO → CANNOT DETERMINE | no → no | NO → CANNOT DETERMINE |

ALBEF got both members of **1/5 intervention pairs** correct. On two of three eligible allergen tasks, it returned a false assurance as defined by the scorer. Its published answer vocabulary cannot express the required abstention. Two of its six misses were therefore unavoidable with this vocabulary. The other four reference answers were available to the model. ALBEF resizes the entire scene to 384 × 384, whereas OCR reads the original resolution and applies explicit layout rules. This comparison measures the two complete systems under those settings. It does not isolate the effect of model architecture or establish performance on real product photographs.

The ALBEF final image run averaged **2.29 seconds per task** and took **36.26 seconds** including validation and model loading. Peak process memory was **5.02 GiB** on four CPU threads. The run used no hosted services. [CPU model setup and reproduction](../../docs/albef-cpu.md) · [Resource receipt](albef-final-image/resources.json)

## Head-to-head on 80 tasks

Both systems received the same PNG bytes and questions. The benchmark has 20 scenes and four conditions per scene.

| Measure | Tesseract OCR with rules | ALBEF VQA |
| --- | ---: | ---: |
| Overall accuracy | 71/80 | 24/80 |
| Both intervention twins correct | 34/40 | 0/40 |
| Product discrimination | 33/40 | 6/40 |
| Abstention recall | 10/10 | 0/10 |
| Critical false assurance | 0/26 | 26/26 |
| Clean capture | 39/40 | 12/40 |
| Degraded capture | 32/40 | 12/40 |

Both systems were correct on 22 tasks. Only the OCR baseline was correct on 49, only ALBEF on 2, and neither on 7. These paired counts preserve disagreements that an overall percentage can hide. [ALBEF benchmark receipts](albef-benchmark-image/receipts.json) · [ALBEF metrics](albef-benchmark-image/summary.json) · [OCR metrics](benchmark-image/summary.json)

![Correct answers out of 20 in each question family for the OCR baseline and ALBEF VQA](accuracy-by-family.png)

## OCR results

| Measure | Final images | Final blank control | Balanced benchmark images |
| --- | ---: | ---: | ---: |
| Correct answers | 10/10 | 2/10 | 71/80 |
| Clean capture | 4/4 | 1/4 | 39/40 |
| Degraded capture | 6/6 | 1/6 | 32/40 |
| Both intervention twins correct | 5/5 pairs | 0/5 pairs | 34/40 pairs |
| Correct abstentions / all abstentions | 2/2 | 2/10 | 10/19 |
| Concealed declarations correctly handled | 2/2 | 2/2 | 10/10 |
| False assurances / eligible declaration tasks | 0/3 | 0/3 | 0/26 |
| Mean time per adapter call | 0.57 s | 0.22 s | 0.54 s |

The final comparison uses the same ten task IDs, questions, order, and scoring in both runs. The control replaces every image with white pixels of the same dimensions. A conservative reader can avoid false assurances simply by abstaining every time. Its abstention precision and the visible-declaration twin expose that behavior.

The balanced benchmark covers 20 scenes, each with two interventions and two capture conditions. Its 80 observations are correlated within scenes. The perfect ten-task result should therefore be read alongside the 80-task outcome. These measurements describe synthetic two-carton labels from this renderer. Generalization to photographs, other languages, or packaging layouts remains unmeasured.

## Where the baseline failed

| Family | Correct | An observed limitation |
| --- | ---: | --- |
| Nutrition | 15/20 | On one clean panel, the OCR engine transcribed the sugar row as `Total sugars llg`. The parser could read three servings but could not extract 11 grams. It abstained on an answerable 33-gram question. |
| Declaration | 18/20 | A degraded label produced `Contains SOY \|`. The parser could not accept the extra mark as part of a declaration and abstained. |
| Storage | 18/20 | A recognized vertical border before the after-opening row prevented a match. |
| Sufficiency | 20/20 | All ten concealed declarations elicited an abstention. The visible twins distinguish this behavior from always abstaining. |

All nine errors were abstentions on answerable questions. The OCR transcripts make it possible to distinguish a digit recognition error from a parser rejecting otherwise readable text. The rules were developed using pilot images and held fixed through the final and benchmark runs. [Nutrition error image](../../tasks/benchmark/images/ps-195eb615af25.png) · [All benchmark receipts and transcripts](benchmark-image/receipts.json)

## Method and reproduction

The optical baseline runs Tesseract 5.5.0 with English LSTM weights on the left and right halves of each image. It locates the named carton in recognized text, then applies explicit rules for servings, sugar, storage, and declarations. Its inputs are the question and cleaned PNG. The manifest, reference answer, annotations, and product specification remain on the evaluator side. The run files include the manifest and English weight fingerprints. This is a layout-aware OCR baseline. SmolVLM2, Qwen3-VL, Groq, and Bedrock still require live evaluation.

From the repository root, activate the Python environment described in the README. Install Tesseract 5 with English traineddata using your system package manager if needed. Confirm that `tesseract --list-langs` includes `eng`. Choose fresh output directories for each run.

```sh
python -m src.evaluation check ocr
python -m src.evaluation run ocr --count 10 --config submission/evaluation/local-limits.json --output evaluation-output/final-image
python -m src.evaluation run ocr --count 10 --blank-image --config submission/evaluation/local-limits.json --output evaluation-output/final-blank
python -m src.evaluation run ocr --tasks tasks/benchmark --count 80 --config submission/evaluation/local-limits.json --output evaluation-output/benchmark-image
python -m packsense demo tasks/final .work/review-ocr.html --embed-images --results evaluation-output/final-image --results evaluation-output/final-blank
```

The last command creates a standalone HTML reviewer with all ten images and both sets of replies embedded. It can be opened offline after copying the file to another computer.

The default run limit is five. The separate reproduction config allows up to 80 local tasks and disables paid inference. The experiment used CPU only and consumed zero API credits. Each run directory includes the configuration record, per-task receipts, private scoring references, and metric denominators. [Final image run](final-image/summary.json) · [Final blank control](final-blank/summary.json) · [Balanced benchmark run](benchmark-image/summary.json)

## Inspect the paired evidence

The repository reviewer can be rebuilt from the four final run directories. This version embeds every image and receipt for use on an offline judging machine.

```sh
python -m packsense demo tasks/final .work/PACKSENSE-review.html --embed-images \
  --results submission/evaluation/albef-final-image --results submission/evaluation/albef-final-blank \
  --results submission/evaluation/final-image --results submission/evaluation/final-blank
python -m src.evaluation.compare submission/evaluation/final-image submission/evaluation/albef-final-image
```

## Judging criteria and evidence

| Hack2skill criterion | Evidence in this submission |
| --- | --- |
| Working Implementation · 25% | Reproduce either local inference run, inspect its receipts, then use the offline reviewer to switch between the original and modified carton. [CPU VQA instructions](../../docs/albef-cpu.md) |
| Accuracy & Validation · 25% | Ground truth comes from two independent computations. Tests reject corrupted labels, invisible evidence, and metadata leakage. Both model runs retain per-task replies, references, and failures. [Validator tests](../../tests/test_factory.py) · [Provider tests](../../tests/test_providers.py) |
| Meaningful Variation · 20% | The balanced benchmark changes one relevant fact or moves the evidence seal, then repeats the question under both capture conditions. Complete-pair metrics require both replies to be correct. [Benchmark manifest](../../tasks/benchmark/tasks.jsonl) |
| Originality & Engineering · 15% | The evidence checker verifies visible glyphs, spatial binding to a named pack, and complete occlusion. A pixel-identity test changes the hidden declaration beneath the seal. [Evidence checker](../../validate/evidence.py) · [Task factory](../../packsense/factory.py) |
| Practical Impact & Clarity · 15% | The clean/degraded soy pair shows how a model can answer a concealed allergen question confidently. The reviewer puts each response beside the independently verified answer and highlights the relevant printed region. [Interactive review](../review.html) |
