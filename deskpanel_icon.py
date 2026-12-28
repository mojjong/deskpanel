"""DeskPanel monitoring/control mark for Windows Explorer and notification tray."""
from pathlib import Path

BACKGROUND = "#0B2228"
MINT = "#76DFC6"
LIME = "#B8EF86"
TILE = "#1C484B"


def make_icon(size=256, *, adaptive=False):
    """Paint the same native panel glyph at high resolution for small ICO sizes.

    The Android vector drawable uses the unscaled 108-unit safe-area mark.
    Windows enlarges it slightly so the 16px tray variant remains legible.
    """
    from PIL import Image, ImageDraw

    scale = 6
    image = Image.new("RGBA", (108 * scale, 108 * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)

    def rect(box, radius, color, zoom=1):
        bounds = tuple(round((54 + (v - 54) * zoom) * scale) for v in box)
        d.rounded_rectangle(bounds, radius=round(radius * zoom * scale), fill=color)

    if adaptive:
        d.rectangle((0, 0, 108 * scale, 108 * scale), fill=BACKGROUND)
    else:
        rect((3, 3, 105, 105), 23, BACKGROUND)

    z = 1 if adaptive else 1.42
    # Landscape mini display as a high-contrast silhouette.
    rect((24, 32, 84, 76), 7, MINT, z)
    rect((28, 36, 80, 72), 3, BACKGROUND, z)
    # Status monitor on the left: a three-bar CPU usage chart.
    rect((31, 39, 52, 69), 3, TILE, z)
    for box in ((34, 57, 38, 65), (40, 50, 44, 65), (46, 44, 50, 65)):
        rect(box, 1, LIME, z)
    # Four programmable keys with one selected tile on the right.
    for box, color in (
        ((56, 40, 65, 52), MINT), ((69, 40, 77, 52), MINT),
        ((56, 56, 65, 68), MINT), ((69, 56, 77, 68), LIME),
    ):
        rect(box, 2, color, z)
    return image.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    make_icon(256).save(args.output, sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
