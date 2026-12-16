"""Film under the microscope: every grain of a small patch, placed and developed one by one.

The main simulation only needs per-pixel grain statistics. Here the same physics is applied to
individual grains: each one gets a position, a size and a sensitivity drawn from its sublayer's
distributions, a Poisson number of absorbed photons from the local exposure, and, if it has a
latent image (or a fog centre), a developed fraction from the local development progress.

What is drawn:
* latent: the silver halide crystals before development (cubes seen from above, or flat
  hexagonal plates for tabular emulsions). Crystals carrying a latent image get a dark dot;
  the real latent-image speck is a few silver atoms, far too small to see.
* developed: developed grains have turned into dark clumps of filamentary silver (sized by
  Nutting's law so they block the right amount of light); undeveloped crystals are still there.
* fixed: the finished negative. The fixer has removed the undeveloped crystals. Colour film
  has also been bleached: the silver is gone and only the dye clouds remain.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter, map_coordinates

from .charts import label_font
from .chemistry import AGITATION, apply_dir_inhibition, run_development
from .development import DevelopSettings, build_emulsion, plan_development
from .emulsion import FOG_INDUCTION, FOG_RATE, coupler_dye, induction_times
from .filmfile import LatentImage, Negative
from .images import linear_to_srgb
from .printing import FILM_BASE, LIGHT_TABLE_KELVIN, _parallel_rows, film_spectra
from .spectral import spectral_to_rgb
from .stocks import FilmStock, get_stock

# Optical density of an undeveloped silver halide crystal, and of its edges, which scatter.
CRYSTAL_DENSITY = 0.10
CRYSTAL_EDGE_DENSITY = 0.25
SILVER_DENSITY = 2.5
SPECK_DENSITY = 1.5
# Without --section, show a slice thin enough that the crystals cover the field about this
# many times over: enough to see the crowd, few enough to see single grains.
AUTO_COVERAGE = 1.2


@dataclass
class MicroscopeSettings:
    x: float = 0.5  # position in the frame, 0..1 from the left
    y: float = 0.5  # position in the frame, 0..1 from the top
    size_um: float = 40.0
    pixels: int = 800
    stage: str | None = None  # "latent", "developed" or "fixed"
    layer: str = "all"
    # Fraction of the emulsion thickness to show. The emulsion is several grains thick, so
    # looking through all of it shows a crowd; a thin section (like a microtome slice) shows
    # individual grains. Density in the picture scales with the section. None picks one.
    section: float | None = None
    seed: int | None = None


@dataclass
class Grains:
    x: np.ndarray  # µm, in field coordinates
    y: np.ndarray
    diameter: np.ndarray
    hits: np.ndarray
    developed: np.ndarray  # developed fraction of the grain's silver, 0..1
    layer: np.ndarray
    cloud_um: np.ndarray
    covering: np.ndarray
    tabular: np.ndarray
    rotation: np.ndarray


def _field_conditions(film: LatentImage | Negative, stock: FilmStock, settings: MicroscopeSettings,
                      coords: np.ndarray) -> tuple[np.ndarray, np.ndarray, object, object]:
    """Log exposure and development progress (layers, points) at film pixel coordinates."""
    if isinstance(film, Negative):
        dev = DevelopSettings(developer=film.meta["developer"], minutes=film.meta["minutes"],
                              temp_c=film.meta["temp_c"], agitation=film.meta["agitation"])
    else:
        dev = DevelopSettings()
    plan = plan_development(stock, dev)
    emulsion = build_emulsion(stock, plan)

    # Development progress and final density of uniform patches over a range of exposures.
    grid = np.linspace(-6.0, 3.5, 400, dtype=np.float32)
    logh_grid = np.tile(grid, (emulsion.layers, 1))
    progress = run_development(emulsion.layer_mean, logh_grid, plan.minutes, plan.rate,
                               plan.developer.exhaustion, AGITATION[plan.agitation])
    if stock.kind == "color":
        progress = apply_dir_inhibition(emulsion.layer_mean, logh_grid, progress,
                                        stock.dir_self, stock.dir_cross, stock.dir_um)

    if isinstance(film, LatentImage):
        logh = np.stack([map_coordinates(layer, coords, order=1, mode="nearest")
                         for layer in film.log_exposure])
    else:
        # The negative only stores density. Smooth away the pixel grain and look up which
        # exposure gives that density after this development.
        density = np.stack([emulsion.layer_mean(i, logh_grid[i], progress[i])
                            for i in range(emulsion.layers)])
        if stock.kind == "color":
            density = coupler_dye(density, stock.coupler_max)
        logh = []
        for i, layer in enumerate(film.density):
            local = map_coordinates(gaussian_filter(layer, 1.5), coords, order=1,
                                    mode="nearest")
            curve = np.maximum.accumulate(density[i])
            logh.append(np.interp(local, curve, grid))
        logh = np.array(logh)
    prog = np.stack([np.interp(logh[i], grid, progress[i]) for i in range(emulsion.layers)])
    return logh, prog, emulsion, plan


def _make_grains(film: LatentImage | Negative, stock: FilmStock, settings: MicroscopeSettings,
                 rng: np.random.Generator, dye_only: bool) -> tuple[Grains, dict]:
    meta = film.meta
    pitch = float(meta["pitch_um"])
    cx = settings.x * meta["width"]
    cy = settings.y * meta["height"]
    margin = 3.0  # µm around the field, so grains overlapping the edge are drawn too
    span = settings.size_um + 2 * margin

    layers = range(len(stock.layers))
    if settings.layer != "all":
        names = [layer.name for layer in stock.layers]
        if settings.layer not in names:
            raise ValueError(f"unknown layer {settings.layer!r}; this film has "
                             f"{', '.join(names)} (or use all)")
        layers = [names.index(settings.layer)]

    # A coarse grid of film conditions across the field, interpolated per grain.
    n = 9
    gx = np.linspace(-span / 2, span / 2, n)
    yy, xx = np.meshgrid(gx, gx, indexing="ij")
    coords = np.stack([cy + yy.ravel() / pitch, cx + xx.ravel() / pitch])
    logh, progress, emulsion, plan = _field_conditions(film, stock, settings, coords)
    logh = logh.reshape(-1, n, n)
    progress = progress.reshape(-1, n, n)

    shift, scale, fog_k = emulsion.shift, emulsion.scale, emulsion.fog_k
    # Grains per µm² of film, and how often their crystals cover the field over.
    numbers = {(i, j): float(np.sum(emulsion.classes[i][j].number)) * scale[i]
               for i in layers for j in range(len(stock.layers[i].sublayers))}
    coverage = sum(n * np.pi / 4.0 * stock.layers[i].sublayers[j].grain_um ** 2
                   * np.exp(2.0 * stock.layers[i].sublayers[j].spread ** 2)
                   for (i, j), n in numbers.items())
    section = settings.section
    if section is None:
        section = 1.0 if dye_only else min(1.0, AUTO_COVERAGE / coverage)

    out: dict[str, list[np.ndarray]] = {k: [] for k in Grains.__dataclass_fields__}
    for i in layers:
        layer = stock.layers[i]
        for j, sub in enumerate(layer.sublayers):
            count = rng.poisson(numbers[i, j] * span * span * section)
            x = rng.uniform(-span / 2, span / 2, count)
            y = rng.uniform(-span / 2, span / 2, count)
            d = sub.grain_um * np.exp(sub.spread * rng.standard_normal(count))
            area = np.pi / 4.0 * d**2
            per_area = 2.0**sub.speed / (np.pi / 4.0 * sub.grain_um**2)
            sens = area * per_area * 2.0 ** (sub.speed_spread * rng.standard_normal(count))
            fx = np.interp(x, gx, np.arange(n))
            fy = np.interp(y, gx, np.arange(n))
            local_logh = map_coordinates(logh[i], [fy, fx], order=1)
            local_prog = map_coordinates(progress[i], [fy, fx], order=1)
            lam = 10.0 ** (local_logh + shift[i]) * sub.light * sens
            hits = rng.poisson(lam)
            tau = induction_times(stock, plan.developer.induction)
            started = np.clip(local_prog - tau[np.minimum(hits, tau.size - 1)], 0.0, None)
            rate = stock.dev_rate / np.sqrt(d)
            developed = 1.0 - np.exp(-rate * started)
            fog_centre = rng.random(count) < fog_k[i] * emulsion.fog_scale * area
            fog_started = np.clip(local_prog - FOG_INDUCTION * plan.developer.induction, 0.0,
                                  None)
            fogged = 1.0 - np.exp(-rate * FOG_RATE * fog_started)
            developed = np.where(fog_centre, np.maximum(developed, fogged), developed)
            out["x"].append(x)
            out["y"].append(y)
            out["diameter"].append(d)
            out["hits"].append(hits)
            out["developed"].append(developed)
            out["layer"].append(np.full(count, i))
            out["cloud_um"].append(np.full(count, sub.cloud_um))
            out["covering"].append(np.full(count, sub.covering))
            out["tabular"].append(np.full(count, sub.tabular))
            out["rotation"].append(rng.uniform(0, np.pi, count))
    grains = Grains(**{k: np.concatenate(v) for k, v in out.items()})
    info = {"x_px": int(round(cx)), "y_px": int(round(cy)), "section": section}
    return grains, info


def _stamp(canvas: np.ndarray, xs: np.ndarray, ys: np.ndarray, radius: np.ndarray,
           profile, weight: np.ndarray, px_um: float) -> None:
    """Add profile(dx, dy, index) * weight around each grain into canvas (field µm coords)."""
    size = canvas.shape[0]
    if xs.size == 0:
        return
    # Group grains by stamp size so each group is one vectorised operation.
    half = np.ceil(radius / px_um).astype(int) + 1
    for h in np.unique(half):
        sel = np.nonzero(half == h)[0]
        off = np.arange(-h, h + 1)
        oy, ox = np.meshgrid(off, off, indexing="ij")
        for chunk in np.array_split(sel, max(1, sel.size * (2 * h + 1) ** 2 // 4_000_000 + 1)):
            px = xs[chunk] / px_um + size / 2
            py = ys[chunk] / px_um + size / 2
            ix = np.floor(px).astype(int)[:, None, None] + ox
            iy = np.floor(py).astype(int)[:, None, None] + oy
            dx = (ix + 0.5 - px[:, None, None]) * px_um
            dy = (iy + 0.5 - py[:, None, None]) * px_um
            value = profile(dx, dy, chunk) * weight[chunk, None, None]
            ok = (ix >= 0) & (ix < size) & (iy >= 0) & (iy < size)
            np.add.at(canvas, (iy[ok], ix[ok]), value[ok])


def _crystal_profile(grains: Grains, px_um: float):
    """Coverage of a square (cubic) or hexagonal (tabular) crystal, anti-aliased."""

    def profile(dx: np.ndarray, dy: np.ndarray, idx: np.ndarray) -> np.ndarray:
        n_sides = np.where(grains.tabular[idx], 6, 4)
        # Circumradius giving the crystal the grain's projected area.
        area = np.pi / 4.0 * grains.diameter[idx] ** 2
        r = np.sqrt(2.0 * area / (n_sides * np.sin(2.0 * np.pi / n_sides)))[:, None, None]
        sides = n_sides[:, None, None]
        rot = grains.rotation[idx][:, None, None]
        reach = np.full(dx.shape, -np.inf)
        for k in range(6):
            angle = rot + 2.0 * np.pi * k / sides
            proj = dx * np.cos(angle) + dy * np.sin(angle)
            reach = np.where(k < sides, np.maximum(reach, proj), reach)
        inner = r * np.cos(np.pi / sides)
        inside = np.clip((inner - reach) / px_um + 0.5, 0.0, 1.0)
        edge = np.clip(1.0 - np.abs(inner - reach) / (1.5 * px_um), 0.0, 1.0)
        return CRYSTAL_DENSITY * inside + CRYSTAL_EDGE_DENSITY * edge

    return profile


# Developed silver is a tangle of filaments; it is drawn as a cluster of small blobs.
SILVER_BLOBS = 7


def _silver_profile(grains: Grains, px_um: float):
    """Coverage of a clump of filamentary silver around each developed grain."""

    def profile(dx: np.ndarray, dy: np.ndarray, idx: np.ndarray) -> np.ndarray:
        # Nutting's law: the clump blocks light over covering * area * developed fraction.
        # The blobs overlap, so together they are drawn somewhat larger than that.
        area = (grains.covering[idx] * np.pi / 4.0 * grains.diameter[idx] ** 2
                * grains.developed[idx])
        reach = np.sqrt(area / np.pi)[:, None, None]
        blob = 0.55 * reach
        # Blob positions follow from the grain's random rotation, so they are reproducible.
        phase = grains.rotation[idx][:, None, None]
        cover = np.zeros(dx.shape)
        for k in range(SILVER_BLOBS):
            angle = phase * (k + 3) * 2.399 + k * 2.399
            dist = reach * 0.75 * np.sqrt((k + 0.5) / SILVER_BLOBS)
            bx, by = dist * np.cos(angle), dist * np.sin(angle)
            edge = (blob - np.hypot(dx - bx, dy - by)) / px_um + 0.5
            cover = np.maximum(cover, np.clip(edge, 0.0, 1.0))
        return cover

    return profile


def _dye_clouds(grains: Grains, weight: np.ndarray, size: int, px_um: float) -> np.ndarray:
    """Density of Gaussian dye clouds (sigma cloud_um / 4), each holding its grain's weight.

    A finished colour negative shows tens of thousands of overlapping clouds, far too many to
    draw one by one. Clouds of the same size add up to the grains' weights blurred once, so
    the grains are spread onto a grid and blurred per cloud size. The clouds are soft, so the
    grid can be coarser than the picture (four cells per sigma) and is then interpolated.
    """
    out = np.zeros((size, size))
    half = size * px_um / 2.0
    centres = (np.arange(size) + 0.5) * px_um - half  # field µm of the picture's pixels
    for cloud in np.unique(grains.cloud_um):
        sel = grains.cloud_um == cloud
        sigma = cloud / 4.0
        step = max(px_um, sigma / 4.0)
        pad = 4.0 * sigma  # clouds just outside the field still reach into it
        origin = -half - pad
        n = int(np.ceil(2.0 * (half + pad) / step)) + 1
        # Bilinear splatting keeps each cloud's centre between grid cells where it belongs.
        gx = (grains.x[sel] - origin) / step - 0.5
        gy = (grains.y[sel] - origin) / step - 0.5
        x0, y0 = np.floor(gx).astype(int), np.floor(gy).astype(int)
        fx, fy = gx - x0, gy - y0
        grid = np.zeros((n, n))
        for dy, dx, share in ((0, 0, (1 - fx) * (1 - fy)), (0, 1, fx * (1 - fy)),
                              (1, 0, (1 - fx) * fy), (1, 1, fx * fy)):
            yi, xi = y0 + dy, x0 + dx
            ok = (xi >= 0) & (xi < n) & (yi >= 0) & (yi < n)
            np.add.at(grid, (yi[ok], xi[ok]), weight[sel][ok] * share[ok])
        # Splatting and the final interpolation each blur by a variance of 1/6 cell; take
        # that off the Gaussian so the clouds keep their true width.
        blur = np.sqrt((sigma / step) ** 2 - 1.0 / 3.0)
        grid = gaussian_filter(grid / step**2, blur, mode="constant", truncate=4.0)
        coord = (centres - origin) / step - 0.5
        rows, cols = np.meshgrid(coord, coord, indexing="ij")
        out += map_coordinates(grid, [rows, cols], order=1)
    return out


def render(film: LatentImage | Negative, settings: MicroscopeSettings
           ) -> tuple[np.ndarray, dict]:
    stock = get_stock(film.meta["stock"])
    stage = settings.stage or ("fixed" if isinstance(film, Negative) else "latent")
    if stage not in ("latent", "developed", "fixed"):
        raise ValueError("stage must be latent, developed or fixed")
    if settings.section is not None and not 0.0 < settings.section <= 1.0:
        raise ValueError("section must be a fraction between 0 and 1")
    if not (0.0 <= settings.x <= 1.0 and 0.0 <= settings.y <= 1.0):
        raise ValueError("x and y are fractions of the frame, between 0 and 1")
    seed = settings.seed if settings.seed is not None else int(film.meta["seed"])
    rng = np.random.default_rng([seed, 7])
    # Dye clouds are transparent and blur into each other anyway, so a finished colour
    # negative is shown through its full thickness, as a light microscope would see it.
    dye_only = stock.kind == "color" and stage == "fixed"
    grains, info = _make_grains(film, stock, settings, rng, dye_only)

    size = settings.pixels
    px_um = settings.size_um / size
    neutral = np.zeros((size, size))
    dyes = np.zeros((len(stock.layers), size, size))
    threshold = int(round(stock.latent_threshold))
    is_dev = grains.developed > 0.02
    info.update(grains=int(grains.x.size), developed=int(np.count_nonzero(is_dev)))

    radius = 0.75 * grains.diameter
    ones = np.ones(grains.x.size)
    if stage == "latent":
        _stamp(neutral, grains.x, grains.y, radius, _crystal_profile(grains, px_um), ones,
               px_um)
        speck = grains.hits >= threshold
        sx = grains.x[speck] + 0.25 * grains.diameter[speck] * np.cos(grains.rotation[speck])
        sy = grains.y[speck] + 0.25 * grains.diameter[speck] * np.sin(grains.rotation[speck])
        dot = max(0.12, 1.5 * px_um)
        _stamp(neutral, sx, sy, np.full(sx.size, dot),
               lambda dx, dy, idx: np.clip((dot - np.hypot(dx, dy)) / px_um + 0.5, 0, 1),
               np.full(sx.size, SPECK_DENSITY), px_um)
        info["latent"] = int(np.count_nonzero(speck))
    else:
        if stage == "developed":
            keep = ~is_dev
            _stamp(neutral, grains.x[keep], grains.y[keep], radius[keep],
                   _crystal_profile(_subset(grains, keep), px_um), ones[keep], px_um)
        if stock.kind == "bw" or stage == "developed":
            dev = _subset(grains, is_dev)
            _stamp(neutral, dev.x, dev.y, 0.9 * dev.diameter, _silver_profile(dev, px_um),
                   np.full(dev.x.size, SILVER_DENSITY), px_um)
        if stock.kind == "color":
            for i in range(len(stock.layers)):
                sel = is_dev & (grains.layer == i)
                sub = _subset(grains, sel)
                delta = 0.434 * sub.covering * np.pi / 4.0 * sub.diameter**2 * sub.developed
                dyes[i] = _dye_clouds(sub, delta, size, px_um)
            dyes = coupler_dye(dyes, stock.coupler_max)

    image = _light_table(stock, neutral, dyes)
    return _scale_bar(image, settings.size_um), info


def _subset(grains: Grains, mask: np.ndarray) -> Grains:
    return Grains(**{k: getattr(grains, k)[mask] for k in Grains.__dataclass_fields__})


def _light_table(stock: FilmStock, neutral: np.ndarray, dyes: np.ndarray) -> np.ndarray:
    size = neutral.shape[0]
    if stock.kind == "bw":
        t = np.power(10.0, -(neutral + stock.base_density + FILM_BASE))
        return linear_to_srgb(t[..., None] * np.asarray(stock.base_tint))
    spectra, base = film_spectra(stock)
    spectra, base = spectra.astype(np.float32), base.astype(np.float32)
    to_rgb = spectral_to_rgb(LIGHT_TABLE_KELVIN).T.astype(np.float32)
    amounts = np.moveaxis(dyes, 0, -1).astype(np.float32)
    rgb = np.empty((size, size, 3), dtype=np.float32)

    # Every pixel needs its full spectrum; doing all at once would hold hundreds of megabytes.
    def work(rows: slice) -> None:
        d = amounts[rows] @ spectra + base + neutral[rows, :, None].astype(np.float32)
        rgb[rows] = np.power(np.float32(10.0), -d) @ to_rgb

    _parallel_rows(work, size, size)
    return linear_to_srgb(rgb)


def _scale_bar(image: np.ndarray, size_um: float) -> np.ndarray:
    """Draw a labelled scale bar in the lower left corner."""
    h, w = image.shape[:2]
    nice = [1, 2, 5, 10, 20, 50, 100, 200]
    length_um = max(v for v in nice if v <= size_um / 4) if size_um >= 4 else size_um / 4
    img = Image.fromarray(np.round(image * 255).astype(np.uint8))
    draw = ImageDraw.Draw(img)
    font, has_micro = label_font(max(12, w // 40))
    bar = length_um / size_um * w
    x0, y0 = w * 0.05, h * 0.94
    draw.rectangle([x0 - 4, y0 - 4 - w // 30, x0 + bar + 4, y0 + 8], fill=(255, 255, 255))
    draw.rectangle([x0, y0, x0 + bar, y0 + 4], fill=(0, 0, 0))
    unit = "µm" if has_micro else "um"
    draw.text((x0 + bar / 2, y0 - 2), f"{length_um:g} {unit}", fill=(0, 0, 0), font=font,
              anchor="mb")
    return np.asarray(img, dtype=np.float32) / 255.0
