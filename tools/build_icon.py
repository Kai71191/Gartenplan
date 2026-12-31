"""Zeichnet das Symbol der Integration. Aufruf: python tools/build_icon.py"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

TARGET = Path(__file__).parent.parent / "custom_components" / "gartenplan" / "brand"
SCALE = 4
SIZE = 512 * SCALE
GREEN = (67, 160, 71, 255)
TERRA = (214, 112, 62, 255)
WHITE = (255, 255, 255, 255)


def box(*values: float) -> tuple[float, ...]:
    """Maße auf die Zeichengröße bringen."""
    return tuple(value * SCALE for value in values)


def main() -> None:
    """Keimling in einem Topf, auf dem Topf ein Haken."""
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(box(242, 150, 270, 300), 14 * SCALE, fill=GREEN)
    leaf = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    # Blatt als Schnittmenge zweier Kreise
    masks = []
    for area in ((60, 20, 262, 222), (106, 66, 308, 268)):
        mask = Image.new("L", (SIZE, SIZE), 0)
        ImageDraw.Draw(mask).ellipse(box(*area), fill=255)
        masks.append(mask)
    both = Image.composite(masks[0], Image.new("L", (SIZE, SIZE), 0), masks[1])
    leaf.paste(GREEN, (0, 0), both)
    image.alpha_composite(leaf)
    image.alpha_composite(leaf.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
    draw.rounded_rectangle(box(92, 262, 420, 326), 16 * SCALE, fill=TERRA)
    draw.polygon(box(120, 326, 392, 326, 356, 492, 156, 492), fill=TERRA)
    draw.line(
        box(204, 404, 242, 442, 312, 366), fill=WHITE, width=26 * SCALE, joint="curve"
    )
    for x, y in ((204, 404), (312, 366)):
        draw.ellipse(box(x - 13, y - 13, x + 13, y + 13), fill=WHITE)
    TARGET.mkdir(exist_ok=True)
    for size, name in ((256, "icon.png"), (512, "icon@2x.png")):
        image.resize((size, size), Image.Resampling.LANCZOS).save(TARGET / name)


if __name__ == "__main__":
    main()
