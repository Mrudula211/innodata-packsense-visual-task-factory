"""The only task data crossing this boundary are PNG pixels and the question."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


class Unavailable(RuntimeError):
    """A safe, operator-facing preflight diagnosis."""


@dataclass(frozen=True)
class Reply:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    truncated: bool = False
    observed_text: list[str] | None = None


class VisionModelProvider(ABC):
    method = "local"
    version = None
    paid = False
    mock = False

    def get_model_metadata(self):
        return dict(
            provider=self.name,
            model_id=self.model_id,
            model_version=self.version,
            inference_method=self.method,
        )

    @abstractmethod
    def validate_configuration(self):
        """Raise Unavailable when the requested deployment cannot run."""

    @abstractmethod
    def validate_image_support(self):
        """Raise Unavailable unless this deployment accepts images."""

    @abstractmethod
    def evaluate(self, image: bytes, question: str) -> Reply:
        """Generate one reply."""


class Mock(VisionModelProvider):
    name = "mock"
    model_id = "constant-abstention"
    method = "mock"
    mock = True

    def validate_configuration(self):
        pass

    def validate_image_support(self):
        pass

    def evaluate(self, image, question):
        return Reply("CANNOT DETERMINE")


class Hosted(VisionModelProvider):
    method = "API"
    paid = True

    def __init__(self):
        self.remaining = 0

    def evaluate(self, image, question):
        if self.remaining <= 0:
            raise Unavailable("No approved hosted requests remaining")
        self.remaining -= 1
        return self.request(image, question)

    @abstractmethod
    def request(self, image, question):
        """Send a single request with SDK retries disabled."""
