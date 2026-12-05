"""CPU ALBEF VQA using the public TorchMultimodal model and fixed answer list."""

import hashlib
import json
import os
import re
from io import BytesIO
from pathlib import Path

from PIL import Image

from .base import Reply, Unavailable, VisionModelProvider


class ALBEFVQA(VisionModelProvider):
    name = "albef"
    model_id = "TorchMultimodal/ALBEF-VQA"
    asset_hashes = {
        "finetuned_vqa_checkpoint.pt": "1c074fb72939c780835aadda312d7b5b15058124d72de2d9f3d42caa758524ee",
        "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
        "answer_list.json": "ab4f2c69f0bc99604e875a62ac7ffbfe1f27b9cf6cf6c62d623ec9acd76edc92",
    }

    def validate_configuration(self):
        self.assets = Path(os.environ.get("PACKSENSE_ALBEF_DIR", ".work/albef"))
        self.checkpoint = self.assets / "finetuned_vqa_checkpoint.pt"
        if self.checkpoint.is_file() and self.checkpoint.stat().st_size != 2510718971:
            raise Unavailable("ALBEF checkpoint download is incomplete")
        for name, expected in self.asset_hashes.items():
            path = self.assets / name
            if not path.is_file():
                raise Unavailable(f"Missing ALBEF asset: {name}")
            with path.open("rb") as handle:
                fingerprint = hashlib.file_digest(handle, "sha256").hexdigest()
            if fingerprint != expected:
                raise Unavailable(f"Unexpected ALBEF asset fingerprint: {name}")
            if name == self.checkpoint.name:
                self.version = fingerprint

    def validate_image_support(self):
        import torch
        from ruamel.yaml import YAML
        from examples.albef import model as upstream
        from tokenizers import BertWordPieceTokenizer
        from torchvision import transforms

        config = Path(upstream.__file__).parent / "configs/vqa.yaml"
        settings = YAML(typ="safe").load(config.read_text())
        self.k = settings["eval_args"]["k_test"]
        self.model = upstream.albef_model_for_vqa(settings)
        state = torch.load(self.checkpoint, weights_only=True, map_location="cpu")
        self.model.load_state_dict(state, strict=True)
        self.model.eval()
        self.tokenizer = BertWordPieceTokenizer(
            str(self.assets / "vocab.txt"), lowercase=True
        )
        self.answers = json.loads((self.assets / "answer_list.json").read_text())
        candidates = self.tokenizer.encode_batch(self.answers)
        self.answer_ids = torch.nn.utils.rnn.pad_sequence(
            [torch.tensor(a.ids) for a in candidates], batch_first=True, padding_value=0
        )
        self.answer_mask = self.answer_ids.ne(0).long()
        self.transform = transforms.Compose(
            [
                transforms.Resize(
                    (384, 384), interpolation=transforms.InterpolationMode.BICUBIC
                ),
                transforms.ToTensor(),
                transforms.Normalize(
                    (0.48145466, 0.4578275, 0.40821073),
                    (0.26862954, 0.26130258, 0.27577711),
                ),
            ]
        )

    def get_model_metadata(self):
        metadata = super().get_model_metadata()
        if hasattr(self, "answer_ids"):
            metadata.update(
                answer_vocabulary_size=len(self.answers),
                rerank_candidates=self.k,
                input_resolution=[384, 384],
                answer_list_sha256=self.asset_hashes["answer_list.json"],
            )
        return metadata

    def evaluate(self, image, question):
        import torch

        # ALBEF's question preprocessing strips punctuation and the trailing SEP token.
        query = (
            re.sub(r"""[,.'!?"()*#:;~]""", "", question)
            .replace("-", " ")
            .replace("/", " ")
        )
        ids = self.tokenizer.encode(query.rstrip()).ids[:-1]
        text = torch.tensor([ids])
        with Image.open(BytesIO(image)) as src:
            pixels = self.transform(src.convert("RGB")).unsqueeze(0)
        with torch.inference_mode():
            ranked, _ = self.model(
                pixels,
                text,
                text.ne(0).long(),
                self.answer_ids,
                self.answer_mask,
                k=self.k,
                is_train=False,
            )
        return Reply(self.answers[int(ranked[0, 0])])
