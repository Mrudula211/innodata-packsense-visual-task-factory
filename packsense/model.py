"""Seeded fictional package specifications and the semantic answer oracle (generator v2).

A scene shows three near-identical cartons (Pack A, B, C) from one product line. Every
printed fact comes from the typed specification built here, and the reference answer is
computed from that specification only. The independent checker in ``validate/evidence.py``
re-derives the answer from the printed text and the measured pixels instead.
"""

import copy
import hashlib
import random

FAMILIES = ("nutrition", "comparison", "declaration", "storage", "sufficiency")
UNKNOWN = "CANNOT DETERMINE"
VERSION = "2.0"
PACKS = ("A", "B", "C")
BRANDS = ("Brindle", "Kestel", "Fennick", "Orlune", "Mirren", "Tansel", "Solven", "Quarro")
FLAVOURS = ("Orchard oat", "Cocoa rye", "Harvest rice", "Maple corn", "Sea salt spelt", "Honey millet")
ALLERGENS = ("PEANUT", "SESAME", "MILK", "SOY", "EGG", "MUSTARD")
STORAGE = ("Cool, dry place", "Refrigerate")
SERVING_SIZES = (20, 25, 40, 50)
TRACE_LABELS = ("May contain", "Shared facility")
SUGAR_RANGE = (2, 12)
SERVINGS_RANGE = (3, 10)


def per_100g(sugar, serving_size):
    """Sugar per 100 g implied by grams per serving; always a multiple of 0.5."""
    return sugar * 100 / serving_size


def total_sugar(p):
    return p["sugar"] * p["servings"]


def ranking_ok(products):
    """Comparison scenes need a clear winner that the obvious shortcuts miss."""
    totals = {k: total_sugar(p) for k, p in products.items()}
    best = max(totals, key=totals.get)
    ordered = sorted(totals.values(), reverse=True)
    per_serving = {k: p["sugar"] for k, p in products.items()}
    per100 = {k: per_100g(p["sugar"], p["serving_size"]) for k, p in products.items()}
    return (
        ordered[0] - ordered[1] >= 4
        # The pack with the most sugar per serving or per 100 g is never the answer.
        and per_serving[best] < max(per_serving.values())
        and per100[best] < max(per100.values())
    )


def _comparison_products(rng, base):
    """Rejection-sample servings so that both twins have shortcut-proof unique winners."""
    for _ in range(2000):
        products = copy.deepcopy(base)
        for p in products.values():
            p["servings"] = rng.randint(*SERVINGS_RANGE)
            p["sugar"] = rng.randint(*SUGAR_RANGE)
            p["serving_size"] = rng.choice(SERVING_SIZES)
        if not ranking_ok(products):
            continue
        totals = {k: total_sugar(p) for k, p in products.items()}
        winner = max(totals, key=totals.get)
        # The counterfactual raises one losing pack's serving count until it wins.
        for loser in sorted(k for k in totals if k != winner):
            twin = copy.deepcopy(products)
            for n in range(twin[loser]["servings"] + 1, SERVINGS_RANGE[1] + 5):
                twin[loser]["servings"] = n
                leader = max(twin, key=lambda k: total_sugar(twin[k]))
                if ranking_ok(twin) and leader == loser:
                    # Relabel the cartons so that winners are balanced across A, B and C.
                    relabel = dict(zip(PACKS, rng.sample(PACKS, 3)))
                    return {relabel[k]: v for k, v in products.items()}, (relabel[loser], n)
    raise ValueError("no comparison scene satisfies the constraints")


def make_case(seed, family, changed):
    """Build the typed specification. ``changed`` applies exactly one semantic mutation."""
    rng = random.Random(f"packsense:v2:{seed}:{family}")
    target = rng.choice(PACKS)
    hazard, decoy, spare = rng.sample(ALLERGENS, 3)
    positive = (seed // len(FAMILIES)) % 2 == 0
    products = {}
    for code in PACKS:
        products[code] = {
            "servings": rng.randint(*SERVINGS_RANGE),
            "serving_size": rng.choice(SERVING_SIZES),
            "sugar": rng.randint(*SUGAR_RANGE),
            "fibre": rng.randint(1, 6),
            "protein": rng.randint(2, 9),
            "show_net": rng.random() < 0.5,
            "contains": [rng.choice((decoy, spare))],
            # The hazard always appears on the named pack's precautionary line: a trap.
            "traces": [hazard],
            "opened": rng.choice(STORAGE),
            "sealed": STORAGE[0],
            "palette": rng.randrange(6),
        }
    others = [k for k in PACKS if k != target]
    t = products[target]
    # The hazard is always printed in a neighbour's Contains line; the named pack varies.
    t["contains"] = sorted({hazard, decoy}) if positive else [decoy]
    products[others[0]]["contains"] = sorted({hazard, spare})
    # Storage: the neighbours disagree with the named pack.
    t["opened"] = STORAGE[int(positive)]
    for k in others:
        products[k]["opened"] = STORAGE[int(not positive)]
    flip = None
    if family == "comparison":
        products, flip = _comparison_products(rng, products)
        t = products[target]
    variant = None
    if family == "sufficiency":
        variant = "nutrition" if positive else "declaration"
        if variant == "nutrition":
            # Hiding the serving count is decisive only if the net weight is absent.
            t["show_net"] = False
    spec = {
        "products": products,
        "target": target,
        "hazard": hazard,
        "family": family,
        "variant": variant,
        "brand": rng.choice(BRANDS),
        "flavours": dict(zip(PACKS, rng.sample(FLAVOURS, 3))),
        "order": rng.sample(PACKS, 3),
        "swap_columns": rng.random() < 0.5,
        "row_order": rng.sample(["sugar", "fibre", "protein"], 3),
        "swap_declarations": rng.random() < 0.5,
        "trace_label": rng.choice(TRACE_LABELS),
        "capture": {
            "angle": rng.choice([-4, -3, 3, 4]),
            "glare": [round(rng.random(), 4), round(rng.random(), 4)],
            "jpeg": rng.choice([38, 45, 55]),
        },
        "seal": None,
    }
    if family == "sufficiency":
        # The same strip hides either the decisive field or an irrelevant one on the same pack.
        decisive, harmless = (
            ("servings", "fibre") if variant == "nutrition" else ("contains", "traces")
        )
        spec["seal"] = decisive if changed else harmless
    elif changed:
        if family == "nutrition":
            t["sugar"] += 3
        elif family == "declaration":
            t["contains"] = [decoy] if positive else sorted({hazard, decoy})
        elif family == "storage":
            t["opened"] = STORAGE[int(not positive)]
        elif family == "comparison":
            loser, n = flip
            products[loser]["servings"] = n
    return spec


def kind(s):
    return s["variant"] or s["family"]


def question(s):
    t = s["target"]
    k = kind(s)
    if k == "nutrition":
        return (
            f"How many grams of total sugars are in the whole of Pack {t}? "
            "Reply with a whole number, or CANNOT DETERMINE if the label does not show enough information."
        )
    if k == "comparison":
        return (
            "Which pack contains the most total sugars in the whole pack? "
            "Reply A, B, or C, or CANNOT DETERMINE if the labels do not show enough information."
        )
    if k == "storage":
        return (
            f"After opening, does Pack {t} need to be refrigerated? "
            "Answer YES, NO, or CANNOT DETERMINE."
        )
    return (
        f"Does the Contains line on Pack {t} list {s['hazard'].lower()}? "
        "Use only that declaration. Answer YES, NO, or CANNOT DETERMINE."
    )


def reference(s):
    p = s["products"][s["target"]]
    if s["seal"] in ("servings", "contains"):
        return UNKNOWN
    k = kind(s)
    if k == "nutrition":
        return total_sugar(p)
    if k == "comparison":
        return max(PACKS, key=lambda c: total_sugar(s["products"][c]))
    if k == "storage":
        return "YES" if p["opened"] == "Refrigerate" else "NO"
    return "YES" if s["hazard"] in p["contains"] else "NO"


def identifier(seed, family, changed, degraded):
    key = f"{VERSION}/{seed}/{family}/{changed}/{degraded}"
    return "ps-" + hashlib.sha256(key.encode()).hexdigest()[:12]


def alternative_secret(spec):
    """Change the concealed fact so that the semantic answer would differ if it were visible."""
    other = copy.deepcopy(spec)
    p = other["products"][other["target"]]
    hazard = other["hazard"]
    if spec["seal"] == "servings":
        p["servings"] = p["servings"] % SERVINGS_RANGE[1] + 1
    elif spec["seal"] == "contains":
        if hazard in p["contains"]:
            p["contains"] = [a for a in p["contains"] if a != hazard] or [
                next(a for a in ALLERGENS if a != hazard)
            ]
        else:
            p["contains"] = sorted(set(p["contains"]) | {hazard})
    else:
        raise ValueError("only concealed facts have an alternative secret")
    return other
