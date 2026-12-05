from io import BytesIO
from pathlib import Path

from PIL import Image

from eval.runner import MAX_TOKENS
from .base import Reply, Unavailable, VisionModelProvider


class TransformersVision(VisionModelProvider):
    """One cached snapshot on one CUDA device. Preflight never downloads weights."""

    def validate_configuration(self):
        try:
            import torch
        except ImportError:
            raise Unavailable(
                "PyTorch is missing; local inference requires CUDA"
            ) from None
        if not torch.cuda.is_available():
            raise Unavailable("CUDA device unavailable")
        free, _ = torch.cuda.mem_get_info()
        if free < self.min_gib * 2**30:
            raise Unavailable(f"Need {self.min_gib} GiB free VRAM for this FP16 preset")
        try:
            from huggingface_hub import snapshot_download

            self.snapshot = snapshot_download(self.model_id, local_files_only=True)
        except (ImportError, OSError) as exc:
            raise Unavailable(
                "Missing huggingface_hub or cached model snapshot"
            ) from exc
        self.version = Path(self.snapshot).name

    def validate_image_support(self):
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        self.processor = AutoProcessor.from_pretrained(
            self.snapshot, local_files_only=True
        )
        if getattr(self.processor, "image_processor", None) is None:
            raise Unavailable("Snapshot lacks an image processor")
        self.model = AutoModelForImageTextToText.from_pretrained(
            self.snapshot,
            torch_dtype=torch.float16,
            device_map={"": "cuda:0"},
            attn_implementation="sdpa",
            local_files_only=True,
        ).eval()

    def evaluate(self, image, question):
        import torch

        picture = Image.open(BytesIO(image)).convert("RGB")
        messages = [
            {
                "role": "user",
                "content": [{"type": "image"}, {"type": "text", "text": question}],
            }
        ]
        prompt = self.processor.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=False
        )
        inputs = self.processor(
            text=[prompt], images=[picture], return_tensors="pt"
        ).to(self.model.device, dtype=self.model.dtype)
        with torch.inference_mode():
            generated = self.model.generate(
                **inputs, max_new_tokens=MAX_TOKENS, do_sample=False
            )
        length = inputs.input_ids.shape[1]
        tokens = generated[0, length:]
        return Reply(
            self.processor.batch_decode(tokens[None, :], skip_special_tokens=True)[0],
            length,
            len(tokens),
            len(tokens) == MAX_TOKENS,
        )
