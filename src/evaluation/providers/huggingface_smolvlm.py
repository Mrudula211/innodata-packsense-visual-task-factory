from .huggingface import TransformersVision


class SmolVLM(TransformersVision):
    name = "smolvlm"
    model_id = "HuggingFaceTB/SmolVLM2-2.2B-Instruct"
    min_gib = 8
