from .huggingface import TransformersVision


class QwenVL(TransformersVision):
    name = "qwen"
    model_id = "Qwen/Qwen3-VL-4B-Instruct"
    min_gib = 12
