import os

from eval.runner import MAX_TOKENS, messages
from .base import Hosted, Reply, Unavailable


class GroqVision(Hosted):
    name = "groq"
    model_id = "qwen/qwen3.8-27b"

    def validate_configuration(self):
        from groq import Groq

        if not os.getenv("GROQ_API_KEY"):
            raise Unavailable("GROQ_API_KEY is missing")
        self.client = Groq(base_url="https://api.groq.com", max_retries=0, timeout=60)
        model = self.client.models.retrieve(self.model_id)
        if model.id != self.model_id or getattr(model, "active", True) is False:
            raise Unavailable("Requested Groq model is unavailable")
        self.model_info = model.model_dump()

    def validate_image_support(self):
        # Listing a model by name alone does not verify image capability.
        modalities = self.model_info.get("input_modalities")
        if modalities is None and getattr(self, "reviewed_vision", False):
            return
        if "image" not in (modalities or []):
            raise Unavailable(
                "Groq catalog does not confirm image input for this model"
            )

    def request(self, image, question):
        result = self.client.chat.completions.create(
            model=self.model_id,
            messages=messages(question, image),
            temperature=0,
            max_completion_tokens=MAX_TOKENS,
        )
        choice = result.choices[0]
        usage = result.usage
        return Reply(
            choice.message.content,
            usage.prompt_tokens if usage else None,
            usage.completion_tokens if usage else None,
            choice.finish_reason == "length",
        )
