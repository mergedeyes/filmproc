"""The exposed and the developed film as data, and how they are stored between steps.

Both are stored as .npz files: the per-layer image as float16 (plenty for log exposures and
densities) and a JSON block with everything the next step needs to know.
"""

from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

FILE_VERSION = 1


@dataclass
class LatentImage:
    """Exposed but undeveloped film: log10 relative exposure per layer, shape (layers, h, w).

    The random seed in meta fixes where the grains are, so developing the same latent image
    twice with the same settings gives the same negative.
    """

    log_exposure: np.ndarray
    meta: dict


@dataclass
class Negative:
    """Developed film: density per layer, shape (layers, h, w).

    Black-and-white film holds diffuse silver density. Colour film holds the amount of yellow,
    magenta and cyan dye, each as its density at the dye's absorption peak.
    """

    density: np.ndarray
    meta: dict


def save(path: str | Path, film: LatentImage | Negative) -> None:
    kind = "latent" if isinstance(film, LatentImage) else "negative"
    data = film.log_exposure if isinstance(film, LatentImage) else film.density
    meta = dict(film.meta, kind=kind, file_version=FILE_VERSION)
    with open(path, "wb") as fh:
        np.savez(fh, data=data.astype(np.float16), meta=np.array(json.dumps(meta)))


def load(path: str | Path) -> LatentImage | Negative:
    try:
        with np.load(path, allow_pickle=False) as npz:
            meta = json.loads(str(npz["meta"]))
            data = npz["data"].astype(np.float32)
    except (ValueError, KeyError, zipfile.BadZipFile):
        # np.load guesses the format from the content, so a photo or any other file ends up
        # here with a message about pickles or missing keys; say what is really wrong.
        raise ValueError(f"{path}: not a film file (expected a .npz file written by "
                         "filmproc expose, develop or process --keep-film)") from None
    version = meta.pop("file_version", None)
    if version != FILE_VERSION:
        raise ValueError(f"{path}: unsupported film file version {version}")
    kind = meta.pop("kind", None)
    if kind == "latent":
        return LatentImage(data, meta)
    if kind == "negative":
        return Negative(data, meta)
    raise ValueError(f"{path}: not a film file")
