# Run a five-task PACKSENSE evaluation

From the repository root, use Python 3.12 and the pinned Pillow build so the independent validator can reproduce the images. The hosted SDKs are used by offline contract tests.

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-hosted.txt
.venv/bin/python -m packsense validate tasks/final
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m src.evaluation run mock --output evaluation-output/mock-01
```

Each run requires a fresh output directory. The mock returns a fixed abstention on every image. For the default five-task smoke, the runner takes the first example from each family in manifest order, preferring the concealed intervention for sufficiency, then fills remaining slots in manifest order. On the frozen final set this covers all four families, both capture conditions, and a complete nutrition intervention pair. Use the same manifest and count for each provider. The manifest hash, selected IDs, model metadata and individual image hashes are in the run artifacts.

## Local GPU adapters

Run `check smolvlm` or `check qwen` in place of `run mock --output ...` for a preflight. The local preset uses FP16, SDPA and one CUDA device. Its conservative free-VRAM thresholds are 8 GiB for SmolVLM2 and 12 GiB for Qwen3-VL. Actual peak allocation depends on the image, processor and runtime. On a compatible CUDA machine install a matched PyTorch and torchvision build for its driver, Transformers 4.57.x with vision support, and accelerate. Prepare the exact official model snapshot in the Hugging Face cache for one model at a time. The adapters load cached snapshots only, record the resolved revision, and generate at most 96 new tokens. Preflight includes processor and model loading. Use `run smolvlm --output evaluation-output/smol-01` after preflight. The same command accepts `qwen`.

[SmolVLM2 model card](https://huggingface.co/HuggingFaceTB/SmolVLM2-2.2B-Instruct) · [Qwen3-VL model card](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct)

## Hosted runs and approval

Keep credentials in cloud environment settings. Groq uses GROQ_API_KEY. Nova uses the boto3 credential chain and region, including an IAM role when configured. Bedrock read-only preflight checks regional IMAGE capability, entitlement and model authorization, and looks up an active matching system inference profile when direct on-demand invocation is unavailable. A successful catalog check cannot establish permission to invoke the chosen resource. Review IAM permissions, cross-region routing, account eligibility and any applicable billing credits in the account. The budget calculation assumes zero promotional credit.

After approval to use the provider API, use `check groq` or `check bedrock` for read-only checks. For Groq, check the exact model ID in the account catalog and the current vision documentation. The API model listing may omit modalities. A dated manual confirmation is supported for a run when the catalog omits that field. It cannot override an explicit text-only modality list. Review the account's request and token limits, supported image sizes, maximum completion length, and current prices for the deployment. No alternate model is selected automatically.

[Groq vision](https://console.groq.com/docs/vision) · [Groq models and pricing](https://groq.com/pricing) · [Groq limits](https://console.groq.com/docs/rate-limits) · [Nova 2 Lite model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-2-lite.html) · [Bedrock pricing](https://aws.amazon.com/bedrock/pricing/)

Copy `evaluation-limits.json` to the ignored `.work/` directory. Under `evaluation.hosted_rates`, use the exact model ID as the key. Supply the verified positive numeric fields `input_usd_per_million`, `output_usd_per_million`, and `context_tokens` (the full context window, including image tokens), and `verified_on` as today's ISO date on the execution machine. Bedrock also needs the priced `region`. For Groq, `vision_verified_on` can record the date you confirmed image input for this exact model in official documentation. Use the highest applicable rate across the planned requests, including routing and token tiers. Leave unverified rates absent.

```sh
.venv/bin/python -m src.evaluation quote groq --config .work/limits.json --count 5
```

The quote budgets the full model context at the input rate plus 96 tokens at the output rate per request. Obtain explicit approval for the model, count and USD amount. Only then enable paid inference in the private config and use the same arguments with `run`, a fresh `--output`, and `--approve-usd AMOUNT`. SDK retries are disabled. The first failed request stops further calls. An interrupted run retains completed receipts. Re-running in a fresh directory issues new requests and requires a new budget. The legacy event endpoint also checks the task limit, current pricing and explicit approval via its `--limits` and `--approve-usd` options.

## Interpret the results

| Artifact | Contents |
|---|---|
| run.json | Selected tasks, manifest fingerprint, provider, model, preflight outcome and budget |
| receipts.json | One record per selected task, UTC timestamp, raw text when enabled, normalized answer, correctness, latency, available usage, estimated token cost and error |
| references.json | Evaluator-only expected answers, family and capture condition |
| summary.json | Status counts, accuracy with denominators, paired metrics, latency and usage |

The runner validates the dataset, checks the selected pixel hashes, and re-encodes RGB pixels without metadata. Providers receive those bytes and the generated question. The evaluator joins references after inference. Each output directory holds one provider and mode. A successful response is REAL_MODEL_EVALUATION or MOCK_EVALUATION. Errors, empty replies and truncated replies are FAILED_EVALUATION. Unattempted tasks are SKIPPED_EVALUATION. The CLI exits nonzero for a failed or skipped batch.

Accuracy counts attempted failures and unparseable responses as incorrect. Skips are excluded. Cross-panel accuracy uses nutrition arithmetic. Product discrimination covers answerable nutrition, declaration and storage tasks where using the distractor pack would change the answer. Counterfactual consistency is the fraction of complete intervention pairs with both answers correct. Abstention precision and recall use the exact normalized CANNOT DETERMINE label. False assurance measures NO replies among declaration and sufficiency tasks whose reference is YES or CANNOT DETERMINE. Response failure includes malformed, truncated, unparseable and exception outcomes. Average latency covers adapter calls and excludes dataset validation and preflight. Missing denominators and unknown totals are null. Known usage subtotals include only reported values. Token-derived costs are estimates; the billing account is authoritative.

## Compare measured runs

Use `python -m src.evaluation.compare LEFT_RUN RIGHT_RUN` to count tasks solved by both models, only one model, or neither. The comparison requires completed real-model receipts, matching manifest and source pixel hashes, and identical task IDs. For matching input modes it also checks the model-facing PNG hashes when recorded by both runs. Earlier receipts retain the source pixel check. Comparing original images with blank controls measures sensitivity to visible evidence while preserving questions and references. [CPU VQA setup](albef-cpu.md) · [Measured results](../submission/evaluation/README.md)
