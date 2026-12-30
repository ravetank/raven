"""Draws the finished logo and writes every file that needs it.

    python design/brand/logo.py FOLDER [NAME]

The bird is a quotation mark that is a crow: the dot is its head, the tail its body. NAME is what
stands beside it, usually Proofcrow. With another name only the files called "logo" change. The
letters are drawn as shapes, so nobody needs the typeface.

Needs resvg-py and pillow for the pictures, fonttools and brotli for the letters. The typeface is
Bricolage Grotesque ExtraBold (SIL Open Font License), in letters.woff2 beside this file.
"""

import io
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VIOLET, YELLOW, NIGHT, TILE, PAPER = "#b79bff", "#e4f222", "#170d1c", "#2b1840", "#f5eef7"

# From the tail round the head to the brow, along the beak, and back down the throat feathers
BIRD = ("M135 179C111 206 72 232 18 243C12 244 10 239 14 236C58 208 80 180 84 146C52 146 32 122 32 91C32 57 58 32 92 32"
        "C111 32 127 37 141 46C170 44 212 55 234 87C236 91 233 94 229 92C223 90 217 90 210 92L174 105C181 113 185 121 186 131"
        "C178 129 172 126 167 121C171 131 172 141 170 152C163 149 157 145 153 139C154 153 148 165 135 179Z")
EYE = "M113 62L137 67C135 74 130 78 124 77C117 76 113 70 113 62Z"
BEAK = "M148 80L212 86L148 86.5Z"
# At 48 pixels and below, feathers and beak line turn to fog. The outline stays, the eye grows
BIRD_SMALL = ("M174 105C160 168 100 226 18 243C12 244 10 239 14 236C58 208 80 180 84 146C52 146 32 122 32 91C32 57 58 32 92 32"
              "C111 32 127 37 141 46C170 44 212 55 234 87C236 91 233 94 229 92C223 90 217 90 210 92Z")
EYE_SMALL = "M102 56L146 60C146 78 134 88 121 87C108 86 100 74 102 56Z"

ICON_SIZES = (16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 128, 256)  # what Windows asks for at 100 to 400 percent


def bird(small: bool = False, body: str = VIOLET, eye: str | None = YELLOW, ground: str | None = None) -> str:
    """The bird itself. Without an eye colour it is one colour, with real holes for eye and beak."""
    outline, look, line = (BIRD_SMALL, EYE_SMALL, "") if small else (BIRD, EYE, BEAK)
    if eye is None:
        return f'<path fill="{body}" fill-rule="evenodd" d="{outline}{look}{line}"/>'
    cut = f'<path fill="{ground}" d="{line}"/>' if line and ground else ""
    shape = outline if ground or not line else outline + line  # without a ground to paint, the beak line is a hole
    return f'<path fill="{body}" fill-rule="evenodd" d="{shape}"/>{cut}<path fill="{eye}" d="{look}"/>'


def picture(inside: str, box: str = "0 0 256 256", title: str = "") -> str:
    says = f'role="img" aria-label="{title}"' if title else 'aria-hidden="true"'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}" {says}>{inside}</svg>\n'


def icon(size: int = 256) -> str:
    """On its tile. The bird is moved so that its weight, not its box, sits in the middle."""
    small = size <= 48
    scale, corner = (.9, 50) if small else (.78, 56)
    left, top = 128 - 124 * scale, 128 - 131 * scale
    return picture(f'<rect width="256" height="256" rx="{corner}" fill="{TILE}"/><g transform="translate({left:.1f} {top:.1f}) '
                   f'scale({scale})">{bird(small, ground=TILE)}</g>')


def letters(name: str, size: float, x: float, base: float, colour: str) -> tuple[str, float]:
    """The name as shapes, and where it ends."""
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib import TTFont

    font = TTFont(HERE / "letters.woff2")
    signs, table, wide = font.getGlyphSet(), font.getBestCmap(), font["hmtx"]
    scale, path, tight = size / font["head"].unitsPerEm, SVGPathPen(signs, ntos=lambda n: f"{n:.1f}".rstrip("0").rstrip(".")), -.015 * size
    for letter in name:
        sign = table[ord(letter)]
        signs[sign].draw(TransformPen(path, (scale, 0, 0, -scale, x, base)))
        x += wide[sign][0] * scale + tight
    return f'<path fill="{colour}" d="{path.getCommands()}"/>', x - tight


def logo(name: str, bird_colour: str = VIOLET, eye: str | None = YELLOW, ink: str = PAPER) -> str:
    """The bird with the name beside it."""
    words, end = letters(name, 178, 262, 176, ink)
    return picture(bird(body=bird_colour, eye=eye) + words, f"0 22 {end + 10:.0f} 230", name)


def banner(name: str) -> str:
    """The logo on its own dark ground, for the top of the handbook, where the page may be white."""
    words, end = letters(name, 178, 262, 176, PAPER)
    wide = end + 10 + 2 * 90
    return picture(f'<rect width="{wide:.0f}" height="350" rx="40" fill="{NIGHT}"/><g transform="translate(90 38)">{bird(ground=NIGHT)}{words}</g>', f"0 0 {wide:.0f} 350", name)


def png(svg: str, wide: int, high: int | None = None) -> bytes:
    import resvg_py
    return bytes(resvg_py.svg_to_bytes(svg_string=svg, width=wide, height=high or wide))


def ico(sizes: tuple[int, ...]) -> bytes:
    """A Windows icon. Small sizes are plain bitmaps, because older tools can't read PNG in them."""
    from PIL import Image

    entries, data, at = [], [], 6 + 16 * len(sizes)
    for size in sizes:
        raw = png(icon(size), size)
        if size < 256:
            image = Image.open(io.BytesIO(raw)).convert("RGBA")
            rows = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes("raw", "BGRA")
            mask = b"\0" * (((size + 31) // 32) * 4 * size)
            raw = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(rows) + len(mask), 0, 0, 0, 0) + rows + mask
        entries.append(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(raw), at))
        data.append(raw)
        at += len(raw)
    return struct.pack("<HHH", 0, 1, len(sizes)) + b"".join(entries) + b"".join(data)


def write(out: Path, name: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    drawings = {
        "bird.svg": picture(bird()), "bird-small.svg": picture(bird(small=True)),
        "bird-white.svg": picture(bird(body="#ffffff", eye=None)), "bird-black.svg": picture(bird(body="#000000", eye=None)),
        "icon.svg": icon(), "icon-small.svg": icon(32),
        "logo.svg": logo(name), "logo-white.svg": logo(name, "#ffffff", None, "#ffffff"), "logo-black.svg": logo(name, "#000000", None, "#000000"),
        "banner.svg": banner(name),
    }
    for file, svg in drawings.items():
        (out / file).write_text(svg, "utf-8", newline="\n")
    (out / "icon.ico").write_bytes(ico(ICON_SIZES))
    (out / "favicon.ico").write_bytes(ico((16, 32, 48)))
    for size in (16, 32, 48, 180, 192, 256, 512, 1024):
        (out / f"icon-{size}.png").write_bytes(png(icon(size), size))
    (out / "bird-1024.png").write_bytes(png(drawings["bird.svg"], 1024))
    box = drawings["logo.svg"].split('viewBox="')[1].split('"')[0].split()
    (out / "logo-1600.png").write_bytes(png(drawings["logo.svg"], 1600, round(1600 * float(box[3]) / float(box[2]))))


if __name__ == "__main__":
    write(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "Proofcrow")
