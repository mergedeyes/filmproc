"""A test chart to run through the film, and a plot of characteristic curves."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .images import linear_to_srgb


def label_font(size: int) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, bool]:
    """A font for labels, and whether it can draw the micro sign (Pillow's own font cannot)."""
    for name in ("DejaVuSans.ttf", "NotoSans-Regular.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size), True
        except OSError:
            continue
    return ImageFont.load_default(size=size), False


# Commonly published sRGB values of the 24 patches of a classic colour checker chart.
COLOUR_PATCHES = (
    (115, 82, 68), (194, 150, 130), (98, 122, 157), (87, 108, 67), (133, 128, 177),
    (103, 189, 170), (214, 126, 44), (80, 91, 166), (193, 90, 99), (94, 60, 108),
    (157, 188, 64), (224, 163, 46), (56, 61, 150), (70, 148, 73), (175, 54, 60),
    (231, 199, 31), (187, 86, 149), (8, 133, 161), (243, 243, 242), (200, 200, 200),
    (160, 160, 160), (122, 122, 121), (85, 85, 85), (52, 52, 52),
)
# Grey wedge: half-stop steps around mid grey (0.18 linear).
WEDGE_STOPS = np.arange(-7.5, 2.51, 0.5)


def test_chart(width: int = 3000) -> np.ndarray:
    """A 3:2 sRGB test chart: grey wedge, colour patches, gradient, resolution bars, a lamp."""
    height = width * 2 // 3
    u = width / 30.0  # layout unit
    img = np.full((height, width, 3), linear_to_srgb(np.float32(0.18)), dtype=np.float32)

    def box(x0: float, y0: float, x1: float, y1: float, value) -> None:
        img[int(y0):int(y1), int(x0):int(x1)] = value

    # Grey wedge across the top.
    step = (width - 2 * u) / WEDGE_STOPS.size
    for k, stop in enumerate(WEDGE_STOPS):
        v = linear_to_srgb(np.float32(min(0.18 * 2.0**stop, 1.0)))
        box(u + k * step, u, u + (k + 1) * step, 4 * u, v)

    # Colour patches, 6 x 4.
    pw, ph, gap = 2.6 * u, 2.6 * u, 0.3 * u
    for k, rgb in enumerate(COLOUR_PATCHES):
        col, row = k % 6, k // 6
        x0, y0 = u + col * (pw + gap), 5 * u + row * (ph + gap)
        box(x0, y0, x0 + pw, y0 + ph, np.array(rgb, dtype=np.float32) / 255.0)

    # Smooth gradient from black to white (linear light), for tonality and grain.
    x0, x1, y0, y1 = u, u + 6 * (pw + gap) - gap, 17.5 * u, 19 * u
    ramp = np.linspace(0.0, 1.0, int(x1) - int(x0), dtype=np.float32)
    img[int(y0):int(y1), int(x0):int(x1)] = linear_to_srgb(ramp ** 2.2)[None, :, None]

    # Resolution bars: black and white line pairs getting finer, horizontal and vertical.
    rx0, ry0 = 19.5 * u, 5 * u
    img[int(ry0):int(ry0 + 8 * u), int(rx0):int(rx0 + 9.5 * u)] = 1.0
    x = rx0 + 0.3 * u
    span = int(0.9 * u)
    for period in (32, 24, 16, 12, 8, 6, 4, 3, 2):
        half = max(1.0, period * width / 3000 / 2)
        bars = ((np.arange(span) // half) % 2 == 0).astype(np.float32) * 0.98 + 0.01
        img[int(ry0 + 0.3 * u):int(ry0 + 3.8 * u), int(x):int(x) + span] = bars[None, :, None]
        img[int(ry0 + 4.2 * u):int(ry0 + 4.2 * u) + span, int(x):int(x) + span] = \
            bars[:, None, None]
        x += u

    # A dark area with a bright lamp and a thin bright line: halation and irradiation.
    lx0, ly0, lx1, ly1 = 19.5 * u, 13.5 * u, 29 * u, 19 * u
    box(lx0, ly0, lx1, ly1, 0.02)
    cy, cx = (ly0 + ly1) / 2, lx0 + 2.5 * u
    yy, xx = np.mgrid[0:height, 0:width]
    lamp = (yy - cy) ** 2 + (xx - cx) ** 2 <= (0.6 * u) ** 2
    img[lamp] = 1.0
    box(lx0 + 5 * u, ly0 + 1.0 * u, lx0 + 5 * u + max(2, u / 12), ly1 - 1.0 * u, 1.0)
    box(lx0 + 6.5 * u, cy - 0.7 * u, lx0 + 8.5 * u, cy + 0.7 * u, 0.9)
    return np.clip(img, 0.0, 1.0)


def curves_plot(stops: np.ndarray, density: np.ndarray, layer_names: list[str], title: str,
                marks: dict[str, float], width: int = 1200, height: int = 800) -> np.ndarray:
    """Characteristic curves (density over stops of exposure) drawn as an sRGB image."""
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    font, _ = label_font(max(12, width // 70))
    left, right, top, bottom = width * 0.09, width * 0.97, height * 0.10, height * 0.88
    d_max = max(3.0, float(np.ceil(density.max() * 2) / 2))
    s_min, s_max = float(stops.min()), float(stops.max())

    def px(s: float, d: float) -> tuple[float, float]:
        return (left + (s - s_min) / (s_max - s_min) * (right - left),
                bottom - d / d_max * (bottom - top))

    for s in range(int(np.ceil(s_min)), int(np.floor(s_max)) + 1):
        x, _ = px(s, 0)
        draw.line([(x, top), (x, bottom)], fill=(225, 225, 225) if s else (150, 150, 150))
        draw.text((x, bottom + 6), f"{s:+d}" if s else "0", fill="black", font=font,
                  anchor="mt")
    for d in np.arange(0.0, d_max + 1e-9, 0.5):
        _, y = px(s_min, d)
        draw.line([(left, y), (right, y)], fill=(225, 225, 225))
        draw.text((left - 8, y), f"{d:.1f}", fill="black", font=font, anchor="rm")
    for name, s in marks.items():
        x, _ = px(s, 0)
        draw.line([(x, top), (x, bottom)], fill=(120, 120, 220), width=2)
        draw.text((x + 4, top + 4), name, fill=(80, 80, 200), font=font, anchor="lt")
    draw.rectangle([left, top, right, bottom], outline="black")

    colours = {"blue": (40, 90, 220), "green": (30, 150, 60), "red": (210, 40, 40)}
    for name, row in zip(layer_names, density, strict=True):
        pts = [px(float(s), float(d)) for s, d in zip(stops, row, strict=True)]
        draw.line(pts, fill=colours.get(name, (20, 20, 20)), width=3)
    draw.text((width / 2, top / 2), title, fill="black", font=font, anchor="mm")
    draw.text((width / 2, height - 12), "exposure in stops relative to metered mid grey",
              fill="black", font=font, anchor="mb")
    draw.text((12, top / 2), "density", fill="black", font=font, anchor="lm")
    return np.asarray(img, dtype=np.float32) / 255.0
