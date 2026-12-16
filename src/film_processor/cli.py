"""Command-line interface: `filmproc`."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path

import numpy as np

from . import __version__, filmfile
from .chemistry import AGITATION, DEVELOPERS
from .development import DevelopSettings, develop, plan_development
from .exposure import CAMERA_FILTERS, ExposureSettings, expose
from .images import load_image, save_image
from .printing import BW_GRADE_RANGE, CALLIER_Q, PAPER_TONES, PrintSettings, print_negative
from .printing import view_negative as light_table
from .stocks import FORMATS, STOCKS, get_stock

log = logging.getLogger("filmproc")


def parse_minutes(text: str) -> float:
    """Development time as minutes ("6.5") or minutes and seconds ("6:30")."""
    try:
        if ":" in text:
            minutes, seconds = text.split(":", 1)
            value = int(minutes) + float(seconds) / 60.0
        else:
            value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a time: {text!r} (use 6.5 or 6:30)") from None
    if value <= 0:
        raise argparse.ArgumentTypeError("time must be positive")
    return value


def _format_minutes(minutes: float) -> str:
    whole = int(minutes)
    seconds = round((minutes - whole) * 60)
    if seconds == 60:
        whole, seconds = whole + 1, 0
    return f"{whole}:{seconds:02d}"


# -- option groups ------------------------------------------------------------------------

def _exposure_options() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False)
    g = p.add_argument_group("exposure")
    g.add_argument("--stock", default="color-400", choices=sorted(STOCKS),
                   help="film stock (default: color-400)")
    g.add_argument("--format", dest="film_format", default="35mm", choices=list(FORMATS),
                   help="film format; smaller formats show more grain (default: 35mm)")
    g.add_argument("--width", type=int, metavar="PX",
                   help="resize the photo so its long edge has PX pixels (the scan "
                        "resolution); more pixels show finer grain detail")
    g.add_argument("--ev", type=float, default=0.0,
                   help="exposure compensation in stops, e.g. -1 or +2 (default: 0)")
    g.add_argument("--ei", type=float, metavar="ISO",
                   help="rate the film at this exposure index instead of its box speed; "
                        "combine with --push to push-process")
    g.add_argument("--filter", dest="camera_filter", choices=sorted(CAMERA_FILTERS),
                   help="coloured filter on the lens (black-and-white film)")
    g.add_argument("--headroom", type=float, default=1.5, metavar="STOPS",
                   help="how much brighter than white clipped highlights are assumed to be "
                        "(default: 1.5)")
    g.add_argument("--input-contrast", type=float, default=1.3, metavar="X",
                   help="contrast already baked into the photo, undone before exposure; "
                        "1.0 for scene-linear input (default: 1.3)")
    g.add_argument("--seed", type=int, help="random seed for the grain (default: random)")
    return p


def _develop_options() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False)
    g = p.add_argument_group("development")
    g.add_argument("--developer", choices=list(DEVELOPERS),
                   help="developer (default: d76 for black-and-white, c41 for colour)")
    g.add_argument("--time", dest="minutes", type=parse_minutes, metavar="MIN",
                   help="development time as minutes or m:ss (default: recommended time)")
    g.add_argument("--temp", dest="temp_c", type=float, metavar="C",
                   help="developer temperature in °C (default: 20, or 37.8 for c41); "
                        "without --time the time is adjusted to match")
    g.add_argument("--agitation", default="intermittent", choices=list(AGITATION),
                   help="how the tank is agitated (default: intermittent)")
    g.add_argument("--push", type=float, default=0.0, metavar="STOPS",
                   help="push (+) or pull (-) development in stops; ignored with --time")
    return p


def _print_options() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False)
    g = p.add_argument_group("printing")
    g.add_argument("--method", default="print", choices=("print", "scan"),
                   help="optical print on paper, or scan and invert (default: print)")
    g.add_argument("--timing", default="metered", choices=("metered", "auto"),
                   help="set print exposure from a metered grey card on the same film, or "
                        "from the picture's average like a lab machine (default: metered)")
    g.add_argument("--brightness", type=float, default=0.0, metavar="STOPS",
                   help="make the print lighter (+) or darker (-) (default: 0)")
    g.add_argument("--filter-y", type=float, default=0.0, metavar="CC",
                   help="extra yellow filtration; adding yellow removes yellow from the print")
    g.add_argument("--filter-m", type=float, default=0.0, metavar="CC",
                   help="extra magenta filtration; adding magenta removes magenta from the print")
    g.add_argument("--contrast", type=float, default=1.0, metavar="X",
                   help="multiply the paper (or scan) contrast (default: 1.0)")
    g.add_argument("--grade", type=float, default=2.0,
                   help=f"black-and-white paper grade {min(BW_GRADE_RANGE)} (soft) to "
                        f"{max(BW_GRADE_RANGE)} (hard) (default: 2)")
    g.add_argument("--enlarger", default="diffuser", choices=list(CALLIER_Q),
                   help="black-and-white enlarger light source (default: diffuser)")
    g.add_argument("--paper-tone", default="neutral", choices=list(PAPER_TONES),
                   help="black-and-white paper tone (default: neutral)")
    g.add_argument("--blur", dest="blur_um", type=float, default=2.5, metavar="UM",
                   help="enlarger lens or scanner blur, in µm on the film (default: 2.5)")
    g.add_argument("--bits", type=int, default=8, choices=(8, 16),
                   help="bits per channel of the output (16 needs .png)")
    return p


def _exposure_settings(a: argparse.Namespace) -> ExposureSettings:
    return ExposureSettings(stock=a.stock, film_format=a.film_format, ev=a.ev, ei=a.ei,
                            camera_filter=a.camera_filter, headroom=a.headroom,
                            input_contrast=a.input_contrast, seed=a.seed)


def _develop_settings(a: argparse.Namespace) -> DevelopSettings:
    return DevelopSettings(developer=a.developer, minutes=a.minutes, temp_c=a.temp_c,
                           agitation=a.agitation, push=a.push)


def _print_settings(a: argparse.Namespace) -> PrintSettings:
    return PrintSettings(method=a.method, timing=a.timing, brightness=a.brightness,
                         filter_y=a.filter_y, filter_m=a.filter_m, contrast=a.contrast,
                         grade=a.grade, enlarger=a.enlarger, paper_tone=a.paper_tone,
                         blur_um=a.blur_um)


# -- reporting ----------------------------------------------------------------------------

def _say(text: str) -> None:
    print(text, flush=True)


def _describe_exposure(latent: filmfile.LatentImage) -> str:
    m = latent.meta
    stock = get_stock(m["stock"])
    parts = [f"Exposed {stock.name} ({m['film_format']}, {m['width']}x{m['height']} px, "
             f"{m['pitch_um']:.1f} µm per pixel) at EI {m['ei']:g}"]
    if m["ev"]:
        parts.append(f"{m['ev']:+g} EV")
    if m.get("camera_filter"):
        parts.append(f"{m['camera_filter']} filter")
    return ", ".join(parts)


def _describe_development(neg: filmfile.Negative) -> str:
    m = neg.meta
    push = f", push {m['push']:+.1f}" if abs(m["push"]) >= 0.05 else ""
    return (f"Developed in {DEVELOPERS[m['developer']].name} for "
            f"{_format_minutes(m['minutes'])} at {m['temp_c']:g} °C, {m['agitation']} "
            f"agitation{push}")


def _describe_print(settings: PrintSettings, info: dict) -> str:
    if settings.method == "scan":
        return "Scanned and inverted"
    if "filter_y" in info:
        return (f"Printed on colour paper with {info['filter_y']}Y {info['filter_m']}M "
                f"filtration")
    return f"Printed on grade {info['grade']:g} paper ({settings.paper_tone})"


# -- commands -----------------------------------------------------------------------------

def cmd_process(a: argparse.Namespace) -> None:
    src = Path(a.input)
    out_dir = Path(a.output) if a.output else src.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = src.stem
    ext = ".png" if a.bits == 16 else a.ext

    latent = expose(load_image(src, a.width), _exposure_settings(a))
    _say(_describe_exposure(latent))
    neg = develop(latent, _develop_settings(a))
    _say(_describe_development(neg))
    if a.keep_film:
        filmfile.save(out_dir / f"{stem}.latent.npz", latent)
        filmfile.save(out_dir / f"{stem}.neg.npz", neg)
    neg_path = out_dir / f"{stem}_negative{ext}"
    save_image(neg_path, light_table(neg), a.bits)
    info: dict = {}
    settings = _print_settings(a)
    positive = print_negative(neg, settings, info)
    pos_path = out_dir / f"{stem}_{settings.method}{ext}"
    save_image(pos_path, positive, a.bits)
    _say(_describe_print(settings, info))
    _say(f"Wrote {neg_path} and {pos_path}")


def cmd_expose(a: argparse.Namespace) -> None:
    latent = expose(load_image(a.input, a.width), _exposure_settings(a))
    filmfile.save(a.output, latent)
    _say(_describe_exposure(latent))
    _say(f"Wrote {a.output}")


def cmd_develop(a: argparse.Namespace) -> None:
    film = filmfile.load(a.input)
    if not isinstance(film, filmfile.LatentImage):
        raise ValueError(f"{a.input} is already developed")
    neg = develop(film, _develop_settings(a))
    filmfile.save(a.output, neg)
    _say(_describe_development(neg))
    _say(f"Wrote {a.output}")
    if a.view:
        save_image(a.view, light_table(neg))
        _say(f"Wrote {a.view}")


def _load_negative(path: str) -> filmfile.Negative:
    film = filmfile.load(path)
    if not isinstance(film, filmfile.Negative):
        raise ValueError(f"{path} is not developed yet; run `filmproc develop` first")
    return film


def cmd_print(a: argparse.Namespace) -> None:
    neg = _load_negative(a.input)
    info: dict = {}
    settings = _print_settings(a)
    save_image(a.output, print_negative(neg, settings, info), a.bits)
    _say(_describe_print(settings, info))
    _say(f"Wrote {a.output}")


def cmd_view(a: argparse.Namespace) -> None:
    save_image(a.output, light_table(_load_negative(a.input)))
    _say(f"Wrote {a.output}")


def cmd_microscope(a: argparse.Namespace) -> None:
    from .microscope import MicroscopeSettings, render

    film = filmfile.load(a.input)
    settings = MicroscopeSettings(x=a.x, y=a.y, size_um=a.size, pixels=a.pixels,
                                  stage=a.stage, layer=a.layer, section=a.section)
    image, info = render(film, settings)
    save_image(a.output, image)
    if "latent" in info:
        state = f"{info['latent']:,} of them with a latent image"
    else:
        state = f"{info['developed']:,} of them developed"
    _say(f"{info['grains']:,} grains in a {a.size:g} µm field at ({info['x_px']}, "
         f"{info['y_px']}) px, {state} (section {info['section']:.3g} of the emulsion "
         "thickness)")
    _say(f"Wrote {a.output}")


def cmd_curves(a: argparse.Namespace) -> None:
    from .analysis import measure
    from .charts import curves_plot

    stock = get_stock(a.stock)
    report = measure(a.stock, _develop_settings(a))
    _say(f"{stock.name}, {DEVELOPERS[report.developer].name}, "
         f"{_format_minutes(report.minutes)} at {report.temp_c:g} °C"
         + (f", push {report.push:+.1f}" if abs(report.push) >= 0.05 else ""))
    _say(f"{'layer':8s} {'fog':>6s} {'speed point':>12s} {'gradient':>9s} {'granularity':>12s}")
    for i, name in enumerate(report.layer_names):
        _say(f"{name:8s} {report.fog[i]:6.2f} {report.speed_point[i]:+9.2f} st "
             f"{report.gradient[i]:9.2f} {report.granularity[i]:12.1f}")
    if a.output:
        title = (f"{stock.name} - {DEVELOPERS[report.developer].name}, "
                 f"{_format_minutes(report.minutes)} at {report.temp_c:g} °C")
        plot = curves_plot(report.stops, report.density, report.layer_names, title,
                           {"speed point": float(np.mean(report.speed_point))})
        save_image(a.output, plot)
        _say(f"Wrote {a.output}")


def cmd_chart(a: argparse.Namespace) -> None:
    from .charts import test_chart

    save_image(a.output, test_chart(a.width))
    _say(f"Wrote {a.output}")


def cmd_gui(a: argparse.Namespace) -> None:
    from .gui import serve

    serve(a.port, open_browser=not a.no_browser)


def cmd_list(a: argparse.Namespace) -> None:
    _say("Film stocks:")
    for s in STOCKS.values():
        _say(f"  {s.key:20s} ISO {s.iso:<5d} {s.summary}")
    _say("\nDevelopers:")
    for d in DEVELOPERS.values():
        _say(f"  {d.key:14s} {d.name}: {d.summary} ({_format_minutes(d.time_ref)} at "
             f"{d.temp_ref:g} °C for a typical film)")
    _say("\nFormats:")
    for f in FORMATS.values():
        _say(f"  {f.key:8s} {f.name} ({f.width_mm:g} x {f.height_mm:g} mm)")
    _say("\nCamera filters (black-and-white film):")
    for key, (desc, _) in CAMERA_FILTERS.items():
        _say(f"  {key:8s} {desc}")
    _say("\nRecommended development times at the reference temperature:")
    for s in STOCKS.values():
        times = []
        for d in DEVELOPERS.values():
            if d.kind == s.kind:
                plan = plan_development(s, DevelopSettings(developer=d.key))
                times.append(f"{d.key} {_format_minutes(plan.minutes)}")
        _say(f"  {s.key:20s} " + ", ".join(times))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="filmproc",
        description="Simulate analog film: expose a photo onto film, develop it into a "
                    "negative, and print or scan the negative.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="show progress details")
    sub = parser.add_subparsers(dest="command", required=True, metavar="command")
    exp, dev, prn = _exposure_options(), _develop_options(), _print_options()

    p = sub.add_parser("process", parents=[exp, dev, prn],
                       help="expose, develop and print a photo in one go",
                       description="Expose a photo onto film, develop it and print it. "
                                   "Writes NAME_negative and NAME_print (or NAME_scan).")
    p.add_argument("input", help="input photo (JPEG, PNG, TIFF, ...)")
    p.add_argument("-o", "--output", metavar="DIR", help="output folder (default: next to "
                                                         "the input)")
    p.add_argument("--ext", default=".jpg", choices=(".jpg", ".png", ".tif"),
                   help="output file type (default: .jpg)")
    p.add_argument("--keep-film", action="store_true",
                   help="also save the exposed and developed film as .npz files")
    p.set_defaults(func=cmd_process)

    p = sub.add_parser("expose", parents=[exp], help="expose a photo onto film",
                       description="Expose a photo onto film and save the latent image.")
    p.add_argument("input", help="input photo")
    p.add_argument("-o", "--output", required=True, metavar="FILE.latent.npz")
    p.set_defaults(func=cmd_expose)

    p = sub.add_parser("develop", parents=[dev], help="develop exposed film into a negative",
                       description="Develop a latent image into a negative.")
    p.add_argument("input", metavar="FILE.latent.npz")
    p.add_argument("-o", "--output", required=True, metavar="FILE.neg.npz")
    p.add_argument("--view", metavar="IMAGE", help="also save the negative as seen on a light "
                                                   "table")
    p.set_defaults(func=cmd_develop)

    p = sub.add_parser("print", parents=[prn], help="print or scan a negative",
                       description="Make a positive from a developed negative.")
    p.add_argument("input", metavar="FILE.neg.npz")
    p.add_argument("-o", "--output", required=True, metavar="IMAGE")
    p.set_defaults(func=cmd_print)

    p = sub.add_parser("view", help="show a negative as seen on a light table")
    p.add_argument("input", metavar="FILE.neg.npz")
    p.add_argument("-o", "--output", required=True, metavar="IMAGE")
    p.set_defaults(func=cmd_view)

    p = sub.add_parser("microscope", help="look at the grains of a film under a microscope",
                       description="Render a small patch of exposed or developed film at "
                                   "grain level, every grain placed individually.")
    p.add_argument("input", metavar="FILE.npz", help="exposed (.latent.npz) or developed "
                                                     "(.neg.npz) film")
    p.add_argument("-o", "--output", required=True, metavar="IMAGE")
    p.add_argument("--x", type=float, default=0.5, help="horizontal position, 0 to 1 "
                                                        "(default: 0.5)")
    p.add_argument("--y", type=float, default=0.5, help="vertical position, 0 to 1 "
                                                        "(default: 0.5)")
    p.add_argument("--size", type=float, default=40.0, metavar="UM",
                   help="width of the field of view in µm (default: 40)")
    p.add_argument("--pixels", type=int, default=800, help="output size in pixels "
                                                           "(default: 800)")
    p.add_argument("--stage", choices=("latent", "developed", "fixed"),
                   help="latent: crystals before development; developed: silver next to "
                        "undeveloped crystals; fixed: the finished negative (default: fixed "
                        "for developed film, latent otherwise)")
    p.add_argument("--layer", default="all",
                   help="layer to show: all, or a layer name such as blue, green, red, pan")
    p.add_argument("--section", type=float, metavar="FRACTION",
                   help="show only this fraction of the emulsion thickness, like a thin "
                        "slice; 1 is all of it (default: thin enough to see single grains; "
                        "all of it for the dye clouds of finished colour film)")
    p.set_defaults(func=cmd_microscope)

    p = sub.add_parser("curves", parents=[dev], help="characteristic curves and grain of a "
                                                     "stock",
                       description="Print speed, contrast, fog and granularity of a stock "
                                   "for a development, and optionally plot its curves.")
    p.add_argument("stock", choices=sorted(STOCKS))
    p.add_argument("-o", "--output", metavar="IMAGE", help="save a plot of the curves")
    p.set_defaults(func=cmd_curves)

    p = sub.add_parser("chart", help="create a test chart to run through the film")
    p.add_argument("-o", "--output", required=True, metavar="IMAGE")
    p.add_argument("--width", type=int, default=3000, help="width in pixels (default: 3000)")
    p.set_defaults(func=cmd_chart)

    p = sub.add_parser("list", help="list film stocks, developers, formats and filters")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("gui", help="open the graphical interface in the web browser",
                       description="Start a local server for the graphical interface and open "
                                   "it in the web browser. Stop it with Ctrl+C.")
    p.add_argument("--port", type=int, default=0,
                   help="port to listen on, on this computer only (default: any free port)")
    p.add_argument("--no-browser", action="store_true",
                   help="don't open the browser; just print the address")
    p.set_defaults(func=cmd_gui)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(message)s")
    start = time.perf_counter()
    try:
        args.func(args)
    except BrokenPipeError:
        # The output went to a pager or `head` that has stopped reading; that is not an error.
        # Point stdout at nothing so that Python's final flush does not complain either.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except (KeyError, ValueError, OSError) as exc:
        message = exc.args[0] if isinstance(exc, KeyError) and exc.args else exc
        print(f"filmproc: error: {message}", file=sys.stderr)
        return 1
    log.info("done in %.1f s", time.perf_counter() - start)
    return 0


if __name__ == "__main__":
    sys.exit(main())
