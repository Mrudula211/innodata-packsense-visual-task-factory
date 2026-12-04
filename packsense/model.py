"""Seeded fictional package specifications and the semantic answer oracle."""

import copy
import hashlib
import random

FAMILIES = ("nutrition", "declaration", "storage", "sufficiency")
UNKNOWN = "CANNOT DETERMINE"
VERSION = "1.0"
NAMES = ("Brindle", "Kestel", "Fennick", "Orlune", "Mirren", "Tansel", "Solven")
FLAVOURS = ("Orchard oat", "Cocoa rye", "Harvest rice", "Maple corn")
ALLERGENS = ("PEANUT", "SESAME", "MILK", "SOY")
STORAGE = ("Cool, dry place", "Refrigerate")


def make_case(seed, family, changed):
    rng = random.Random(f"packsense:v1:{seed}:{family}")
    target = rng.choice("AB")
    other = "B" if target == "A" else "A"
    hazard, decoy = rng.sample(ALLERGENS, 2)
    brand, flavour = rng.choice(NAMES), rng.choice(FLAVOURS)
    products = {}
    for code in "AB":
        products[code] = {
            "servings": rng.randint(3, 9),
            "sugar": rng.randint(2, 9),
            "fibre": rng.randint(1, 4),
            "contains": rng.choice((hazard, decoy)),
            "traces": hazard,
            "opened": rng.choice(STORAGE),
            "sealed": STORAGE[0],
        }
    # Alternate the base class across scene seeds; counterfactuals balance it exactly.
    positive = (seed // 4) % 2 == 0
    products[target]["contains"] = hazard if positive else decoy
    products[other]["contains"] = decoy if positive else hazard
    products[target]["opened"] = STORAGE[int(positive)]
    products[other]["opened"] = STORAGE[int(not positive)]
    products[other]["sugar"] = products[target]["sugar"] % 9 + 1
    products[other]["servings"] = products[target]["servings"] % 9 + 1
    route = {
        "nutrition": "sugar",
        "declaration": "contains",
        "storage": "opened",
        "sufficiency": "seal",
    }[family]
    if changed:
        p = products[target]
        if route == "sugar":
            p["sugar"] += 2
        elif route == "contains":
            p["contains"] = decoy if positive else hazard
        elif route == "opened":
            p["opened"] = STORAGE[int(not positive)]
    spec = {
        "products": products,
        "target": target,
        "hazard": hazard,
        "family": family,
        "brand": brand,
        "flavour": flavour,
        "order": rng.sample(["A", "B"], 2),
        "palette": rng.randrange(4),
        "swap_rows": rng.choice([True, False]),
        "angle": rng.choice([-2, 2]),
        "scale": rng.choice([0.75, 0.8]),
        "blur": rng.choice([0.35, 0.55]),
        "seal": ("contains" if changed else "traces")
        if family == "sufficiency"
        else None,
    }
    return spec


def question(s):
    t = s["target"]
    if s["family"] == "nutrition":
        return f"How many grams of total sugars are in one entire Pack {t}? Reply with the whole number."
    if s["family"] == "storage":
        return f"Does Pack {t} instruct the reader to refrigerate it after opening? Answer YES, NO, or CANNOT DETERMINE."
    return (
        f"Does the Contains line on Pack {t} list {s['hazard'].lower()}? "
        "Use only that declaration. Answer YES, NO, or CANNOT DETERMINE."
    )


def reference(s):
    p = s["products"][s["target"]]
    if s["family"] == "nutrition":
        return p["sugar"] * p["servings"]
    if s["family"] == "storage":
        yes = p["opened"] == "Refrigerate"
    elif s["seal"] == "contains":
        return UNKNOWN
    else:
        yes = p["contains"] == s["hazard"]
    return "YES" if yes else "NO"


def identifier(seed, family, changed, degraded):
    key = f"{VERSION}/{seed}/{family}/{changed}/{degraded}"
    return "ps-" + hashlib.sha256(key.encode()).hexdigest()[:12]


def alternative_secret(spec):
    other = copy.deepcopy(spec)
    p = other["products"][other["target"]]
    p["contains"] = (
        next(a for a in ALLERGENS if a != p["contains"])
        if p["contains"] == other["hazard"]
        else other["hazard"]
    )
    return other
