# Reproduce the ALBEF visual question-answering baseline

TorchMultimodal publishes an ALBEF checkpoint fine-tuned for visual question answering. It accepts an image and question and ranks a fixed list of 3,128 answers. PACKSENSE uses the complete published list for every example. The model has access to neither the task reference nor any task-specific list of candidate answers. The published list omits `CANNOT DETERMINE`, which limits attainable accuracy on concealed declarations.

Use the repository root on a Linux x86-64 CPU machine with Python 3.12. The project virtual environment can run the factory and optical baseline independently. This setup uses an isolated environment for CPU PyTorch. The checkpoint occupies 2.51 GB on disk. Installation requires Internet access to the package repositories and upstream assets. Inference runs offline.

```sh
mkdir -p .work/albef
python3.12 -m venv .work/albef/venv
.work/albef/venv/bin/pip install --index-url https://download.pytorch.org/whl/cpu torch==2.8.0 torchvision==0.23.0
.work/albef/venv/bin/pip install -r requirements.txt ruamel.yaml==0.18.16 iopath==0.1.10 tokenizers==0.22.1
git clone https://github.com/facebookresearch/multimodal.git .work/albef/upstream
git -C .work/albef/upstream checkout --detach e54f602d1cb33f8a5deb3540955271c4223f7c9c
curl --fail --location https://download.pytorch.org/models/multimodal/albef/finetuned_vqa_checkpoint.pt -o .work/albef/finetuned_vqa_checkpoint.pt
curl --fail --location https://download.pytorch.org/torchmultimodal/examples/albef/assets/vqa_data.zip -o .work/albef/vqa_data.zip
unzip -p .work/albef/vqa_data.zip vqa_data/answer_list.json > .work/albef/answer_list.json
curl --fail --location https://raw.githubusercontent.com/NVIDIA/DeepLearningExamples/729963dd47e7c8bd462ad10bfac7a7b0b604e6dd/PaddlePaddle/LanguageModeling/BERT/vocab/bert-base-uncased-vocab.txt -o .work/albef/vocab.txt
```

Set the upstream source path and the number of CPU threads before running. Use a fresh output directory for each invocation.

```sh
export PYTHONPATH="$PWD/.work/albef/upstream"
export OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 TOKENIZERS_PARALLELISM=false
.work/albef/venv/bin/python -m src.evaluation run albef --output evaluation-output/albef-smoke
```

For the ten-task experiment, append `--count 10 --config submission/evaluation/local-limits.json`. Repeat with `--blank-image` in another output directory for the paired visual ablation. For the balanced benchmark, use `--tasks tasks/benchmark --count 80 --config submission/evaluation/local-limits.json`. The control preserves the question and source image size. All ten references remain in the denominator, including the two concealed declarations.

The adapter applies the upstream 384 × 384 bicubic image transform, channel normalization, uncased BERT WordPiece tokenization, and question punctuation removal. It reranks 128 candidates according to the published evaluation config and returns the first-ranked answer verbatim. The manifest and checkpoint fingerprints, candidate-list size and hash, and input mode are recorded per run. The answer list belongs to the pretrained VQA system; it is independent of the PACKSENSE task generator.

[Upstream ALBEF VQA example](https://github.com/facebookresearch/multimodal/blob/e54f602d1cb33f8a5deb3540955271c4223f7c9c/examples/albef/vqa_with_albef.ipynb) · [Upstream evaluation configuration](https://github.com/facebookresearch/multimodal/blob/e54f602d1cb33f8a5deb3540955271c4223f7c9c/examples/albef/configs/vqa.yaml)

The checkpoint used here has SHA-256 `1c074fb72939c780835aadda312d7b5b15058124d72de2d9f3d42caa758524ee`. The adapter checks fingerprints before loading and uses PyTorch's weights-only loader. As a setup check, this build reproduced the upstream notebook's first prediction, `no` for “Is this a train station?”, on its supplied photograph. That example is excluded from every PACKSENSE metric.
