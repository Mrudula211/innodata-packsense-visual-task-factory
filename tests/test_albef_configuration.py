import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.evaluation.providers.albef import ALBEFVQA
from src.evaluation.providers.base import Unavailable


class ALBEFConfigurationTests(unittest.TestCase):
    def test_incomplete_checkpoint_fails_before_model_loading(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "finetuned_vqa_checkpoint.pt").write_bytes(b"incomplete")
            with patch.dict(os.environ, {"PACKSENSE_ALBEF_DIR": tmp}):
                with self.assertRaisesRegex(Unavailable, "download is incomplete"):
                    ALBEFVQA().validate_configuration()
