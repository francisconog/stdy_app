"""A brand's icon when it has none uploaded: its initial on its top bar's color, drawn here (Pillow's own font),
so every host has a favicon and a home-screen icon. Full-bleed and centered, so phones may crop it to their shape
(a "maskable" icon in the manifest)."""
from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

SIZE = 512


def initial(name: str) -> str:
    """The first letter or digit of the name, in upper case."""
    return next((c.upper() for c in name if c.isalnum()), "?")


@lru_cache(maxsize=64)
def letter_icon(letter: str, background: str, foreground: str) -> bytes:
    """A SIZE × SIZE PNG: the letter, centered by its own outline, on the background. Pillow's font has one
    weight: a stroke in the same color makes it bold enough to read in a 16 px tab."""
    image = Image.new("RGB", (SIZE, SIZE), background)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=SIZE * 0.55)
    stroke = SIZE // 40
    left, top, right, bottom = draw.textbbox((0, 0), letter, font=font, stroke_width=stroke)
    draw.text(((SIZE - (right - left)) / 2 - left, (SIZE - (bottom - top)) / 2 - top), letter,
              fill=foreground, font=font, stroke_width=stroke, stroke_fill=foreground)
    out = BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()
