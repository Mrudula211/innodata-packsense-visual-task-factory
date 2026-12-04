"""Recover the answer from positioned print and check visible glyphs in the final PNG."""

import math
import re

from PIL import Image, ImageChops, ImageDraw

from packsense.render import SIZE, font


def require(condition, message):
    if not condition:
        raise ValueError(message)


def overlap(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(
        0, min(a[3], b[3]) - max(a[1], b[1])
    )


def pixel_check(image, item, angle, scale):
    x, y, r, b = item["box"]
    require(r > x and b > y and (b - y) * scale >= 12, "evidence too small")
    rad = math.radians(-angle)
    for px, py in ((x, y), (r, y), (r, b), (x, b)):
        dx, dy = px - SIZE[0] / 2, py - SIZE[1] / 2
        tx = SIZE[0] / 2 + dx * math.cos(rad) - dy * math.sin(rad)
        ty = SIZE[1] / 2 + dx * math.sin(rad) + dy * math.cos(rad)
        require(0 <= tx < SIZE[0] and 0 <= ty < SIZE[1], "clipped evidence")
    # Test the actual stroke pattern, not just a nonempty or dark bounding box.
    template = Image.new("L", (r - x, b - y))
    ax, ay = item["origin"]
    ImageDraw.Draw(template).text(
        (ax - x, ay - y),
        item["text"],
        anchor="lt",
        fill=255,
        font=font(item["size"], item["face"]),
    )
    expected = template.point(lambda v: 255 if v >= 128 else 0)
    observed = (
        image.crop((x, y, r, b)).convert("L").point(lambda v: 255 if v < 131 else 0)
    )
    both = ImageChops.darker(expected, observed).histogram()[255]
    either = ImageChops.lighter(expected, observed).histogram()[255]
    iou = both / max(1, either)
    require(iou >= 0.73, f"glyph mismatch at {item['text']!r}: {iou:.3f}")
    return iou


def inspect(image, fields, masks, question, angle=0, scale=1):
    require(image.size == SIZE, "unexpected image dimensions")
    upright = (
        image.rotate(-angle, resample=Image.Resampling.BICUBIC) if angle else image
    )
    target = re.search(r"Pack ([AB])\b", question)[1]
    ids = [a for a in fields if a["text"] in ("PACK A", "PACK B")]
    require(
        sorted(a["text"] for a in ids) == ["PACK A", "PACK B"],
        "ambiguous pack identity",
    )
    identity = next(a for a in ids if a["text"] == "PACK " + target)
    # Bind by x-position and shared printed baseline. Do not trust field keys or pack tags.
    left = identity["origin"][0] - 24
    panel = [a for a in fields if left <= a["origin"][0] < left + 540]
    required = [identity]

    def by_row(name):
        labels = [a for a in panel if a["text"] == name]
        require(len(labels) == 1, "missing or ambiguous row " + name)
        label = labels[0]
        values = [
            a
            for a in panel
            if a["origin"][0] > label["origin"][0]
            and a["origin"][1] == label["origin"][1]
        ]
        require(len(values) == 1, "missing or ambiguous value for " + name)
        required.extend([label, values[0]])
        return values[0]

    if "grams" in question:
        counts = [a for a in panel if re.fullmatch(r"\d+ servings per pack", a["text"])]
        require(len(counts) == 1, "ambiguous serving count")
        required.extend(counts)
        value = by_row("Total sugars")
        answer = int(counts[0]["text"].split()[0]) * int(
            re.fullmatch(r"(\d+) g", value["text"])[1]
        )
    elif "refrigerate" in question:
        value = by_row("After opening")
        require(
            value["text"] in ("Refrigerate", "Cool, dry place"),
            "unrecognised instruction",
        )
        answer = "YES" if value["text"] == "Refrigerate" else "NO"
    else:
        value = by_row("Contains")
        hazard = re.search(r"list (\w+)\?", question)[1].upper()
        answer = "YES" if hazard in value["text"].split() else "NO"

    qualities = []
    coverage = []
    for item in required:
        box = item["box"]
        area = (box[2] - box[0]) * (box[3] - box[1])
        require(area > 0, "empty box")
        covered = max((overlap(box, mask) / area for mask in masks), default=0)
        coverage.append(round(covered, 4))
        if covered:
            require(
                item is value and "Contains line" in question and covered == 1,
                "partial or invalid evidence cover",
            )
            # Validate the observed obstruction independently from mask metadata.
            lo, hi = upright.crop(tuple(box)).convert("L").getextrema()
            require(hi <= 120 and lo >= 30, "declared seal missing from pixels")
            answer = "CANNOT DETERMINE"
        else:
            qualities.append(pixel_check(upright, item, angle, scale))
    return answer, {
        "min_glyph_iou": round(min(qualities), 4),
        "coverage": coverage,
        "required_boxes": [a["box"] for a in required],
        "evidence_frame": "unrotated design pixels",
        "rotation_degrees": angle,
    }
