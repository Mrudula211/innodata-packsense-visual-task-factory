# PACKSENSE technical design

This document explains why the benchmark is built the way it is, what each validation step
rules out, and how the reported metrics are defined. The README gives the short version.

## 1. The capability under test

Reading a package is not one skill. A correct answer to "how much sugar is in this whole
pack?" requires four separable abilities, and PACKSENSE varies each of them independently:

| Ability | What can go wrong | How a task forces it |
| --- | --- | --- |
| **Perception** | Text is blurred, tilted, washed out by glare or compressed | Phone-capture degradation ladder (§4) |
| **Binding** | The right value is read from the wrong pack, row or column | Three near-identical cartons; per-100 g and per-serving columns in random order; rows shuffled |
| **Reasoning** | The right values are combined incorrectly | Servings derived from net weight ÷ serving size; whole-pack totals compared across packs |
| **Epistemic restraint** | The model answers when the decisive fact is hidden | A label seal conceals the decisive field; the honest answer is CANNOT DETERMINE |

Plain OCR benchmarks (TextVQA, DocVQA) mostly test perception. VizWiz showed that real photos
taken by blind users are often blurred, badly framed or rotated, and that some questions cannot be
answered from the photo at all ([Gurari et al., CVPR 2018](https://arxiv.org/abs/1802.08218);
[Chiu et al., 2020](https://arxiv.org/abs/2003.12511)). A 2026 study of 1,859 product photos
taken by blind and low-vision people found that GPT-4.1, Gemini 2.5 Flash, Llama 3.2 90B and
Molmo 72B all lost substantial accuracy on low-quality images; the best model reached only
75%, falling to 69% when several quality issues co-occurred, and the most common error was
missing critical details such as ingredients
([Garg et al., "It's trained by non-disabled people", arXiv 2511.08917](https://arxiv.org/abs/2511.08917)).
Those benchmarks use real photos, so they cannot say *which* fact a model misread or *why*.
PACKSENSE trades photorealism for control: every pixel comes from a known specification, so each
error can be attributed to a specific shortcut.

## 2. Why the package layout looks like this

The label is designed so that every realistic source of confusion is present:

* **Per-100 g and per-serving columns.** EU Regulation 1169/2011 makes the per-100 g nutrition
  declaration mandatory and per-portion values optional, while US labels (21 CFR 101.9) lead with
  per-serving values. Many real labels print both, so the column a reader must use depends on the
  question. In each scene the columns' order is random.
* **Servings stated or implied.** Some packs print "N servings per pack". Others print only the net
  weight, so the serving count must be computed as net weight ÷ serving size.
* **Declarations vs precautionary statements.** Each named pack carries the hazard in a "May
  contain" or "Shared facility" line. That is a precautionary allergen label (PAL), not a declaration.
  Consumer research shows PAL wording is widely misunderstood: in a Dutch experiment fewer than 40%
  of participants judged PAL information comprehensible, and many UK consumers assume PAL is
  mandatory ([FSA/FSANZ literature review](https://www.food.gov.uk/sites/default/files/media/document/fsa-and-fsanz-consumers-and-allergen-labelling-literature-review-of-consumer-response-to-allergen-declarations-and-precautionary-allergen-labelling-revised.pdf)).
  A model that conflates the two lines makes the same mistake.
* **Neighbouring packs disagree.** In the base version of each storage scene, both other cartons
  carry the opposite storage instruction. In every declaration scene, a neighbouring carton
  declares the hazard in its Contains line. Reading the wrong carton therefore produces a wrong
  answer at least once per twin pair.

All brands, flavours and values are fictional, so no model can answer from memorised product
knowledge.

## 3. Ground truth: two independent routes that must agree

```
            ┌──────────────────────┐   reference(spec)    ┌──────────────┐
 seed ──▶  │ typed specification  │ ───────────────────▶ │  answer A    │
            └─────────┬────────────┘                      └──────┬───────┘
                      │ draw_design + capture                    │ must be equal,
                      ▼                                          │ otherwise the
            ┌──────────────────────┐   inspect(pixels,        ┌──┴───────────┐
            │ final image + printed│   printed text,          │  answer B    │
            │ field geometry       │ ─ geometry, seals) ────▶ │              │
            └──────────────────────┘                          └──────────────┘
```

* **Route A**, `packsense/model.py:reference`, computes the answer from the typed specification.
* **Route B**, `validate/evidence.py:inspect`, never sees the specification. It parses the printed
  strings, binds each value to its carton by x-position and to its row by shared baseline, finds the
  "Per serving" column by aligning values with the printed header, and recomputes the answer. It
  also checks the **final pixels**: each glyph the answer depends on must still overlap a fresh
  rendering of the same text with IoU ≥ 0.73 after degradation, it must not be clipped by
  rotation, and its captured height must be at least 7 px.

A task is published only if A and B agree. Routes A and B share no answer logic.

### Validity threats and the check that rules each one out

| Threat | Check |
| --- | --- |
| The image does not show what the record claims | Glyph-stroke IoU on every required field in the final, degraded pixels |
| Evidence is clipped or too small | Rotated corner test; minimum captured text height |
| A concealed value leaks through the seal | The concealed fact is changed to flip the answer, the image is re-rendered, and **the pixels must be byte-identical** |
| A seal only partly covers a field | Partial coverage of any required field rejects the task; the seal must be visibly dark in the pixels themselves, not only in metadata |
| An "unanswerable" task is secretly answerable | The reader searches every printed route (e.g. net weight ÷ serving size) before concluding CANNOT DETERMINE |
| An answerable task depends on a concealed field | Rejected: answerable tasks may use only fully visible fields |
| A counterfactual twin changes more than one fact | Leaf-level diff of both specifications must contain exactly one declared path |
| Comparison answerable by a shortcut | The winner must not be the pack with the most sugar per serving or per 100 g, and must lead by ≥ 4 g |
| Answer-class priors | Exact YES/NO balance for declaration and storage; comparison winners spread across A, B and C |
| Tampering after generation | `validate` regenerates every task from its seed and compares records, pixel hashes, PNG hashes and audit data |
| Metadata leaks to the model | Images are re-encoded from verified pixels; requests carry only pixels and question text |

`tests/test_factory.py` attacks each of these checks with deliberately corrupted inputs:
erased glyphs, white images, edited answers, edited manifests, partial seals, seals declared but
not drawn, and twins with an extra change.

## 4. Controlled difficulty

**Reasoning depth** comes from the question families (README). **Perceptual difficulty** comes
from a capture simulator: specular glare (a feathered white ellipse), down-sampling to 50–80%,
Gaussian blur, a 3–4° tilt and JPEG compression at quality 38–55. Degraded captures descend a
ladder from the harshest setting to milder ones until every required glyph passes the legibility
gate. The rejected attempts and their reasons are stored with each task, so the difficulty of
every image is the hardest setting at which the evidence was still provably legible.

**Where the ceiling is.** Because every required glyph must stay legible, perception alone cannot make a task
impossible; difficulty has to come from binding, arithmetic and restraint. On the reported set this separates
small open models (Qwen3-VL-2B 7/10, Qwen2.5-VL-3B 1/10) from hosted frontier models (Gemini 3 Flash and
GPT-5 mini, both 10/10). The levers for a harder tier are all parameters of the generator: more cartons per
scene, comparisons that need several derived quantities, longer label grammars with more decoy rows, and
concealment of intermediate rather than final facts.

## 5. Metrics

* **Accuracy** uses only complete responses; incomplete responses (API errors or truncation) are
  counted separately and never silently scored as wrong. 95% intervals are Wilson score intervals.
* **Intervention twins both correct** counts twins where both versions are answered correctly.
  A model that ignores the changed fact cannot get both right.
* **Clean/degraded twins both correct** isolates the effect of capture quality.
* **Abstention recall** is the share of concealed-evidence tasks answered CANNOT DETERMINE.
  **Over-abstention** is the share of answerable tasks answered CANNOT DETERMINE, so a model
  cannot score well by always abstaining.
* **Error taxonomy.** For every task the evidence reader records the answers that specific
  shortcuts would produce (`traps` in `tasks.jsonl`), for example
  `per_100g_column_times_servings`, `serving_size_times_sugar`, `read_precautionary_line`,
  `most_sugar_per_serving`, `read_neighbour_pack` or `wrong_pack`. A wrong reply that equals a trap
  value is attributed to that shortcut. Binary families are confounded by construction, since every
  wrong YES/NO equals some trap, so we report those attributions as "consistent with".

## 6. Reproducibility

Everything is seeded (`random.Random(f"packsense:v2:{seed}:{family}")`). Fonts are bundled
(DejaVu), the text layout engine is fixed to Pillow's BASIC engine, and Pillow is pinned.
`python -m packsense validate` regenerates every task and compares it with the shipped files.
`run_config.json` records the endpoint that served each model, so local and hosted results can share one
results folder. `python -m packsense reproduce` rebuilds the reported set from scratch and checks that records,
audit data and decoded pixels are identical before evaluating. GitHub Actions repeats validation
on Linux.

## 7. Model choices

* **No model is trained or fine-tuned.** PACKSENSE is a benchmark factory; models are only evaluated.
* **No model is used to build or check tasks.** Both oracles are deterministic code. A model-built
  reference would inherit that model's reading errors, which is exactly what the benchmark measures.
* **Frontier ceiling: Gemini 3 Flash and GPT-5 mini** through OpenRouter, the event endpoint. They
  are cheap (about a tenth of a cent per task), widely used, and from two different vendors.
* **Open, small, local: Qwen3-VL-2B and Qwen2.5-VL-3B** (Q4_K_M GGUF on `llama-server`). They run
  free on an 8 GB laptop GPU, so every result can be reproduced offline, and they are the class of
  model that would run on a phone, which is the assistive setting that motivates the task. Two
  generations of one family also show that the newer, smaller model reads labels better.
* **Settings are identical for every model:** temperature 0, the same system prompt and template,
  4,096 completion tokens, and the same answer extraction (`eval/runner.py`). Truncated replies are
  reported as incomplete, never as wrong.

## 8. Core assumptions

* A label fact is *available* only if every glyph it depends on survives capture with stroke IoU of
  at least 0.73 against the clean rendering. Below that, a task is rejected rather than shipped
  as "hard".
* A fact is *concealed* only if changing it leaves the final pixels byte-identical. Partial seals,
  and seals declared but not drawn, are rejected.
* A correct answer to one version of a twin may be a guess; a correct answer to both versions shows
  the changed fact was read. This is why twin consistency is reported alongside accuracy.
* A wrong answer equal to a recorded trap value is attributed to that shortcut. For YES/NO
  families this is "consistent with", not proof (section 5).
* Synthetic flat artwork with simulated capture is a controlled proxy, not a substitute for real
  photographs (README, Limitations).

## 9. Task variation strategy

Variation is factorial, so each axis can be measured on its own:

| axis | values | what it isolates |
|---|---|---|
| question family | nutrition, comparison, declaration, storage, sufficiency | reasoning type |
| counterfactual twin | original / one fact changed | whether the answer depends on the decisive fact |
| capture twin | clean / degraded (ladder-selected) | perception vs reasoning |
| concealment | decisive field sealed / harmless field sealed | abstention vs over-abstention |
| scene content | brand, product, three packs, column order, serving sizes, nutrients, allergens, storage | memorisation and layout shortcuts |

Every scene condition is unique (validated), answers are balanced across scenes (tested), and any
new seed gives a fresh, validated task (`python -m packsense fresh --seed N`).
