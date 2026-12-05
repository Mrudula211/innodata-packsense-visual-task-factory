"""Draw three unfolded carton labels and simulate a phone capture.

All field coordinates are recorded in unrotated design pixels. ``draw_design`` produces the
flat artwork; ``capture`` applies glare, down-sampling, blur, rotation and JPEG compression.
"""

from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from packsense.model import per_100g

SIZE = (1500, 770)
PANEL_W = 460
PANEL_X = (30, 520, 1010)
PAPER = "#fffaf0"
INK = "#202820"
FIELD_INK = "#18211e"
BOARD = "#e1dfd3"
PALETTES = [
    ("#234d43", "#dce79c"),
    ("#5b3448", "#ffc5a0"),
    ("#333f65", "#d2d8ff"),
    ("#704220", "#ffe09c"),
    ("#2f5560", "#bfe6ea"),
    ("#4a4a2a", "#e8e3a8"),
]
COLUMNS = (205, 330)  # x offsets of the two nutrition value columns
VALUE_X = 190  # x offset of declaration and storage values
ASSETS = Path(__file__).resolve().parents[1] / "assets"

# Degradation ladder, harshest first: (down-sampling scale, Gaussian blur radius).
LADDER = ((0.5, 0.9), (0.55, 0.8), (0.6, 0.7), (0.7, 0.6), (0.8, 0.5))
GLARE = (190, 120)  # half-axes of the glare ellipse


@lru_cache(maxsize=64)
def font(size, face="Sans"):
    return ImageFont.truetype(
        str(ASSETS / ("DejaVu" + face + ".ttf")),
        size,
        layout_engine=ImageFont.Layout.BASIC,
    )


def encode(image):
    stream = BytesIO()
    image.save(stream, format="PNG", compress_level=6)
    return stream.getvalue()


def grams(value):
    return f"{value:g} g"


def draw_design(spec):
    """Return the flat artwork, the positioned field records and the seal rectangles."""
    image = Image.new("RGB", SIZE, BOARD)
    d = ImageDraw.Draw(image)
    records, seals = [], []

    def text(x, y, value, size, color=INK, face="Sans"):
        d.text((x, y), value, font=font(size, face), fill=color, anchor="lt")

    def field(pack, name, x, y, value, size=18):
        face = "Sans-Bold"
        box = list(d.textbbox((x, y), value, font=font(size, face), anchor="lt"))
        text(x, y, value, size, FIELD_INK, face)
        records.append(
            {
                "pack": pack,
                "key": name,
                "text": value,
                "box": box,
                "origin": [x, y],
                "size": size,
                "face": face,
            }
        )
        return box

    def seal_over(pack, key, rect):
        if spec["target"] == pack and spec["seal"] == key:
            seals.append(rect)

    for slot, pack in enumerate(spec["order"]):
        x = PANEL_X[slot]
        w = PANEL_W
        p = spec["products"][pack]
        ground, light = PALETTES[p["palette"]]
        d.rectangle([x + 5, 36, x + w + 5, 752], fill="#bcbcaf")
        d.rectangle([x, 30, x + w, 746], fill=PAPER, outline="#b3b5a4", width=2)
        d.rectangle([x + 1, 31, x + w - 1, 186], fill=ground)
        text(x + 20, 46, "FIELD MILL  /  PANTRY SERIES", 13, light, "Sans-Bold")
        text(x + 18, 68, spec["brand"], 44, PAPER, "Serif")
        text(x + 21, 132, spec["flavours"][pack] + " crackers", 17, PAPER)
        for n in range(3):  # screen-printed grain motif
            bx, by = x + 350 + n * 25, 150 - n * 9
            d.line([bx, by, bx + 21, by - 60], fill=light, width=3)
            for k in range(3):
                a, b = bx + k * 6, by - k * 15
                d.polygon([(a + 4, b - 9), (a - 10, b - 16), (a - 6, b - 4), (a, b + 1)], fill=light)
                d.polygon([(a + 4, b - 9), (a + 20, b - 17), (a + 14, b - 4), (a, b + 1)], fill=light)
        d.rectangle([x + 1, 187, x + w - 1, 236], fill=light)
        field(pack, "identity", x + 20, 200, "PACK " + pack, 22)
        if p["show_net"]:
            box = field(pack, "net", x + 170, 202, f"Net weight {p['servings'] * p['serving_size']} g", 18)
        else:
            box = field(pack, "servings", x + 170, 202, f"{p['servings']} servings per pack", 18)
        seal_over(pack, "servings", [box[0] - 8, box[1] - 7, box[2] + 8, box[3] + 7])

        text(x + 20, 250, "Nutrition facts", 26, INK, "Serif")
        d.rectangle([x + 20, 287, x + w - 20, 291], fill=INK)
        field(pack, "serving_size", x + 20, 302, f"Serving size {p['serving_size']} g", 17)
        heads = ("Per 100 g", "Per serving")
        if spec["swap_columns"]:
            heads = heads[::-1]
        for col, head in zip(COLUMNS, heads):
            field(pack, "head_" + ("100g" if head == "Per 100 g" else "serving"), x + col, 336, head, 15)
        labels = {"sugar": "Total sugars", "fibre": "Fibre", "protein": "Protein"}
        for i, key in enumerate(spec["row_order"]):
            y = 366 + i * 38
            field(pack, key + "_label", x + 20, y, labels[key], 18)
            values = {
                "Per 100 g": grams(per_100g(p[key], p["serving_size"])),
                "Per serving": grams(p[key]),
            }
            for col, head in zip(COLUMNS, heads):
                suffix = "100g" if head == "Per 100 g" else "serving"
                field(pack, f"{key}_{suffix}", x + col, y, values[head], 18)
            seal_over(pack, key, [x + COLUMNS[0] - 10, y - 6, x + w - 14, y + 27])
            d.line([x + 20, y + 30, x + w - 20, y + 30], fill="#b4b4a2")

        text(x + 20, 484, "Declarations", 24, INK, "Serif")
        entries = [("Contains", "contains"), (spec["trace_label"], "traces")]
        if spec["swap_declarations"]:
            entries.reverse()
        for i, (label, key) in enumerate(entries):
            y = 524 + i * 36
            field(pack, key + "_label", x + 20, y, label, 18)
            field(pack, key, x + VALUE_X, y, ", ".join(p[key]), 18)
            seal_over(pack, key, [x + VALUE_X - 10, y - 6, x + w - 14, y + 27])
        d.line([x + 20, 598, x + w - 20, 598], fill=INK, width=3)
        text(x + 20, 610, "Storage guide", 23, INK, "Serif")
        for i, (label, key) in enumerate([("Before opening", "sealed"), ("After opening", "opened")]):
            y = 650 + i * 36
            field(pack, key + "_label", x + 20, y, label, 17)
            field(pack, key, x + VALUE_X, y, p[key], 18)
    for left, top, right, bottom in seals:
        d.rectangle([left, top, right, bottom], fill="#394047")
        for sx in range(left + 8, right - 8, 15):
            d.line([sx, top + 6, sx - 4, bottom - 6], fill="#535b61", width=2)
    return image, records, seals


def glare_box(center):
    cx, cy = center
    return [cx - GLARE[0], cy - GLARE[1], cx + GLARE[0], cy + GLARE[1]]


def capture(image, spec, level, glare_center):
    """Simulate a handheld photo: specular glare, resolution loss, blur, tilt, JPEG."""
    scale, blur = LADDER[level]
    image = image.copy()
    if glare_center is not None:
        mask = Image.new("L", SIZE, 0)
        ImageDraw.Draw(mask).ellipse(glare_box(glare_center), fill=170)
        mask = mask.filter(ImageFilter.GaussianBlur(40))
        image = Image.composite(Image.new("RGB", SIZE, "#ffffff"), image, mask)
    small = tuple(round(n * scale) for n in SIZE)
    image = image.resize(small, Image.Resampling.LANCZOS).resize(SIZE, Image.Resampling.BICUBIC)
    image = image.filter(ImageFilter.GaussianBlur(blur)).rotate(
        spec["capture"]["angle"], resample=Image.Resampling.BICUBIC, fillcolor=BOARD
    )
    stream = BytesIO()
    image.save(stream, format="JPEG", quality=spec["capture"]["jpeg"])
    stream.seek(0)
    with Image.open(stream) as jpeg:
        return jpeg.convert("RGB")
