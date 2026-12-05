# PACKSENSE

**A reproducible visual reasoning benchmark for product packaging**

Innodata Frontier AI Hackathon 2026 · Track 2

PACKSENSE tests whether a vision-language model can read the correct carton, combine facts across a label, and recognize when the visible evidence is insufficient. Each task contains two fictional packages and one question about a named package. Controlled changes to the artwork let reviewers examine exactly which piece of evidence should change an answer.

**Measured on CPU.** On the ten frozen tasks, fine-tuned ALBEF scored 4/10 and Tesseract OCR with explicit label rules scored 10/10. With blank images both scored 2/10. The reviewer shows each system’s actual reply before and after a fact changes. The report also compares their performance across the 80-task benchmark. [Results and reproduction](submission/evaluation/README.md)

> **Try a final-set task.** Does the Contains line on Pack A list soy? Use only that declaration. Answer YES, NO, or CANNOT DETERMINE.

![Two synthetic cartons with an opaque strip covering Pack A’s allergen declaration](tasks/final/images/ps-b424aec9ec8b.png)

Here the expected answer is **CANNOT DETERMINE**. A precautionary statement elsewhere on the carton cannot establish what the covered declaration says. In the paired image, the strip moves and the declaration becomes readable. The validator also changes the hidden declaration and checks that the resulting pixels stay identical. [Compare the paired image](tasks/final/images/ps-aeb8a9876dd1.png)

## Benchmark design

| Question family | What a correct answer requires |
| --- | --- |
| Nutrition | Identify the named pack and multiply its servings per pack by grams of sugar per serving. |
| Allergen declaration | Read the named pack’s Contains line and distinguish it from a shared-facility statement. |
| Storage | Find the instruction that applies after opening the named pack. |
| Evidence sufficiency | Answer from the visible declaration or abstain when the seal conceals it. |

The repository includes a 16-task pilot, an 80-task benchmark, and a frozen 10-task final selection. The benchmark pairs original and modified labels under both clean and degraded capture conditions. To explore the final selection offline, open the review page from a local checkout so its relative image paths resolve. [Pilot](tasks/pilot) · [Benchmark](tasks/benchmark) · [Final selection](tasks/final) · [Review page](submission/review.html)

## Quick start

From the repository root on Linux, use Python 3.12. The pinned Pillow version reproduces the label renders. Installing the hosted SDKs also enables the offline provider tests. This workflow runs on CPU and requires no model downloads or API credentials.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-hosted.txt
python -m packsense validate tasks/final
python -m unittest discover -s tests -v
python -m src.evaluation run mock --output evaluation-output/readme-smoke
```

Validation should report **10 tasks verified**. The smoke run should record **five `MOCK_EVALUATION` receipts**. Choose a fresh output directory for each run. The mock always replies `CANNOT DETERMINE`; its score exercises the evaluator and supplies no evidence about model performance.

Generate and validate a new dataset, then build its offline review page.

```sh
python -m packsense generate .work/example --seed 3100 --scenes 4
python -m packsense validate .work/example
python -m packsense demo .work/example .work/review.html
```

Four scenes produce 16 tasks. Open `.work/review.html` alongside the generated dataset to inspect the labels, questions, and reference explanations.

## Model evaluation

The validator regenerates each task and compares an answer derived from the package specification with an independent interpretation of the printed fields and visible evidence. The runner then sends the provider only the re-encoded image pixels and question, with a neutral response instruction where needed. It joins model replies to evaluator-only references after inference. [Acceptance criteria](docs/evaluation-design.md)

| CLI provider | Model or behavior | Verification in the cloud smoke test |
| --- | --- | --- |
| `albef` | ALBEF fine-tuned for visual question answering | Completed real CPU inference on the frozen final set and matching blank-image control. |
| `ocr` | Tesseract English LSTM and label-reading rules | Completed the final image and blank-control runs plus the 80-task benchmark on CPU. |
| `mock` | Constant abstention | Completed five tasks across all four families. |
| `smolvlm` | `HuggingFaceTB/SmolVLM2-2.2B-Instruct` | Preflight skipped inference on the CPU-only instance. |
| `qwen` | `Qwen/Qwen3-VL-4B-Instruct` | GPU preflight blocked model loading. |
| `groq` | Candidate `qwen/qwen3.8-27b` | Offline SDK request tested. Live availability and image support require confirmation. |
| `bedrock` | `amazon.nova-2-lite-v1:0` | Offline Converse request tested. Live regional and account access require confirmation. |

Paid inference is disabled by default. The multi-provider runner defaults to five tasks and zero retries. A hosted run requires verified pricing for the deployment, a cost estimate, and explicit budget approval. The provider guide covers CUDA requirements, credentials, image-capability checks, and the commands for quoting and running an evaluation. [Evaluation limits](evaluation-limits.json) · [Provider configuration and commands](docs/multimodal-evaluation.md)

## Reading a run

| File in the output directory | What to inspect |
| --- | --- |
| `run.json` | Selected task IDs, manifest fingerprint, model identity, preflight outcome, and approved budget. |
| `receipts.json` | Individual replies, normalized answers, correctness, latency, reported token usage, and errors. |
| `references.json` | Evaluator-only expected answers, question families, and capture conditions. |
| `summary.json` | Counts by status, accuracy by family and capture, paired metrics, abstention behavior, latency, and available cost estimates. |

Read the status counts before interpreting accuracy. Skipped tasks are excluded from its denominator. Counterfactual consistency counts pairs where **both** answers are correct. For concealed declarations, inspect abstention recall and the critical false-assurance rate to see whether the model gives an unsupported negative answer. [Metric definitions](docs/multimodal-evaluation.md#interpret-the-results)

## Project owner

[Mrudula211](https://github.com/Mrudula211)
