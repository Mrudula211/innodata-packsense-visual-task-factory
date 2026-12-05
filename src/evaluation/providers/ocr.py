"""English Tesseract LSTM recognition with explicit rules for two-carton labels."""

import re
import hashlib
from pathlib import Path
import subprocess
from io import BytesIO

from PIL import Image
from .base import Reply, Unavailable, VisionModelProvider

ABSTAIN = "CANNOT DETERMINE"


def read_answer(panels, question):
    """Select by the observed pack name, then read only the requested row."""
    target = re.search(r"\bpack ([AB])\b", question, re.I)
    if not target:
        return ABSTAIN
    identity = rf"^\s*pack\s*{target[1]}\b"
    matches = [panel for panel in panels if re.search(identity, panel, re.I | re.M)]
    if len(matches) != 1:
        return ABSTAIN
    lines = matches[0].lower().splitlines()

    def field(pattern):
        values = [m[1] for line in lines if (m := re.search(pattern, line.strip()))]
        return values[0] if len(values) == 1 else None

    if "grams" in question.lower():
        servings = field(r"\b(\d+)\s+servings per pack\b")
        sugar = field(r"^total sugars\s+(\d+)\s*g$")
        return str(int(servings) * int(sugar)) if servings and sugar else ABSTAIN
    if "refrigerate" in question.lower():
        instruction = field(r"^after opening\s+(.+)$")
        return {"refrigerate": "YES", "cool, dry place": "NO"}.get(instruction, ABSTAIN)
    asked = re.search(r"\blist ([a-z]+)\?", question.lower())
    declaration = field(r"^contains\s+([a-z]+)$")
    if asked and declaration:
        return "YES" if asked[1] == declaration else "NO"
    return ABSTAIN


class TesseractOCR(VisionModelProvider):
    name = "ocr"
    model_id = "Tesseract English LSTM + PACKSENSE label rules v1"

    def validate_configuration(self):
        try:
            info = subprocess.check_output(
                ["tesseract", "--version"], text=True, timeout=10
            )
            languages = subprocess.check_output(
                ["tesseract", "--list-langs"], text=True, timeout=10
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise Unavailable("Tesseract CLI unavailable") from exc
        if "eng" not in languages.splitlines():
            raise Unavailable("Install Tesseract English traineddata")
        self.version = info.splitlines()[0]
        self.png_supported = "libpng" in info
        location = re.search(r'"([^"]+)"', languages.splitlines()[0])
        if location:
            weights = Path(location[1]) / "eng.traineddata"
            if weights.is_file():
                self.weights_sha256 = hashlib.sha256(weights.read_bytes()).hexdigest()

    def get_model_metadata(self):
        return dict(
            **super().get_model_metadata(),
            weights_sha256=getattr(self, "weights_sha256", None),
        )

    def validate_image_support(self):
        if not self.png_supported:
            raise Unavailable("Tesseract build lacks PNG support")

    def evaluate(self, image, question):
        panels = []
        with Image.open(BytesIO(image)) as picture:
            middle = picture.width // 2
            for left, right in ((0, middle), (middle, picture.width)):
                buffer = BytesIO()
                picture.crop((left, 0, right, picture.height)).save(
                    buffer, format="PNG"
                )
                result = subprocess.run(
                    [
                        "tesseract",
                        "stdin",
                        "stdout",
                        "-l",
                        "eng",
                        "--oem",
                        "1",
                        "--psm",
                        "6",
                    ],
                    input=buffer.getvalue(),
                    capture_output=True,
                    check=True,
                    timeout=30,
                )
                panels.append(result.stdout.decode("utf-8"))
        return Reply(read_answer(panels, question), observed_text=panels)
