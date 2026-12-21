"""Reading and writing images, and the sRGB transfer curve."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import BinaryIO

import numpy as np
from PIL import Image, ImageOps

from .parallel import per_pixel


def _decode(v: np.ndarray) -> np.ndarray:
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4).astype(np.float32)


def _encode(v: np.ndarray) -> np.ndarray:
    v = np.clip(v, 0.0, None)
    out = np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(v, 1.0 / 2.4) - 0.055)
    return np.clip(out, 0.0, 1.0).astype(np.float32)


def srgb_to_linear(v: np.ndarray) -> np.ndarray:
    return per_pixel(_decode, np.asarray(v, dtype=np.float32))


def linear_to_srgb(v: np.ndarray) -> np.ndarray:
    return per_pixel(_encode, np.asarray(v, dtype=np.float32))


def load_image(path: str | Path | BinaryIO, long_edge: int | None = None) -> np.ndarray:
    """Load an image (a path or an open file) as sRGB-encoded float32 RGB in [0, 1].

    It is optionally resized to long_edge pixels. Resizing happens in linear light so that
    bright details keep their energy.
    """
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("I;16", "I;16B", "I;16L", "I"):
            grey = np.asarray(img, dtype=np.float32) / 65535.0
            rgb = np.repeat(grey[..., None], 3, axis=2)
        else:
            rgb = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    if long_edge is not None and long_edge != max(rgb.shape[:2]):
        h, w = rgb.shape[:2]
        factor = long_edge / max(h, w)
        size = (max(1, round(w * factor)), max(1, round(h * factor)))
        linear = srgb_to_linear(rgb)
        channels = [
            np.asarray(
                Image.fromarray(np.ascontiguousarray(linear[..., c])).resize(size, Image.LANCZOS)
            )
            for c in range(3)
        ]
        rgb = linear_to_srgb(np.clip(np.stack(channels, axis=2), 0.0, None))
    return np.ascontiguousarray(rgb, dtype=np.float32)


def save_image(path: str | Path, srgb: np.ndarray, bits: int = 8) -> None:
    """Save sRGB-encoded float data in [0, 1]. 16-bit output is written as PNG."""
    path = Path(path)
    data = np.clip(np.asarray(srgb, dtype=np.float32), 0.0, 1.0)
    if bits == 16:
        if path.suffix.lower() != ".png":
            raise ValueError("16-bit output needs a .png file name")
        _write_png16(path, np.round(data * 65535.0).astype(np.uint16))
        return
    if bits != 8:
        raise ValueError("bits must be 8 or 16")
    img = Image.fromarray(np.round(data * 255.0).astype(np.uint8))
    kwargs = {"quality": 95} if path.suffix.lower() in (".jpg", ".jpeg") else {}
    img.save(path, **kwargs)


def _write_png16(path: Path, data: np.ndarray) -> None:
    # Pillow cannot write 16-bit RGB PNGs, and PNG is simple enough to write directly.
    height, width = data.shape[:2]
    channels = 1 if data.ndim == 2 else data.shape[2]
    colour_type = {1: 0, 3: 2}[channels]
    rows = np.zeros((height, 1 + width * channels * 2), dtype=np.uint8)
    rows[:, 1:] = data.astype(">u2").reshape(height, -1).view(np.uint8)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 16, colour_type, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
           + chunk(b"sRGB", b"\x00")
           + chunk(b"IDAT", zlib.compress(rows.tobytes(), 6)) + chunk(b"IEND", b""))
    path.write_bytes(png)
