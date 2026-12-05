"""Independent answer checker: recover the answer from positioned print and measured pixels.

This module never reads the typed package specification. It sees only the printed strings,
their positions, the declared seal rectangles and the final image. It binds each value to
its pack by geometry, re-parses the printed numbers, verifies that every glyph it relies on
is legible in the final pixels, and decides whether the visible evidence is sufficient.
"""

import math
import re

from PIL import Image, ImageChops, ImageDraw

from packsense.render import PANEL_W, SIZE, font

UNKNOWN = "CANNOT DETERMINE"
MIN_IOU = 0.73  # minimum glyph-stroke overlap between expected and observed text
MIN_HEIGHT = 7  # minimum rendered text height in captured pixels


def require(condition, message):
    if not condition:
        raise ValueError(message)


def overlap(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def to_capture(px, py, angle):
    """Map a design-pixel point to where PIL's rotation places it in the captured image."""
    rad = math.radians(-angle)
    dx, dy = px - SIZE[0] / 2, py - SIZE[1] / 2
    return (
        SIZE[0] / 2 + dx * math.cos(rad) - dy * math.sin(rad),
        SIZE[1] / 2 + dx * math.sin(rad) + dy * math.cos(rad),
    )


def pixel_check(upright, item, angle, scale):
    x, y, r, b = item["box"]
    require(r > x and b > y and (b - y) * scale >= MIN_HEIGHT, "evidence too small: " + item["text"])
    for px, py in ((x, y), (r, y), (r, b), (x, b)):
        tx, ty = to_capture(px, py, angle)
        require(0 <= tx < SIZE[0] and 0 <= ty < SIZE[1], "clipped evidence")
    # Compare the actual stroke pattern, not just a non-empty or dark bounding box.
    template = Image.new("L", (r - x, b - y))
    ax, ay = item["origin"]
    ImageDraw.Draw(template).text(
        (ax - x, ay - y), item["text"], anchor="lt", fill=255, font=font(item["size"], item["face"])
    )
    expected = template.point(lambda v: 255 if v >= 128 else 0)
    observed = upright.crop((x, y, r, b)).convert("L").point(lambda v: 255 if v < 131 else 0)
    both = ImageChops.darker(expected, observed).histogram()[255]
    either = ImageChops.lighter(expected, observed).histogram()[255]
    iou = both / max(1, either)
    require(iou >= MIN_IOU, f"glyph mismatch at {item['text']!r}: {iou:.3f}")
    return iou


class Reader:
    """Bind printed fields to packs by geometry and track every box the answer depends on."""

    def __init__(self, image, fields, masks, angle, scale, glare):
        require(image.size == SIZE, "unexpected image dimensions")
        self.upright = image.rotate(-angle, resample=Image.Resampling.BICUBIC) if angle else image
        self.fields, self.masks = fields, masks
        self.angle, self.scale, self.glare = angle, scale, glare
        self.used, self.iou, self.hidden = [], [], []
        self.peeking = False
        tags = [f for f in fields if re.fullmatch(r"PACK [A-Z]", f["text"])]
        letters = sorted(f["text"][-1] for f in tags)
        require(len(letters) == len(set(letters)) == 3, "ambiguous pack identity")
        self.tags = {f["text"][-1]: f for f in tags}

    def panel(self, pack):
        left = self.tags[pack]["origin"][0] - 20
        return [f for f in self.fields if left <= f["origin"][0] < left + PANEL_W]

    def visible(self, item):
        """True if legible, False if completely sealed; anything in between is rejected."""
        box = item["box"]
        area = (box[2] - box[0]) * (box[3] - box[1])
        require(area > 0, "empty box")
        covered = max((overlap(box, m) / area for m in self.masks), default=0)
        if self.peeking:  # naming trap answers: read the print, record nothing as evidence
            return covered == 0
        if covered == 0:
            self.iou.append(pixel_check(self.upright, item, self.angle, self.scale))
            self.used.append(item)
            return True
        require(covered == 1, "partial evidence cover")
        # Confirm the obstruction from the pixels themselves, not from mask metadata.
        lo, hi = self.upright.crop(tuple(box)).convert("L").getextrema()
        require(hi <= 125 and lo >= 25, "declared seal missing from pixels")
        self.hidden.append(item)
        return False

    def one(self, pack, pattern):
        hits = [f for f in self.panel(pack) if re.fullmatch(pattern, f["text"])]
        require(len(hits) <= 1, "ambiguous field " + pattern)
        return hits[0] if hits else None

    def row_value(self, pack, label, column=None):
        """Value printed on the same baseline as ``label``; optionally under a column head."""
        lab = self.one(pack, re.escape(label))
        require(lab is not None, "missing row " + label)
        require(self.visible(lab), "row label concealed")
        values = [
            f
            for f in self.panel(pack)
            if f["origin"][1] == lab["origin"][1] and f["origin"][0] > lab["origin"][0]
        ]
        if column is not None:
            head = self.one(pack, re.escape(column))
            require(head is not None and self.visible(head), "missing column " + column)
            values = [f for f in values if f["origin"][0] == head["origin"][0]]
        require(len(values) == 1, "missing or ambiguous value for " + label)
        return values[0]

    def servings(self, pack):
        """Serving count from any visible route, or None when every route is concealed."""
        require(self.visible(self.tags[pack]), "pack tag concealed")
        direct = self.one(pack, r"\d+ servings per pack")
        if direct is not None and self.visible(direct):
            return int(direct["text"].split()[0])
        net = self.one(pack, r"Net weight \d+ g")
        size = self.one(pack, r"Serving size \d+ g")
        if net is not None and size is not None and self.visible(net) and self.visible(size):
            n, s = int(net["text"].split()[2]), int(size["text"].split()[2])
            require(n % s == 0, "net weight is not a whole number of servings")
            return n // s
        return None

    def sugar(self, pack, column="Per serving"):
        value = self.row_value(pack, "Total sugars", column)
        if not self.visible(value):
            return None
        return float(re.fullmatch(r"(\d+(?:\.\d+)?) g", value["text"])[1])

    def serving_size(self, pack):
        size = self.one(pack, r"Serving size \d+ g")
        return int(size["text"].split()[2]) if size is not None else None

    def total(self, pack):
        n, g = self.servings(pack), self.sugar(pack)
        if n is None or g is None:
            return None
        require(float(n * g).is_integer(), "non-integer total")
        return int(n * g)

    def declaration(self, pack):
        value = self.row_value(pack, "Contains")
        return value["text"].split(", ") if self.visible(value) else None

    def trace_line(self, pack):
        for label in ("May contain", "Shared facility"):
            if self.one(pack, label) is not None:
                return self.row_value(pack, label)["text"].split(", ")
        raise ValueError("missing precautionary line")


def inspect(image, fields, masks, question, angle=0, scale=1, glare=None):
    """Return (answer, checks, traps) derived only from print, geometry and pixels."""
    r = Reader(image, fields, masks, angle, scale, glare)
    traps = {}
    named = re.search(r"Pack ([A-C])\b", question)
    if "most total sugars" in question:
        totals = {p: r.total(p) for p in "ABC"}
        if None in totals.values():
            answer = UNKNOWN
        else:
            ranked = sorted(totals.values(), reverse=True)
            require(ranked[0] > ranked[1], "tied comparison")
            answer = max(totals, key=totals.get)
            r.peeking = True
            per_serving = {p: r.sugar(p) for p in "ABC"}
            per100 = {p: r.sugar(p, "Per 100 g") for p in "ABC"}
            traps = {
                "most_sugar_per_serving": max(per_serving, key=per_serving.get),
                "most_sugar_per_100g": max(per100, key=per100.get),
                "most_servings": max("ABC", key=lambda p: r.servings(p)),
            }
            require(answer not in (traps["most_sugar_per_serving"], traps["most_sugar_per_100g"]),
                    "comparison answerable by a shortcut")
    elif "grams of total sugars" in question:
        pack = named[1]
        total = r.total(pack)
        answer = UNKNOWN if total is None else total
        r.peeking = True
        g = r.sugar(pack)
        g100 = r.sugar(pack, "Per 100 g")
        n = r.servings(pack)
        if g is not None:
            traps["sugar_per_serving_only"] = int(g)
        if n is not None and g100 is not None and float(n * g100).is_integer():
            traps["per_100g_column_times_servings"] = int(n * g100)
        size = r.serving_size(pack)
        if size is not None and g is not None:
            traps["serving_size_times_sugar"] = int(size * g)
        for other in "ABC":
            if other != pack and r.servings(other) is not None:
                traps["wrong_pack_" + other] = r.total(other)
    elif "refrigerated" in question:
        pack = named[1]
        value = r.row_value(pack, "After opening")
        if r.visible(value):
            require(value["text"] in ("Refrigerate", "Cool, dry place"), "unrecognised instruction")
            answer = "YES" if value["text"] == "Refrigerate" else "NO"
            r.peeking = True
            before = r.row_value(pack, "Before opening")
            traps["read_before_opening_row"] = "YES" if before["text"] == "Refrigerate" else "NO"
            for other in "ABC":
                if other != pack:
                    text = r.row_value(other, "After opening")["text"]
                    traps.setdefault("read_neighbour_pack", "YES" if text == "Refrigerate" else "NO")
        else:
            answer = UNKNOWN
    elif "Contains line" in question:
        pack = named[1]
        hazard = re.search(r"list (\w+)\?", question)[1].upper()
        items = r.declaration(pack)
        answer = UNKNOWN if items is None else ("YES" if hazard in items else "NO")
        r.peeking = True
        traces = r.trace_line(pack)
        traps["read_precautionary_line"] = "YES" if hazard in traces else "NO"
    else:
        raise ValueError("unrecognised question")
    if answer == UNKNOWN:
        require(r.hidden, "abstention without concealed evidence")
    else:
        require(not r.hidden, "concealed field used for an answerable task")
    traps = {k: v for k, v in traps.items() if v is not None and str(v) != str(answer)}
    checks = {
        "min_glyph_iou": round(min(r.iou), 4),
        "evidence_fields": len(r.used),
        "concealed_boxes": [f["box"] for f in r.hidden],
        "required_boxes": [f["box"] for f in r.used],
        "evidence_frame": "unrotated design pixels",
        "rotation_degrees": angle,
        "glare_over_evidence": sum(
            overlap(f["box"], glare) > 0 for f in r.used
        ) if glare is not None else 0,
    }
    return answer, checks, traps
