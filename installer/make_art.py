"""Generate the Inno Setup wizard artwork for Nightwave."""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from widgets import make_logo_image  # noqa: E402

BG_TOP = (12, 12, 14)
BG_BOTTOM = (6, 6, 7)
TEXT = (243, 243, 245)
MUTED = (156, 156, 163)
FAINT = (100, 100, 107)
ACCENT = (110, 110, 120)
TEAL = (201, 201, 206)

FONT_BOLD = r"C:\Windows\Fonts\segoeuib.ttf"
FONT_SEMI = r"C:\Windows\Fonts\seguisb.ttf"
FONT_REG = r"C:\Windows\Fonts\segoeui.ttf"


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def gradient(size: tuple[int, int]) -> Image.Image:
    width, height = size
    image = Image.new("RGB", size)
    pixels = image.load()
    for y in range(height):
        t = y / max(1, height - 1)
        r = round(BG_TOP[0] + (BG_BOTTOM[0] - BG_TOP[0]) * t)
        g = round(BG_TOP[1] + (BG_BOTTOM[1] - BG_TOP[1]) * t)
        b = round(BG_TOP[2] + (BG_BOTTOM[2] - BG_TOP[2]) * t)
        for x in range(width):
            pixels[x, y] = (r, g, b)
    return image


def glow(size: tuple[int, int], center: tuple[int, int], radius: int, color: tuple[int, int, int]) -> Image.Image:
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.ellipse(
        (
            center[0] - radius,
            center[1] - radius,
            center[0] + radius,
            center[1] + radius,
        ),
        fill=(*color, 55),
    )
    return layer.filter(ImageFilter.GaussianBlur(radius // 3))


def spaced_text(
    draw: ImageDraw.ImageDraw,
    center_x: int,
    y: int,
    text: str,
    face: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    spacing: int,
) -> None:
    widths = [draw.textlength(char, font=face) for char in text]
    total = sum(widths) + spacing * (len(text) - 1)
    x = center_x - total / 2
    for char, width in zip(text, widths):
        draw.text((x, y), char, font=face, fill=fill)
        x += width + spacing


def make_large(path: Path) -> None:
    width, height = 480, 918
    image = gradient((width, height)).convert("RGBA")
    image = Image.alpha_composite(image, glow((width, height), (240, 205), 260, ACCENT))
    image = Image.alpha_composite(image, glow((width, height), (240, 205), 170, TEAL))

    draw = ImageDraw.Draw(image)
    # subtle grid
    for x in range(0, width, 48):
        draw.line((x, 0, x, height), fill=(255, 255, 255, 4), width=1)
    for y in range(0, height, 48):
        draw.line((0, y, width, y), fill=(255, 255, 255, 4), width=1)

    logo = make_logo_image(210)
    image.alpha_composite(logo, (width // 2 - 105, 92))

    title_font = font(FONT_BOLD, 66)
    draw.text((width // 2, 366), "NIGHTWAVE", font=title_font, fill=TEXT, anchor="ma")

    # accent divider
    bar_y = 462
    for index in range(84):
        t = index / 83
        r = round(ACCENT[0] + (TEAL[0] - ACCENT[0]) * t)
        g = round(ACCENT[1] + (TEAL[1] - ACCENT[1]) * t)
        b = round(ACCENT[2] + (TEAL[2] - ACCENT[2]) * t)
        draw.line((width // 2 - 42 + index, bar_y, width // 2 - 42 + index, bar_y + 4), fill=(r, g, b))

    tagline = font(FONT_SEMI, 20)
    spaced_text(draw, width // 2, 482, "VIDEO & MUSIC DOWNLOADER", tagline, MUTED, 3)

    feature_font = font(FONT_SEMI, 26)
    features = [
        ("Video", "MP4 up to 4K"),
        ("Audio", "MP3 up to 320k"),
        ("Spotify", "tagged MP3 + cover"),
    ]
    y = 600
    for label, detail in features:
        draw.rounded_rectangle((62, y + 6, 72, y + 16), radius=2, fill=ACCENT)
        draw.text((88, y - 4), label, font=feature_font, fill=TEXT)
        draw.text((88, y + 30), detail, font=font(FONT_REG, 19), fill=FAINT)
        y += 80

    small = font(FONT_REG, 18)
    draw.text((width // 2, 842), "yt-dlp  +  ffmpeg  +  Deno", font=small, fill=FAINT, anchor="ma")
    draw.text((width // 2, 872), "v1.0.0", font=font(FONT_SEMI, 16), fill=FAINT, anchor="ma")

    image.convert("RGB").save(path, format="PNG")


def make_small(path: Path) -> None:
    size = 147
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    logo = make_logo_image(131)
    image.alpha_composite(logo, ((size - 131) // 2, (size - 131) // 2))
    image.save(path, format="PNG")


def main() -> None:
    out = Path(__file__).resolve().parent
    make_large(out / "wizard_large.png")
    make_small(out / "wizard_small.png")
    print("wrote", out / "wizard_large.png")
    print("wrote", out / "wizard_small.png")


if __name__ == "__main__":
    main()
