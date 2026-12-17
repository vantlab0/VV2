"""Generate packaging/icon.ico: a red rounded square with white sound bars."""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent


def main() -> None:
    size = 256
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (8, 8, size - 8, size - 8), radius=56, fill=(211, 47, 47, 255)
    )
    for x0, y0, x1, y1 in [(66, 98, 90, 158), (116, 66, 140, 190), (166, 98, 190, 158)]:
        draw.rounded_rectangle((x0, y0, x1, y1), radius=12, fill=(255, 255, 255, 255))
    image.save(OUT / "icon.png")
    image.save(
        OUT / "icon.ico",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Wrote {OUT / 'icon.ico'}")


if __name__ == "__main__":
    main()
