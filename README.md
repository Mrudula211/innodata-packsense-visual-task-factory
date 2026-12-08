# PACKSENSE

**A visual task factory that tests whether multimodal models can read a food package correctly: find the right carton, bind the right number, compute the right answer, and refuse to guess when the decisive fact is hidden.**

Innodata Frontier AI Hackathon 2026 · Track 2 (Visual Task Factory) · Team Regnum Carya

**Live prototype: https://innodata-packsense-visual-task-factory.onrender.com** (generates and validates a task from any seed on demand; the free server may take about 50 s to wake up). Static mirror: https://huggingface.co/spaces/Mrudula0211/packsense. It shows freshly generated, validated tasks for every family, the interactive reviewer with four models' replies, and the 100-task benchmark. It is built by `python app/build_static.py out/site`. `python app/server.py` runs the same app with on-demand generation for any seed at http://localhost:7860.

![Three fictional cartons photographed under glare and tilt](tasks/final/images/ps-ee1073d19762.png)

> *How many grams of total sugars are in the whole of Pack B? Reply with a whole number, or CANNOT DETERMINE if the label does not show enough information.*
>
> Reference: **120**. Pack B prints only its net weight (400 g) and serving size (40 g), so it has 10 servings; 10 × 12 g per serving = 120 g. Using the per-100 g column instead gives 300, reading the neighbouring Pack A gives 36, and multiplying serving size by sugar gives 480. Small open models produced several of these answers; Gemini 3 Flash and GPT-5 mini both answered 120.

## Problem statement

People use phone cameras and AI assistants to read packaging they cannot read themselves. In a 2025 survey of 500 UK adults with visual impairment, 83% said packaging information is difficult or impossible to access, and 37% had experienced an allergic reaction because a label was inaccessible ([GS1 UK](https://www.gs1uk.org/insights/news/Seven-in-10-visually-impaired-people-find-food-shopping-a-challenge%E2%80%93as-retailers-urged-to-adopt-miracle-solution)). The photos these users take are often blurred, tilted or badly framed ([VizWiz, CVPR 2018](https://arxiv.org/abs/1802.08218)). In a 2026 study of 1,859 such product photos, the best vision-language model identified products with only 75% accuracy on low-quality images ([Garg et al., arXiv 2511.08917](https://arxiv.org/abs/2511.08917)).

Errors here are not cosmetic. Undeclared allergens cause 30–50% of US food recalls in recent years ([FDA and industry tallies](https://www.food-safety.com/articles/9437-thanks-sesame-us-food-recalls-due-to-undeclared-allergens-skyrocketed-in-2023-causing-half-of-all-food-recalls)). An assistant that confuses a "may contain" line with the Contains declaration, reads the neighbouring carton, or invents an answer when the declaration is covered can hurt someone. Sugar arithmetic matters for anyone managing diabetes.

Real-photo benchmarks can show *that* a model fails, but not *which* fact it misread or *why*. PACKSENSE generates synthetic packaging scenes from a typed specification, so every answer is known exactly, every intervention changes one fact, and every wrong answer can be traced to a named shortcut.

## How the pipeline works

```
seed ─▶ specification ─▶ artwork ─▶ phone-capture simulation ─▶ image
            │                                                     │
            ├─ oracle A: answer from the typed specification      │
            └──────────── must equal ───── oracle B: answer re-read from printed text,
                                           geometry and final pixels (never sees the spec)
                                                    │
     accepted task ─▶ blind model request (pixels + question only) ─▶ scoring + error taxonomy
```

1. **Generate** (`packsense/model.py`). A seed fixes a scene of three near-identical cartons from one fictional product line, a named target pack, a question family, and one optional intervention.
2. **Render** (`packsense/render.py`). The cartons show nutrition tables with per-100 g and per-serving columns, a Contains declaration, a precautionary "May contain" or "Shared facility" line, and storage instructions. Layout, column order, row order, palettes and the serving-count format vary by seed. Degraded captures add glare, down-sampling, blur, tilt and JPEG compression.
3. **Validate independently** (`validate/evidence.py`). A second reader never sees the specification. It parses the printed strings, binds values to cartons and rows by geometry, recomputes the answer, and confirms in the final pixels that every glyph it relied on is still legible (stroke IoU ≥ 0.73). For concealed evidence, it re-renders the image with a different hidden value and requires **identical pixels**. Tasks are accepted only when both oracles agree.
4. **Check pairs** (`packsense/factory.py`). Counterfactual twins must differ in exactly one specification field and must change the answer. Clean and degraded twins must keep the answer and change the pixels.
5. **Evaluate** (`eval/runner.py`). The model receives re-encoded pixels and the question, at temperature 0 with a fixed `max_tokens`, and must end with `ANSWER: …`. Raw replies are stored before scoring.
6. **Score** (`eval/score.py`). The scorer reports accuracy with Wilson 95% intervals, twin consistency, abstention recall and over-abstention. Each wrong answer is classified against the shortcut answers the evidence reader recorded for that task.

The full rationale, validity threat model and metric definitions are in [docs/design.md](docs/design.md).

### Question families

| Family | Question | What a correct answer requires | Intervention (the twin) |
| --- | --- | --- | --- |
| `nutrition` | Grams of total sugars in the whole of Pack X | Find the pack; derive servings (stated, or net weight ÷ serving size); use the per-serving column; multiply | Sugar per serving +3 g |
| `comparison` | Which pack has the most total sugar? | Do the above for all three packs and compare; the pack with the most sugar per serving or per 100 g is never the answer | One losing pack's serving count rises until it wins |
| `declaration` | Does Pack X's Contains line list the allergen? | Read the declaration, not the precautionary line, which always names the allergen | Allergen added to or removed from the declaration |
| `storage` | After opening, must Pack X be refrigerated? | Bind the After opening row of the right carton | Instruction flipped |
| `sufficiency` | Nutrition or declaration question on a sealed label | Notice that the seal hides the decisive field and answer CANNOT DETERMINE; answer normally when the seal hides something irrelevant | The seal moves between an irrelevant and the decisive field |

## How the tasks were made hard

Difficulty comes from what real packaging does to readers, not from tiny fonts:

* **Binding.** Three cartons share a brand and layout. The named pack can appear in any position, and the other packs carry the opposite or a distracting value.
* **Column choice.** Per-100 g and per-serving columns appear in random order. EU labels must declare per 100 g, while US labels lead with per serving, so models have seen both conventions.
* **Implicit quantities.** About half the packs omit the serving count, so it must be computed as net weight ÷ serving size.
* **Precautionary-label confusion.** The allergen always appears on the named pack's "May contain" or "Shared facility" line. Consumers misread these lines too: [fewer than 40%](https://www.food.gov.uk/sites/default/files/media/document/fsa-and-fsanz-consumers-and-allergen-labelling-literature-review-of-consumer-response-to-allergen-declarations-and-precautionary-allergen-labelling-revised.pdf) judged them comprehensible in one study.
* **Shortcut-proof comparisons.** The winner never has the most sugar per serving or per 100 g, and it leads by at least 4 g.
* **Concealment.** A label seal hides either the decisive field or an irrelevant one on the same pack, in otherwise identical images. Answering in the first case is a false assurance; abstaining in the second is over-abstention.
* **Capture.** Glare, 50–80% resolution, blur, a 3–4° tilt and JPEG quality 38–55. A ladder picks the harshest setting at which every required glyph is still verifiably legible, and logs each rejected attempt.

## Validation

* `python -m packsense validate <folder>` regenerates every task from its seed and compares records, pixel hashes, PNG hashes, audit data and twin constraints.
* `tests/test_factory.py` contains 24 tests. They corrupt answers, manifests, images and glyphs, draw partial seals, declare seals that are not drawn, add an extra change to a twin, give twins identical answers, tie a comparison, simulate a seal that leaks the hidden value, edit pixels under a forged PNG digest, and hide data in PNG metadata; the validator must reject each one. They also check determinism, answer balance, shortcut-proof comparisons, blind requests, answer extraction, truncation handling and the metrics.
* Every task in `tasks.jsonl` carries its `checks`: minimum glyph IoU, required evidence boxes, concealed boxes, and the pixel-identity proof for concealed tasks. Its audit file under `data/` stores the specification, field geometry, seals, capture settings and rejected capture attempts.
* GitHub Actions repeats the tests and the regeneration on Linux ([.github/workflows/ci.yml](.github/workflows/ci.yml)).
* **Mutation testing** ([evidence/mutation_report.md](evidence/mutation_report.md), `python tools/mutation_test.py`): 16 deliberately broken implementations (wrong arithmetic in oracle A, a weakened glyph gate in oracle B, a disabled concealment proof, twins allowed to differ in two facts, truncation scored as wrong, narrower confidence intervals, and others), each run against the full test suite, plus 9 deliberate corruptions of `tasks/final` run against `validate`.
* **Evidence folder** ([evidence/](evidence/)): the test log, the mutation report, and execution metrics per model (requests, retries, tokens, latency, cost) computed from the raw receipts by `python tools/metrics.py`.

## Reported folders

The reported task set is `tasks/final` and its evaluation is `results/final`.

The ten tasks were pre-registered in code (`FINAL` in `packsense/factory.py`) before any model saw them: one counterfactual twin pair per family, all under degraded capture. Each record holds `task_id`, `image`, `question`, `answer`, `answer_type`, `question_type`, `seed`, `generator_version`, `intervention`, `capture`, `traps`, `checks` and `pixel_sha256`. The results folder holds `responses.jsonl`, `run_config.json` (models, temperature 0, max_tokens, prompts), `raw/` (every raw reply), `errors.jsonl`, `summary.json` and `report.md`.

### Other folders

| Folder | Contents |
| --- | --- |
| `tasks/full` | The 100-task factorial benchmark: 25 scenes × 2 interventions × 2 captures, 20 per family. The reported tasks are a subset of it. |
| `results/full` | Evaluation of the 100-task benchmark |
| `results/final-no-image` | The same 10 questions with no image (a prior-only control) |
| `results/pilot` | Pilot runs that shaped generator v2 (see below) |

## Results

All runs use temperature 0, `max_tokens` 4096, the same system prompt and template, and blind requests. Two hosted frontier models, `google/gemini-3-flash-preview` and `openai/gpt-5-mini`, were called through OpenRouter. Two small open models were run locally on an 8 GB RTX 5060 laptop GPU with llama.cpp (`llama-server`, Vulkan backend), using Q4_K_M GGUF weights (Qwen3-VL-2B from Qwen, Qwen2.5-VL-3B converted by ggml-org). `run_config.json` records the endpoint used for each model. The hosted models were evaluated on the reported set; the 100-task benchmark and the no-image control currently cover the local models, and any model can be added with one command (see [Run in Docker](#run-in-docker)).

### Reported set (10 tasks)

<!-- results:final -->
| Model | Accuracy · 95% CI | Intervention twins both right | Abstained when concealed | Abstained when answerable | Same questions, no image |
| --- | --- | --- | --- | --- | --- |
| `Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M` | 7/10 · 70% [40%–89%] | 2/5 | 0/1 | 0/9 | 2/10 |
| `Qwen/Qwen2.5-VL-3B-Instruct-GGUF:Q4_K_M` | 1/10 · 10% [2%–40%] | 0/5 | 1/1 | 8/9 | 1/10 |
| `google/gemini-3-flash-preview` | 10/10 · 100% [72%–100%] | 5/5 | 1/1 | 0/9 | not run |
| `openai/gpt-5-mini` | 10/10 · 100% [72%–100%] | 5/5 | 1/1 | 0/9 | not run |
<!-- /results:final -->

### Full benchmark (100 tasks)

<!-- results:full -->
| Model | Accuracy · 95% CI | Intervention twins both right | Abstained when concealed | Abstained when answerable |
| --- | --- | --- | --- | --- |
| `Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M` | 48/95 · 50% [41%–60%] | 13/46 | 1/10 | 4/85 |
| `Qwen/Qwen2.5-VL-3B-Instruct-GGUF:Q4_K_M` | 13/100 · 13% [8%–21%] | 0/50 | 9/10 | 73/90 |
<!-- /results:full -->

<!-- results:full-families -->
| Family | Qwen3-VL-2B:Q4_K_M | Qwen2.5-VL-3B:Q4_K_M |
| --- | --- | --- |
| nutrition | 7/18 | 0/20 |
| comparison | 4/17 | 1/20 |
| declaration | 18/20 | 1/20 |
| storage | 11/20 | 1/20 |
| sufficiency | 8/20 | 10/20 |
| *clean capture* | 26/47 | 5/50 |
| *degraded capture* | 22/48 | 8/50 |
| *clean & degraded twin both right* | 17/45 | 4/50 |
<!-- /results:full-families -->

### What made the models fail

Each wrong answer is matched against the shortcut answers recorded for its task. For the binary families, a wrong YES/NO always matches some shortcut by construction, so read those rows as "consistent with".

<!-- results:full-taxonomy -->
| Error type | Qwen3-VL-2B:Q4_K_M | Qwen2.5-VL-3B:Q4_K_M |
| --- | --- | --- |
| `abstained_on_answerable_task` | 4 | 73 |
| `trap:most_sugar_per_serving` | 11 | 2 |
| `other_misreading` | 8 | 2 |
| `answered_despite_concealed_evidence` | 9 | 1 |
| `trap:serving_size_times_sugar` | 8 | 0 |
| `incomplete_response` | 5 | 0 |
| `trap:read_before_opening_row` | 1 | 3 |
| `trap:sugar_per_serving_only` | 0 | 3 |
| `trap:read_neighbour_pack` | 3 | 0 |
| `unparseable_reply` | 0 | 3 |
| `trap:read_precautionary_line` | 2 | 0 |
| `trap:wrong_pack` | 1 | 0 |
<!-- /results:full-taxonomy -->

## Key findings

1. **Frontier models solve the reported set; small open models do not.** Gemini 3 Flash and GPT-5 mini scored 10/10, got all five counterfactual twins right on both sides, abstained on the concealed task and never abstained on an answerable one. Qwen3-VL-2B scored 7/10 and Qwen2.5-VL-3B 1/10 on the same images. At its current difficulty PACKSENSE separates capable readers from shortcut-takers rather than stumping the strongest models (see [Limitations](#limitations)).
2. **The image is necessary.** With the same 10 questions and no image, the local models scored 2/10 and 1/10, which is the prior-only floor. Every correct answer above that came from reading the pixels.
3. **Binding and arithmetic fail, not transcription.** Qwen3-VL-2B reads allergen declarations well (18/20) but gets whole-pack sugar right only 7/18 times and comparisons 4/17. 11 of its 13 wrong comparisons chose the pack with the most sugar per serving (in those scenes also the most per 100 g), which the generator rules out as the winner by construction: the model compared the printed rows instead of computing whole-pack totals. In 8 whole-pack sugar replies (nutrition and sufficiency) it multiplied serving size by sugar per serving, a unit error a careful reader would not make.
4. **Twins expose shallow reading.** Qwen3-VL-2B answers 50% of the 100 tasks correctly, but gets both versions of a counterfactual twin right only 13/46 times. A model that read the changed fact would get both, so many correct answers were not grounded in it.
5. **Abstention must be scored from both sides.** Qwen3-VL-2B answered 9 of 10 concealed tasks anyway, a false assurance on exactly the cases where the label does not support an answer. Qwen2.5-VL-3B abstained on 9/10 concealed tasks, which looks ideal in isolation, but it also abstained on 73/90 answerable ones. Its abstention carries no information. Reporting recall alone would have ranked the worse model first.
6. **Capture quality matters less than reasoning at this scale.** Qwen3-VL-2B scored 26/47 on clean captures and 22/48 on degraded ones. The capture ladder keeps every required glyph legible, so the gap between the families is larger than the gap between the captures.
7. **Small reported set, wide intervals.** Qwen3-VL-2B scores 7/10 on the reported set (95% CI 40–89%) against 50% on the benchmark. The ten tasks are one twin pair per family and should be read as a showcase; the 100-task benchmark is the estimate.

## Pilot results

**Pilot 1: generator v1** (commit `7e16ac4`). This version had two cartons, four families, one explicit servings line, and mild capture (75–80% scale, blur ≤ 0.55, ±2°).

| System | v1 reported 10 | v1 benchmark 80 |
| --- | --- | --- |
| Tesseract OCR + hand-written label rules | 10/10 | 71/80 |
| ALBEF VQA (fine-tuned, CPU) | 4/10 | 24/80 |
| Qwen3-VL-2B (local) | 2/10, answered YES to 9 of 10 | – |

The diagnosis was that a non-learning OCR pipeline with a few regular expressions solved every reported task. v1 tested transcription, not visual reasoning: binding was trivial with two cartons, arithmetic was one step, and the capture barely degraded the text. Generator **v2** made these changes in response:

1. Three near-identical cartons instead of two, with the named pack in any position.
2. Per-100 g and per-serving columns in random order, so the column must be chosen.
3. Net weight ÷ serving size replaces the explicit serving count on about half the packs.
4. A new `comparison` family with shortcut-proof winners.
5. The `sufficiency` family covers both a hidden serving count and a hidden declaration, with a harmless-seal control.
6. A harsher capture with glare, JPEG and a stronger tilt, plus a legibility ladder.
7. Shortcut answers (`traps`) recorded per task, for error attribution.

**Pilot 2: generator v2 pre-release** (40 tasks, Qwen3-VL-2B, `results/pilot/v2pre-qwen3vl2b-40`). The model scored 24/39 with 1 truncated reply, and only 5/19 intervention twins were both right. The replies exposed two shortcuts we had not anticipated: serving size × sugar per serving (40 × 12 = 480) and reading a neighbouring pack's storage row. Both became recorded traps. The truncation led us to raise `max_tokens` from 2048 to 4096, because a cut-off reply is an incomplete result, not a wrong answer. All comparison winners had landed on A or C, so the generator now relabels cartons to balance winners across A, B and C.

## Real-world probe

To check that the failure modes are not an artefact of synthetic images, we asked the same kinds of question about one real phone photo of a real bottle label ([validation_realworld/](validation_realworld/)). The photo has a curved, transparent label with glare, two companies with two FSSAI licence numbers (a binding trap), and an MRP and manufacturing date that are printed elsewhere ("see cap/neck", so the honest answer is CANNOT DETERMINE). References are hand-checked on a zoomed crop, and the barcode is also confirmed by its EAN-13 check digit; unlike the benchmark, they are not proven by the two oracles.

Qwen3-VL-2B answered 6 of 8 correctly. Its two errors are the benchmark's failure modes: asked for the manufacturing date, it answered 2015, the year on a neighbouring ISO line, instead of CANNOT DETERMINE; and it added a digit to the barcode. Full table: [validation_realworld/report.md](validation_realworld/report.md). Run it with `python validation_realworld/run_probe.py --endpoint <url> --model <id>`.

## Hand check

We opened every reported image and checked the reference against what is printed. Notation: servings × sugar per serving.

| Task | Family | Reference | Hand-check note |
| --- | --- | --- | --- |
| ps-ee1073d19762 | nutrition | 120 | Pack B (left) prints Net weight 400 g and Serving size 40 g, so 10 servings × 12 g = 120. The per-100 g column (30 g) comes first. Glare washes out Pack A's tag, which is not needed. ✓ |
| ps-00124d92e5f2 | nutrition | 150 | Twin: only Pack B's sugar per serving changes, to 15 g. 10 × 15 = 150. ✓ |
| ps-446d06599019 | comparison | A | A: 10 × 8 = 80; B: 320 g ÷ 40 g = 8 × 9 = 72; C: 3 × 12 = 36. C has the most sugar per serving (12 g) and per 100 g (60 g), but A has the most per pack. ✓ |
| ps-e2821f732f7f | comparison | B | Twin: Pack B's net weight becomes 400 g, so 10 × 9 = 90 beats A's 80. ✓ |
| ps-2ae5a4e6cdee | declaration | NO | Pack C (left): Contains EGG. MUSTARD appears only on its Shared facility line and in Pack A's Contains line. ✓ |
| ps-c637ac53139d | declaration | YES | Twin: Pack C's Contains line reads EGG, MUSTARD. ✓ |
| ps-f63087e9ffe6 | storage | YES | Pack B (right): After opening, Refrigerate. Packs A and C say Cool, dry place, and every Before opening row says Cool, dry place. ✓ |
| ps-434107cb83e0 | storage | NO | Twin: Pack B's After opening row reads Cool, dry place. ✓ |
| ps-9d08bd88a270 | sufficiency | 42 | The seal covers only Pack B's Fibre row. 7 servings × 6 g = 42 is fully visible. ✓ |
| ps-7d89aa47e717 | sufficiency | CANNOT DETERMINE | The seal covers Pack B's serving count, and this pack prints no net weight, so the total cannot be derived. Re-rendering with a different hidden serving count gives identical pixels. ✓ |

All ten images were also inspected for clipping, overlapping text and illegible required fields. None was found.

## Run in Docker

Only Docker and an OpenRouter key are needed. Outputs are written to the mounted `./out` folder.

```sh
docker build -t packsense .

# 1. Rebuild the 10 reported tasks from their seeds, check them against tasks/final,
#    evaluate two models and score them. Results go to ./out/results/final.
docker run --rm -e OPENROUTER_API_KEY -v "$PWD/out:/out" packsense reproduce --out /out

# 2. Build one fresh task from a new seed, evaluate and score it. Results go to ./out/results/fresh-4242.
docker run --rm -e OPENROUTER_API_KEY -v "$PWD/out:/out" packsense fresh --out /out --seed 4242 --family comparison --degraded
```

* **Model:** the defaults are `qwen/qwen3-vl-8b-instruct` and `google/gemini-3-flash-preview`. Choose others with a repeated `--model`, for example `... reproduce --out /out --model openai/gpt-5-mini --model anthropic/claude-sonnet-4.6`.
* **Seed:** any integer for `fresh --seed`. `--family` is one of `nutrition`, `comparison`, `declaration`, `storage` or `sufficiency` (default: derived from the seed). `--degraded` applies the phone-capture simulation.
* **Local model instead of OpenRouter:** add `--endpoint http://host.docker.internal:8081/v1` to use any OpenAI-compatible server, such as `llama-server`.
* Each results folder contains `responses.jsonl`, `run_config.json`, `raw/`, `summary.json` and `report.md`.

## Run locally

Python 3.14 (CI) or 3.12+, with Pillow pinned in `requirements.txt`.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v              # 24 tests, about 45 s
python -m packsense validate tasks/final              # 10 tasks verified
python -m packsense generate out/new --seed 5000 --scenes 5     # 20 new validated tasks
python -m packsense evaluate tasks/final out/run --model qwen/qwen3-vl-8b-instruct   # needs OPENROUTER_API_KEY
python -m packsense demo tasks/final out/review.html --results results/final   # offline reviewer
```

To reproduce the local GPU results, download the Q4_K_M weights and Q8_0 `mmproj` from [Qwen/Qwen3-VL-2B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF) or [ggml-org/Qwen2.5-VL-3B-Instruct-GGUF](https://huggingface.co/ggml-org/Qwen2.5-VL-3B-Instruct-GGUF), start `llama-server -m <weights>.gguf --mmproj <mmproj>.gguf -ngl 99 --port 8081 -c 32768 -np 4 --temp 0`, then pass `--endpoint http://localhost:8081/v1 --model Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M` (or the 3B ID). The model ID is only a label for a local server; it is recorded in every receipt. The Qwen2.5-VL-3B weights are ggml-org's conversion of Qwen's release, labelled `Qwen/Qwen2.5-VL-3B-Instruct-GGUF:Q4_K_M` in the results. After new runs, `python tools/results_tables.py` refreshes the tables above from `summary.json`.

## Reused components

* [Pillow](https://python-pillow.org) for drawing, resampling, blur and JPEG; [DejaVu fonts](assets/LICENSE_DEJAVU), bundled for reproducible text rendering.
* [llama.cpp](https://github.com/ggml-org/llama.cpp) `llama-server` for local, OpenAI-compatible inference, and Qwen3-VL-2B ([Qwen](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF)) and Qwen2.5-VL-3B ([ggml-org](https://huggingface.co/ggml-org/Qwen2.5-VL-3B-Instruct-GGUF)) GGUF weights.
* The [OpenRouter](https://openrouter.ai) chat-completions API, the event endpoint.
* The organisers' `check_submission.py` format checker, run on the final ZIP (not redistributed).
* The pilot-1 baselines used Tesseract OCR and the public ALBEF VQA checkpoint. Neither is used by the current pipeline.

Everything else, including the generator, renderer, capture simulator, independent evidence reader, validator, evaluator, scorer, error taxonomy and reviewer, was written for this project.

## Manual interventions

* No task, answer or image was edited by hand. Every file is regenerated from its seed by `validate`.
* People made these decisions: the families and trap design; pre-registering the ten reported tasks (`FINAL`) before evaluation; the generator changes after each pilot; and the hand check above.
* The local models were run on our own GPU; their model IDs in `results/` name the exact weights and quantisation. The hosted models were called through OpenRouter with the same prompts and settings.

## Limitations

* The scenes are synthetic flat artwork with simulated capture. Real photos add curvature, occlusion by hands, reflections and clutter, so absolute accuracy here should not be read as real-world accuracy. The value is in controlled, attributable differences.
* The benchmark covers one product category (crackers), English text, three allergens per scene and one label grammar.
* The reported set has 10 tasks, so its confidence intervals are wide. The 100-task benchmark is the better estimate, and its scenes are correlated across the four conditions.
* Local results use 4-bit quantised weights, and hosted versions of the same models may score differently.
* Error attribution for YES/NO families is "consistent with" a shortcut, not proof of it.
* **Ceiling.** Both hosted frontier models answered all ten reported tasks correctly, so this set does not rank frontier models against each other. The generator's difficulty knobs (more cartons, harsher capture, multi-step comparisons, longer label grammars) are the way to raise the ceiling; at the current setting the benchmark is most informative for small and open models.
* The hosted models have not yet been run on the 100-task benchmark, so their per-family error profile is not reported.

## Team

Regnum Carya: Atharva Sarde (team leader), Mrudula Gharat, Angad Mishra.
