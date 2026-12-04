"""Draw two unfolded carton labels. All coordinates are in unrotated design pixels."""

from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

SIZE = (1200, 788)
PAPER = "#fffaf0"
INK = "#202820"
FIELD_INK = "#18211e"
BOARD = "#e1dfd3"
PALETTES = [
    ("#234d43", "#dce79c"),
    ("#5b3448", "#ffc5a0"),
    ("#333f65", "#d2d8ff"),
    ("#704220", "#ffe09c"),
]
ASSETS = Path(__file__).resolve().parents[1] / "assets"


@lru_cache(maxsize=40)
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


def capture(image, spec, degraded):
    if not degraded:
        return image
    small = tuple(round(n * spec["scale"]) for n in SIZE)
    image = image.resize(small, Image.Resampling.LANCZOS).resize(
        SIZE, Image.Resampling.BICUBIC
    )
    return image.filter(ImageFilter.GaussianBlur(spec["blur"])).rotate(
        spec["angle"], resample=Image.Resampling.BICUBIC, fillcolor=BOARD
    )


def draw_scene(spec, degraded):
    image = Image.new("RGB", SIZE, BOARD)
    d = ImageDraw.Draw(image)
    records, seals = [], []
    ground, light = PALETTES[spec["palette"]]

    def text(x, y, value, size, color=INK, face="Sans"):
        d.text((x, y), value, font=font(size, face), fill=color, anchor="lt")

    def field(pack, name, x, y, value, size=24):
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

    for index, pack in enumerate(spec["order"]):
        x = 46 + index * 570
        width = 540
        p = spec["products"][pack]
        d.rectangle([x + 5, 35, x + width + 5, 758], fill="#bcbcaf")
        d.rectangle([x, 29, x + width, 752], fill=PAPER, outline="#b3b5a4", width=2)
        d.rectangle([x + 1, 30, x + width - 1, 204], fill=ground)
        text(x + 25, 51, "FIELD MILL  /  PANTRY SERIES", 14, light, "Sans-Bold")
        text(x + 23, 81, spec["brand"], 54, PAPER, "Serif")
        text(x + 26, 157, spec["flavour"] + " crackers", 20, PAPER)
        # Screen-printed grain motif.
        for n in range(3):
            bx, by = x + 402 + n * 27, 157 - n * 9
            d.line([bx, by, bx + 23, by - 66], fill=light, width=3)
            for k in range(3):
                a, b = bx + k * 6, by - k * 16
                d.polygon(
                    [(a + 4, b - 10), (a - 11, b - 18), (a - 7, b - 4), (a, b + 1)],
                    fill=light,
                )
                d.polygon(
                    [(a + 4, b - 10), (a + 22, b - 19), (a + 15, b - 4), (a, b + 1)],
                    fill=light,
                )
        d.rectangle([x + 1, 205, x + width - 1, 258], fill=light)
        field(pack, "identity", x + 24, 221, "PACK " + pack, 24)
        field(pack, "servings", x + 218, 222, f"{p['servings']} servings per pack", 21)
        text(x + 24, 280, "Nutrition facts", 31, INK, "Serif")
        d.rectangle([x + 24, 323, x + width - 24, 327], fill=INK)
        text(x + 24, 338, "AMOUNT PER SERVING", 14, INK, "Sans-Bold")
        rows = [("Total sugars", "sugar", p["sugar"]), ("Fibre", "fibre", p["fibre"])]
        if spec["swap_rows"]:
            rows.reverse()
        for i, (label, key, num) in enumerate(rows):
            y = 370 + i * 43
            field(pack, key + "_label", x + 24, y, label, 21)
            field(pack, key, x + 399, y, f"{num} g")
            d.line([x + 24, y + 32, x + width - 24, y + 32], fill="#b4b4a2")
        text(x + 24, 470, "Declarations", 27, INK, "Serif")
        entries = [("Contains", "contains"), ("Shared facility", "traces")]
        if spec["swap_rows"]:
            entries.reverse()
        for i, (label, key) in enumerate(entries):
            y = 515 + i * 39
            field(pack, key + "_label", x + 24, y, label, 21)
            field(pack, key, x + 250, y, p[key], 23)
            if spec["target"] == pack and spec["seal"] == key:
                seals.append([x + 239, y - 5, x + 493, y + 29])
        d.line([x + 24, 591, x + width - 24, 591], fill=INK, width=3)
        text(x + 24, 603, "Storage guide", 26, INK, "Serif")
        for i, (label, key) in enumerate(
            [("Before opening", "sealed"), ("After opening", "opened")]
        ):
            y = 649 + i * 37
            field(pack, key + "_label", x + 24, y, label, 20)
            field(pack, key, x + 249, y, p[key], 22)
    for l, t, r, b in seals:
        d.rectangle([l, t, r, b], fill="#394047")
        for x in range(l + 8, r - 8, 15):
            d.line([x, t + 6, x - 4, b - 6], fill="#535b61", width=2)
    return capture(image, spec, degraded), records, seals
