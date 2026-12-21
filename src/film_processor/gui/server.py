"""The local web server behind `filmproc gui`.

The page in static/ holds no simulation code. It sends the settings as JSON and gets pictures
back. The server keeps the opened photo and the latest exposed and developed films in memory,
so changing a print setting only prints again, and changing the development does not expose
the film again.
"""

from __future__ import annotations

import base64
import hmac
import io
import json
import logging
import math
import secrets
import tempfile
import threading
import time
import webbrowser
import zipfile
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import numpy as np
from PIL import Image

from .. import __version__
from ..analysis import measure
from ..chemistry import AGITATION, DEVELOPERS
from ..cli import _describe_development, _describe_exposure, _describe_print, _format_minutes
from ..development import DevelopSettings, develop
from ..exposure import CAMERA_FILTERS, ExposureSettings, expose
from ..filmfile import LatentImage, Negative
from ..images import load_image, save_image
from ..microscope import MicroscopeSettings
from ..microscope import render as render_microscope
from ..printing import (
    BW_GRADE_RANGE,
    CALLIER_Q,
    PAPER_TONES,
    PrintSettings,
    print_negative,
    view_negative,
)
from ..stocks import FORMATS, STOCKS, get_stock

log = logging.getLogger("filmproc")

STATIC = Path(__file__).parent / "static"
PAGES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
}
MAX_BODY = 300 * 1024 * 1024
# Every open page holds one request open (/api/alive), so the server knows when the last page
# has gone, even when the browser has stopped the page's timers in a background tab. It then
# waits this long before it stops, so that reloading a page, which closes the old page just
# before the new one connects, does not stop it.
LAST_PAGE_GRACE_S = 10.0
# How often the server writes to an open page's connection, which is how it notices that the
# page has closed.
PAGE_CHECK_S = 2.0
# When the server opened the browser itself but no page connects within this time, it stops:
# a binary started by a double-click has no terminal to stop it from.
FIRST_PAGE_TIMEOUT_S = 120.0
# Output file types: extension, bits per channel, MIME type.
OUTPUT_TYPES = {
    "jpg": (".jpg", 8, "image/jpeg"),
    "png": (".png", 8, "image/png"),
    "png16": (".png", 16, "image/png"),
    "tif": (".tif", 8, "image/tiff"),
}


def _optional(convert: Callable[[Any], Any]) -> Callable[[Any], Any]:
    return lambda v: None if v is None or v == "" else convert(v)


# How each setting sent by the page is converted. Unknown keys are ignored; the values are
# checked by the simulation itself, which raises ValueError or KeyError with a clear message.
FIELDS: dict[type, dict[str, Callable[[Any], Any]]] = {
    ExposureSettings: {
        "stock": str, "film_format": str, "ev": float, "ei": _optional(float),
        "camera_filter": _optional(str), "headroom": float, "input_contrast": float,
        "seed": _optional(int),
    },
    DevelopSettings: {
        "developer": _optional(str), "minutes": _optional(float), "temp_c": _optional(float),
        "agitation": str, "push": float,
    },
    PrintSettings: {
        "method": str, "timing": str, "brightness": float, "filter_y": float,
        "filter_m": float, "contrast": float, "grade": float, "enlarger": str,
        "paper_tone": str, "blur_um": float,
    },
}


def parse_settings(cls: type, data: Any) -> Any:
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError(f"settings must be an object, not {type(data).__name__}")
    values = {}
    for name, convert in FIELDS[cls].items():
        if name not in data:
            continue
        try:
            value = convert(data[name])
        except (TypeError, ValueError):
            raise ValueError(f"invalid value for {name}: {data[name]!r}") from None
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"invalid value for {name}: {data[name]!r}")
        values[name] = value
    return cls(**values)


def _size(value: Any) -> int | None:
    """A long-edge size in pixels; None, 0 or empty means the photo's own size."""
    if value in (None, "", 0):
        return None
    size = int(value)
    if not 64 <= size <= 20000:
        raise ValueError("size must be between 64 and 20000 pixels")
    return size


def _key(*settings: Any) -> tuple:
    return tuple(tuple(asdict(s).items()) for s in settings)


def _data_url(srgb: np.ndarray, fmt: str = "JPEG") -> str:
    img = Image.fromarray(np.round(np.clip(srgb, 0.0, 1.0) * 255.0).astype(np.uint8))
    buf = io.BytesIO()
    if fmt == "JPEG":
        img.save(buf, "JPEG", quality=90)
    else:
        img.save(buf, "PNG")
    return f"data:image/{fmt.lower()};base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"


def encode_image(srgb: np.ndarray, output: str) -> tuple[bytes, str, str]:
    """The picture as file bytes, with its extension and MIME type."""
    if output not in OUTPUT_TYPES:
        raise ValueError(f"unknown file type {output!r}; choose one of {', '.join(OUTPUT_TYPES)}")
    ext, bits, mime = OUTPUT_TYPES[output]
    # save_image writes files (including its own 16-bit PNG writer), so go through one.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"image{ext}"
        save_image(path, srgb, bits)
        return path.read_bytes(), ext, mime


def options() -> dict:
    """Everything the page needs to build its controls, straight from the simulation."""
    return {
        "version": __version__,
        "stocks": [
            {"key": s.key, "name": s.name, "kind": s.kind, "iso": s.iso, "summary": s.summary,
             "layers": [layer.name for layer in s.layers],
             "reference_developer": s.reference_developer}
            for s in STOCKS.values()
        ],
        "formats": [{"key": f.key, "name": f.name, "width_mm": f.width_mm,
                     "height_mm": f.height_mm} for f in FORMATS.values()],
        "developers": [{"key": d.key, "name": d.name, "kind": d.kind, "summary": d.summary,
                        "temp_ref": d.temp_ref} for d in DEVELOPERS.values()],
        "agitation": list(AGITATION),
        "filters": [{"key": k, "description": desc} for k, (desc, _) in CAMERA_FILTERS.items()],
        "paper_tones": list(PAPER_TONES),
        "enlargers": list(CALLIER_Q),
        "grades": [min(BW_GRADE_RANGE), max(BW_GRADE_RANGE)],
        "output_types": list(OUTPUT_TYPES),
        "defaults": {
            "exposure": asdict(ExposureSettings()),
            "development": asdict(DevelopSettings()),
            "print": asdict(PrintSettings()),
        },
        # A fixed seed per page, so the grain stays put while settings change.
        "seed": secrets.randbelow(2**31),
    }


class Superseded(Exception):
    """A newer preview was asked for while this one was waiting."""


@dataclass
class Batch:
    exposure: ExposureSettings
    development: DevelopSettings
    printing: PrintSettings
    width: int | None
    outputs: list[str]
    output_type: str
    buffer: io.BytesIO = field(default_factory=io.BytesIO)
    archive: zipfile.ZipFile | None = None
    count: int = 0
    names: set[str] = field(default_factory=set)


def _cached(cache: OrderedDict, key: Any, make: Callable[[], Any], keep: int = 2) -> Any:
    if key in cache:
        cache.move_to_end(key)
        return cache[key]
    value = make()
    cache[key] = value
    while len(cache) > keep:
        cache.popitem(last=False)
    return value


class Studio:
    """What the page works on: the opened photo, the cached films and running batches."""

    def __init__(self) -> None:
        # One simulation at a time: each one already uses all cores.
        self.lock = threading.Lock()
        self._generation = 0
        self._generation_lock = threading.Lock()
        self.photo: bytes | None = None
        self.name = "photo"
        self.size = (0, 0)
        self.sources: OrderedDict = OrderedDict()
        self.latents: OrderedDict = OrderedDict()
        self.negatives: OrderedDict = OrderedDict()
        self.batches: dict[str, Batch] = {}

    # -- the opened photo ---------------------------------------------------------------

    def open(self, raw: bytes, name: str, preview: int | None) -> dict:
        size = _image_size(raw)
        with self.lock:
            self.photo, self.size = raw, size
            self.name = Path(name).stem or "photo"
            self.sources.clear()
            self.latents.clear()
            self.negatives.clear()
            original = self.source(preview)
        return {"name": name, "width": size[0], "height": size[1],
                "original": _data_url(original)}

    def source(self, long_edge: int | None) -> np.ndarray:
        if self.photo is None:
            raise ValueError("open a photo first")
        if long_edge is not None and long_edge >= max(self.size):
            long_edge = None  # never enlarge the photo
        photo = self.photo
        return _cached(self.sources, long_edge,
                       lambda: load_image(io.BytesIO(photo), long_edge))

    def film(self, payload: dict, long_edge: int | None, generation: int | None = None
             ) -> tuple[LatentImage, Negative, ExposureSettings, DevelopSettings]:
        exp = parse_settings(ExposureSettings, payload.get("exposure"))
        dev = parse_settings(DevelopSettings, payload.get("development"))
        source = self.source(long_edge)
        key = (source.shape, _key(exp))
        latent = _cached(self.latents, key, lambda: expose(source, exp))
        self._check(generation)
        negative = _cached(self.negatives, key + _key(dev), lambda: develop(latent, dev))
        return latent, negative, exp, dev

    # -- previews -----------------------------------------------------------------------

    def _new_generation(self) -> int:
        with self._generation_lock:
            self._generation += 1
            return self._generation

    def _check(self, generation: int | None) -> None:
        if generation is not None and generation != self._generation:
            raise Superseded

    def preview(self, payload: dict) -> dict:
        generation = self._new_generation()
        with self.lock:
            self._check(generation)
            start = time.perf_counter()
            long_edge = _size(payload.get("preview", 1200))
            latent, negative, _, _ = self.film(payload, long_edge, generation)
            self._check(generation)
            settings = parse_settings(PrintSettings, payload.get("print"))
            info: dict = {}
            positive = print_negative(negative, settings, info)
            result = {
                "negative": _data_url(view_negative(negative)),
                "positive": _data_url(positive),
                "status": [_describe_exposure(latent), _describe_development(negative),
                           _describe_print(settings, info)],
                "plan": {key: negative.meta[key] for key in ("minutes", "temp_c", "push")},
                "seconds": round(time.perf_counter() - start, 2),
            }
            if payload.get("original"):
                result["original"] = _data_url(self.source(long_edge))
            return result

    def microscope(self, payload: dict) -> dict:
        m = payload.get("microscope") or {}
        settings = MicroscopeSettings(
            x=float(m.get("x", 0.5)), y=float(m.get("y", 0.5)),
            size_um=float(m.get("size_um", 40.0)),
            pixels=int(np.clip(int(m.get("pixels", 800)), 64, 2000)),
            stage=m.get("stage") or None, layer=str(m.get("layer", "all")),
            section=_optional(float)(m.get("section")))
        if not 1.0 <= settings.size_um <= 1000.0:
            raise ValueError("field of view must be between 1 and 1000 µm")
        with self.lock:
            _, negative, _, _ = self.film(payload, _size(payload.get("preview", 1200)))
            image, info = render_microscope(negative, settings)
        return {"image": _data_url(image, "PNG"),
                "info": {k: float(v) if isinstance(v, float) else int(v)
                         for k, v in info.items()}}

    # -- curves and export --------------------------------------------------------------

    @staticmethod
    def curves(payload: dict) -> dict:
        exp = parse_settings(ExposureSettings, payload.get("exposure"))
        dev = parse_settings(DevelopSettings, payload.get("development"))
        stock = get_stock(exp.stock)
        report = measure(stock.key, dev)
        return {
            "stops": report.stops.round(4).tolist(),
            "density": report.density.round(4).tolist(),
            "layers": report.layer_names,
            "fog": report.fog.round(3).tolist(),
            "speed_point": report.speed_point.round(2).tolist(),
            "gradient": report.gradient.round(2).tolist(),
            "granularity": report.granularity.round(1).tolist(),
            "title": f"{DEVELOPERS[report.developer].name}, "
                     f"{_format_minutes(report.minutes)} at {report.temp_c:g} °C",
            "push": round(report.push, 2),
        }

    def export(self, payload: dict) -> tuple[bytes, str, str]:
        what = payload.get("what", "positive")
        if what not in ("positive", "negative"):
            raise ValueError("what must be positive or negative")
        with self.lock:
            _, negative, _, _ = self.film(payload, _size(payload.get("width")))
            if what == "negative":
                image, suffix = view_negative(negative), "negative"
            else:
                settings = parse_settings(PrintSettings, payload.get("print"))
                image, suffix = print_negative(negative, settings), settings.method
            data, ext, mime = encode_image(image, str(payload.get("output_type", "jpg")))
        return data, f"{self.name}_{suffix}{ext}", mime

    # -- batches ------------------------------------------------------------------------

    def batch_start(self, payload: dict) -> dict:
        outputs = payload.get("outputs") or ["positive"]
        if not isinstance(outputs, list) or not set(outputs) <= {"positive", "negative"}:
            raise ValueError("outputs must be a list of positive and negative")
        output_type = str(payload.get("output_type", "jpg"))
        if output_type not in OUTPUT_TYPES:
            raise ValueError(f"unknown file type {output_type!r}")
        batch = Batch(
            parse_settings(ExposureSettings, payload.get("exposure")),
            parse_settings(DevelopSettings, payload.get("development")),
            parse_settings(PrintSettings, payload.get("print")),
            _size(payload.get("width")), list(dict.fromkeys(outputs)), output_type)
        get_stock(batch.exposure.stock)
        batch.archive = zipfile.ZipFile(batch.buffer, "w", zipfile.ZIP_STORED)
        token = secrets.token_hex(8)
        self.batches[token] = batch
        return {"id": token}

    def _batch(self, token: str) -> Batch:
        try:
            return self.batches[token]
        except KeyError:
            raise ValueError("unknown or finished batch") from None

    def batch_add(self, token: str, raw: bytes, name: str) -> dict:
        batch = self._batch(token)
        stem = Path(name).stem or "photo"
        unique, n = stem, 2
        while unique in batch.names:
            unique, n = f"{stem}_{n}", n + 1
        with self.lock:
            try:
                image = load_image(io.BytesIO(raw), batch.width)
            except OSError:
                raise ValueError(f"{name} is not an image filmproc can read") from None
            seed = None if batch.exposure.seed is None else batch.exposure.seed + batch.count
            exp = ExposureSettings(**{**asdict(batch.exposure), "seed": seed})
            latent = expose(image, exp)
            negative = develop(latent, batch.development)
            info: dict = {}
            for what in batch.outputs:
                if what == "negative":
                    picture, suffix = view_negative(negative), "negative"
                else:
                    picture = print_negative(negative, batch.printing, info)
                    suffix = batch.printing.method
                data, ext, _ = encode_image(picture, batch.output_type)
                batch.archive.writestr(f"{unique}_{suffix}{ext}", data)
        batch.names.add(unique)
        batch.count += 1
        return {"name": name, "files": len(batch.outputs),
                "status": _describe_development(negative)}

    def batch_finish(self, token: str) -> bytes:
        batch = self.batches.pop(token, None)
        if batch is None:
            raise ValueError("unknown or finished batch")
        batch.archive.close()
        return batch.buffer.getvalue()

    def batch_cancel(self, token: str) -> dict:
        self.batches.pop(token, None)
        return {"ok": True}


def _image_size(raw: bytes) -> tuple[int, int]:
    """Width and height of an encoded image after EXIF rotation, without decoding it."""
    try:
        with Image.open(io.BytesIO(raw)) as img:
            width, height = img.size
            orientation = img.getexif().get(0x0112, 1)
    except OSError:
        raise ValueError("this file is not an image filmproc can read") from None
    if orientation in (5, 6, 7, 8):
        width, height = height, width
    return width, height


class Handler(BaseHTTPRequestHandler):
    server: StudioServer
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        log.debug("gui: " + format, *args)

    # Other web pages open in the same browser can send requests to this server too. Only
    # requests that name this server as host and carry the token from its own page are served.
    def _allowed_host(self) -> bool:
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _has_token(self) -> bool:
        sent = self.headers.get("X-Filmproc-Token", "").encode("utf-8", "replace")
        return hmac.compare_digest(sent, self.server.token.encode("ascii"))

    def _send(self, status: int, body: bytes, content_type: str,
              headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict) -> None:
        self._send(status, json.dumps(data).encode("utf-8"), "application/json")

    def do_GET(self) -> None:
        if not self._allowed_host():
            return self._json(403, {"error": "forbidden"})
        page = PAGES.get(urlsplit(self.path).path)
        if page is None:
            return self._json(404, {"error": "not found"})
        body = (STATIC / page[0]).read_bytes()
        if page[0] == "index.html":
            body = body.replace(b"{{TOKEN}}", self.server.token.encode("ascii"))
        self._send(200, body, page[1])

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if not (self._allowed_host() and self._has_token()):
            self.close_connection = True
            return self._json(403, {"error": "forbidden"})
        if length > MAX_BODY:
            self.close_connection = True
            return self._json(413, {"error": "file too large"})
        body = self.rfile.read(length)
        url = urlsplit(self.path)
        try:
            self._route(url.path, parse_qs(url.query), body)
        except Superseded:
            # Not an error: the page has already asked for something newer. A normal answer
            # keeps the browser console free of failed requests.
            self._json(200, {"superseded": True})
        except (KeyError, ValueError, OSError) as exc:
            message = exc.args[0] if isinstance(exc, KeyError) and exc.args else str(exc)
            self._json(400, {"error": str(message)})
        except Exception as exc:  # keep the server running, and tell the page what happened
            log.exception("gui request %s failed", url.path)
            self._json(500, {"error": f"internal error: {exc}"})

    def _stay_connected(self) -> None:
        """Hold an open page's request until the page or the server goes away."""
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        self.server.page_opened()
        try:
            while not self.server.stopping.wait(PAGE_CHECK_S):
                self.wfile.write(b"\n")
        except OSError:
            pass  # the page has closed
        finally:
            self.server.page_closed()

    def _route(self, path: str, query: dict[str, list[str]], body: bytes) -> None:
        studio = self.server.studio
        name = unquote(self.headers.get("X-Filename", "photo"))
        if path == "/api/alive":
            return self._stay_connected()
        if path == "/api/quit":
            self._json(200, {"stopping": True})
            return self.server.stop()
        if path == "/api/options":
            return self._json(200, options())
        if path == "/api/open":
            preview = _size(query.get("preview", ["1200"])[0])
            return self._json(200, studio.open(body, name, preview))
        if path.startswith("/api/batch/"):
            parts = path.split("/")[3:]
            if parts == ["start"]:
                return self._json(200, studio.batch_start(_load_json(body)))
            if len(parts) == 2 and parts[1] == "add":
                return self._json(200, studio.batch_add(parts[0], body, name))
            if len(parts) == 2 and parts[1] == "finish":
                data = studio.batch_finish(parts[0])
                return self._send(200, data, "application/zip", {
                    "Content-Disposition": 'attachment; filename="filmproc-batch.zip"'})
            if len(parts) == 2 and parts[1] == "cancel":
                return self._json(200, studio.batch_cancel(parts[0]))
            return self._json(404, {"error": "not found"})
        payload = _load_json(body)
        if path == "/api/preview":
            return self._json(200, studio.preview(payload))
        if path == "/api/microscope":
            return self._json(200, studio.microscope(payload))
        if path == "/api/curves":
            return self._json(200, studio.curves(payload))
        if path == "/api/export":
            data, filename, mime = studio.export(payload)
            return self._send(200, data, mime, {
                "Content-Disposition": f'attachment; filename="{_ascii(filename)}"'})
        return self._json(404, {"error": "not found"})


def _load_json(body: bytes) -> dict:
    try:
        data = json.loads(body or b"{}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def _ascii(name: str) -> str:
    return "".join(c if c.isascii() and c.isprintable() and c not in '"\\' else "_"
                   for c in name)


class StudioServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int = 0) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.studio = Studio()
        self.token = secrets.token_urlsafe(24)
        self.stopping = threading.Event()
        self._pages = 0
        self._page_seen = False
        self._pages_lock = threading.Lock()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/"

    def stop(self) -> None:
        """Make serve_forever return. Works from any thread, including request handlers."""
        if not self.stopping.is_set():
            self.stopping.set()
            # shutdown() waits for serve_forever to finish, so it must not block this thread.
            threading.Thread(target=self.shutdown, daemon=True).start()

    def page_opened(self) -> None:
        with self._pages_lock:
            self._pages += 1
            self._page_seen = True

    def page_closed(self) -> None:
        with self._pages_lock:
            self._pages -= 1
            last = self._pages == 0
        if last:
            self._after(LAST_PAGE_GRACE_S, lambda: self._pages == 0)

    def stop_unless_visited(self, seconds: float) -> None:
        """Stop if no page has connected within the given time."""
        self._after(seconds, lambda: not self._page_seen)

    def _after(self, seconds: float, unused: Callable[[], bool]) -> None:
        def check() -> None:
            with self._pages_lock:
                stop = unused()
            if stop:
                self.stop()

        timer = threading.Timer(seconds, check)
        timer.daemon = True
        timer.start()


def serve(port: int = 0, open_browser: bool = True) -> None:
    """Run the GUI server until the page's Quit button, the last page closing, or Ctrl+C."""
    server = StudioServer(port)
    print(f"filmproc GUI running at {server.url}", flush=True)
    print("It stops when you click Quit or close its browser tab, or press Ctrl+C.", flush=True)
    if open_browser:
        server.stop_unless_visited(FIRST_PAGE_TIMEOUT_S)
        webbrowser.open(server.url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()  # end the line that shows ^C
    finally:
        server.stopping.set()  # ends the requests that open pages hold, so the pages notice
        server.server_close()
    print("Stopped.", flush=True)
