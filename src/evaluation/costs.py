import math
from datetime import date

from eval.runner import MAX_TOKENS
from .providers.base import Unavailable


def cost(rates, inp, out):
    if rates is None or inp is None or out is None:
        return None
    return (
        inp * rates["input_usd_per_million"] + out * rates["output_usd_per_million"]
    ) / 1e6


def quote(model_id, settings, count):
    rates = settings["hosted_rates"].get(model_id, {})
    for key in ("input_usd_per_million", "output_usd_per_million", "context_tokens"):
        value = rates.get(key)
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise Unavailable(
                "Verified pricing and context limit required for the exact model"
            )
    if rates.get("verified_on") != date.today().isoformat():
        raise Unavailable(
            "Refresh deployment pricing and limits before estimating spend"
        )
    return rates, cost(rates, rates["context_tokens"], MAX_TOKENS) * count


def authorize(settings, estimate, approved_usd):
    if (
        settings["enable_paid_inference"] is not True
        or settings["require_cost_approval"] is not True
        or approved_usd is None
        or not math.isfinite(approved_usd)
        or estimate > approved_usd
    ):
        raise Unavailable("Paid run disabled or estimate exceeds explicit approval")
