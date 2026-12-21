"""Physically based analog film simulation."""

import os

# The big matrix products run inside filmproc's own worker threads, one per core. OpenBLAS
# would start a thread per core for each of them as well, and its idle threads keep spinning,
# which made colour previews about 12 % slower. It reads this only when NumPy is first
# imported, so it is set here, before any module imports NumPy; a value set by the user wins.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

__version__ = "0.1.0"
