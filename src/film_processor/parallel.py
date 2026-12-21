"""Spreading per-pixel work over all cores.

NumPy releases the GIL while it computes, so plain threads run in parallel. A calculation that
treats every pixel on its own gives exactly the same numbers when it is done in blocks.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import numpy as np

# Below this many values, handing the work to threads costs more than it saves.
MIN_VALUES = 200_000


def per_pixel(fn: Callable[..., np.ndarray], *arrays: np.ndarray, axis: int = 0
              ) -> np.ndarray:
    """fn(*arrays), computed in blocks along axis on all cores.

    fn must treat every pixel on its own and return an array shaped like the first array.
    All arrays are cut into the same blocks along axis; values that are the same for every
    pixel belong in fn itself. Small arrays are done in one piece.
    """
    first = arrays[0]
    if first.size < MIN_VALUES or not -first.ndim <= axis < first.ndim:
        return fn(*arrays)
    lead = (slice(None),) * (axis % first.ndim)
    n = first.shape[axis]
    parts = min(os.cpu_count() or 1, n)
    per = -(-n // parts)

    def block(start: int) -> np.ndarray:
        rows = (*lead, slice(start, start + per))
        return fn(*(a[rows] for a in arrays))

    with ThreadPoolExecutor(max_workers=parts) as pool:
        return np.concatenate(list(pool.map(block, range(0, n, per))), axis=axis)
