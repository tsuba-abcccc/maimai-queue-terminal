"""Draws the maimai Q logo (design 24, 2026-11-30) and writes it to every place that uses it.

    cloud-server/.venv/bin/python docs/branding/make_logo.py

Everything comes from the numbers below, so a change of the shape is made here and nowhere else.
The shape lives in a box of 1000 x 1000 around (0, 0); in a launcher icon that box is the visible
72 dp. Angles run clockwise from the right, as in SVG.

The ring is the cabinet: eight buttons in their real places (none straight up, right, down or
left) with the rim between them, open at the lower right. A dot inside is the group playing, the
two outside are the ones waiting; together they read as a Q.
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
BUTTONS = [22.5 + 45 * k for k in range(8)]
BLUE, WHITE, YELLOW, ORANGE = "#007AFF", "#FFFFFF", "#FFD34D", "#FF9F0A"
# How strong the rim is beside the buttons. One value on every ground looks different on each of
# them: beside near-black buttons on white the ring fell into eight blocks. So it is set by
# ground, towards the blue icon's look.
RIM_ALPHA = 0.28
# ground, ring and waiting dots, the dot inside, the rim's strength
GROUNDS = {
    "player": (BLUE, WHITE, YELLOW, 0.28),
    "terminal": ("#1F2C49", WHITE, YELLOW, 0.40),
    "management": (WHITE, BLUE, ORANGE, 0.30),
    "local": ("#66718A", WHITE, YELLOW, 0.28),
}


def shape(small=False):
    """The shapes, back to front: (kind, numbers, role); roles are rim, ink and accent."""
    if small:  # 24 dp and below: thicker, one dot waiting
        scale, centre, outer, ratio = 0.97, -14, 352, 0.69
        inside = (0.30, 0.48)
        waiting = [(30, 70)]
    else:
        # Placed by eye (the maintainer's wish): the ring stands a little to the upper left of the
        # middle, as far as the weight of the whole, tail included, is to the lower right of it.
        # The outermost dot stays within the 66 dp no launcher cuts into (458 of the box).
        scale, centre, outer, ratio = 0.93, -16, 346, 0.725
        inside = (0.415, 0.45)
        waiting = [(28, 48), (28 + 48 + 22 + 33, 33)]
    inner = outer * ratio
    diagonal = math.cos(math.radians(45))
    c = centre

    def dot(distance, radius, role):
        at = centre + distance * diagonal * scale
        return ("dot", (at, at, radius * scale), role)

    half = 11.25  # a button takes as much of the ring as the rim beside it
    parts = [("band", (c, inner * scale, outer * scale, 45 + half, 405 - half), "rim")]
    parts += [("band", (c, inner * scale, outer * scale, a - half, a + half), "ink") for a in BUTTONS]
    parts.append(dot(inner * inside[0], inner * inside[1], "accent"))
    parts += [dot(outer + away, radius, "ink") for away, radius in waiting]
    return parts


def n(value):
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def path(part, k=1.0, shift=0.0):
    """SVG path data of one part, scaled by k and moved by shift in both directions."""
    kind, v, _ = part
    if kind == "dot":
        x, y, r = v[0] * k + shift, v[1] * k + shift, v[2] * k
        return f"M{n(x - r)},{n(y)}a{n(r)},{n(r)} 0 1 1 {n(2 * r)},0a{n(r)},{n(r)} 0 1 1 {n(-2 * r)},0Z"
    c, r0, r1, a0, a1 = v
    def at(r, a):
        a = math.radians(a)
        return f"{n((c + r * math.cos(a)) * k + shift)},{n((c + r * math.sin(a)) * k + shift)}"
    large = 1 if a1 - a0 > 180 else 0
    return (f"M{at(r1, a0)}A{n(r1 * k)},{n(r1 * k)} 0 {large} 1 {at(r1, a1)}"
            f"L{at(r0, a1)}A{n(r0 * k)},{n(r0 * k)} 0 {large} 0 {at(r0, a0)}Z")


def svg(ink, accent, rim=RIM_ALPHA, small=False, ground=None, radius=0, box=1000):
    body = "" if ground is None else f'<rect width="{box}" height="{box}" rx="{radius}" fill="{ground}"/>'
    for part in shape(small):
        colour = accent if part[2] == "accent" else ink
        alpha = f' fill-opacity="{rim}"' if part[2] == "rim" else ""
        body += f'<path fill="{colour}"{alpha} d="{path(part, 1.0, box / 2)}"/>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {box} {box}" role="img" '
            f'aria-label="maimai Q">{body}</svg>\n')


def vector(size_dp, viewport, ink, accent, rim=RIM_ALPHA, small=False, k=1.0):
    lines = ['<?xml version="1.0" encoding="utf-8"?>',
             "<!-- Written by docs/branding/make_logo.py -->",
             '<vector xmlns:android="http://schemas.android.com/apk/res/android"',
             f'    android:width="{size_dp}dp"', f'    android:height="{size_dp}dp"',
             f'    android:viewportWidth="{viewport}"', f'    android:viewportHeight="{viewport}">']
    for part in shape(small):
        colour = accent if part[2] == "accent" else ink
        lines.append("    <path")
        if part[2] == "rim":
            lines.append(f'        android:fillAlpha="{rim}"')
        lines.append(f'        android:fillColor="{colour}"')
        lines.append(f'        android:pathData="{path(part, k, viewport / 2)}" />')
    return "\n".join(lines + ["</vector>", ""])


def background(colour):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!-- Written by docs/branding/make_logo.py -->\n'
            '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
            '    android:width="108dp"\n    android:height="108dp"\n'
            '    android:viewportWidth="108"\n    android:viewportHeight="108">\n'
            f'    <path\n        android:fillColor="{colour}"\n        android:pathData="M0,0h108v108h-108z" />\n</vector>\n')


def rgba(colour, alpha=1.0):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5)) + (round(255 * alpha),)


def picture(size, ink, accent, rim=RIM_ALPHA, small=False, ground=None, radius=0.0):
    """A PNG picture, drawn eight times as large and scaled down."""
    big = size * 8
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    if ground:
        ImageDraw.Draw(image).rounded_rectangle((0, 0, big - 1, big - 1), radius * big, fill=rgba(ground))
    for kind, v, role in shape(small):
        layer = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        fill = rgba(accent if role == "accent" else ink, rim if role == "rim" else 1.0)
        to = lambda u: (u / 1000 + 0.5) * big
        if kind == "dot":
            x, y, r = to(v[0]), to(v[1]), v[2] / 1000 * big
            draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)
        else:
            c, r0, r1, a0, a1 = v
            steps = max(8, int(a1 - a0) * 4)
            angles = [math.radians(a0 + (a1 - a0) * i / steps) for i in range(steps + 1)]
            points = [(to(c + r1 * math.cos(a)), to(c + r1 * math.sin(a))) for a in angles]
            points += [(to(c + r0 * math.cos(a)), to(c + r0 * math.sin(a))) for a in reversed(angles)]
            draw.polygon(points, fill=fill)
        image = Image.alpha_composite(image, layer)
    return image.resize((size, size), Image.LANCZOS)


def write(relative, content):
    target = ROOT / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        target.write_text(content)
    else:
        content.save(target, optimize=True)


def main():
    here = "docs/branding"
    _, ink, accent, rim = GROUNDS["management"]
    write(f"{here}/maimai-q-logo.svg", svg(ink, accent, rim))
    write(f"{here}/maimai-q-logo-small.svg", svg(ink, accent, rim, small=True))
    write(f"{here}/maimai-q-logo-mono.svg", svg("#000000", "#000000"))
    for name, (ground, ink, accent, rim) in GROUNDS.items():
        write(f"{here}/maimai-q-icon-{name}.svg", svg(ink, accent, rim, ground=ground, radius=225))
    # All four icons in one picture
    sheet = Image.new("RGBA", (4 * 256 + 5 * 32, 256 + 64), rgba("#E5E7EB"))
    for i, (ground, ink, accent, rim) in enumerate(GROUNDS.values()):
        icon = picture(256, ink, accent, rim, ground=ground, radius=0.225)
        sheet.alpha_composite(icon, (32 + i * 288, 32))
    write(f"{here}/maimai-q-icons-preview.png", sheet)

    # Launcher icons: the 1000 box is the visible 72 of the 108 dp, so the canvas is 1500.
    # The terminal's is the one in main; the local and management builds have their own.
    res = {"terminal": "android/app/src/main/res", "management": "android/app/src/management/res",
           "local": "android/app/src/local/res", "player": "android/player-app/src/main/res"}
    for name, folder in res.items():
        ground, ink, accent, rim = GROUNDS[name]
        write(f"{folder}/drawable/ic_launcher_background.xml", background(ground))
        write(f"{folder}/drawable/ic_launcher_foreground.xml", vector(108, 1500, ink, accent, rim))
        if name in ("terminal", "player"):
            write(f"{folder}/drawable/ic_launcher_monochrome.xml", vector(108, 1500, "#FF000000", "#FF000000"))
    # The status bar's icon, 24 dp, filled out to its edges
    write("android/player-app/src/main/res/drawable/ic_notification.xml",
          vector(24, 1000, "#FFFFFFFF", "#FFFFFFFF", small=True, k=1.12))

    # The web page
    ground, ink, accent, rim = GROUNDS["player"]
    write("public-site/public/favicon.svg", svg(ink, accent, rim, small=True, ground=ground, radius=225))
    write("public-site/public/favicon-32.png", picture(32, ink, accent, rim, small=True, ground=ground, radius=0.225))
    write("public-site/public/apple-touch-icon.png", picture(180, ink, accent, rim, ground=ground))

    # AppIcons.Logo of the player app: printed, to be pasted there (viewport 720, the shape alone)
    for part in shape():
        print(part[2], path(part, 1.0, 360))


if __name__ == "__main__":
    main()
