# Film files

filmproc saves film between steps in two kinds of file:

| File | Written by | Read by | Contains |
|---|---|---|---|
| `.latent.npz` | `expose`, `process --keep-film` | `develop`, `microscope` | Exposed film that is not developed yet. |
| `.neg.npz` | `develop`, `process --keep-film` | `print`, `view`, `microscope` | A developed negative. |

The extension is only a convention: filmproc reads the kind of film from inside the file.

## Layout

Both are NumPy `.npz` archives with two entries:

| Entry | Type | Contents |
|---|---|---|
| `data` | float16 array, shape (layers, height, width) | One image per film layer: 1 layer for black-and-white film, 3 (blue, green, red) for colour film. |
| `meta` | string | A JSON object with the settings, listed below. |

You can read them in Python:

```python
import json
import numpy as np

with np.load("photo.neg.npz") as f:
    density = f["data"].astype(np.float32)
    meta = json.loads(str(f["meta"]))
print(meta["stock"], density.shape)
```

## What `data` holds

- **Exposed film:** the base-10 logarithm of the exposure of each layer. An 18 % grey that
  is exposed normally for the film's box speed has the value log10(0.18), about -0.74. A
  higher `--ei` or a negative `--ev` gives lower values. Values are cut off at -7.
- **Negative, black-and-white:** the silver density of each pixel, including fog but without
  the film base.
- **Negative, colour:** the amount of yellow, magenta and cyan dye (from the blue, green and red
  layers), each given as its density at the dye's strongest absorption. The orange mask and the
  film base are not included; they are added when the negative is viewed or printed.

## Keys in `meta`

Both kinds of file:

| Key | Type | Meaning |
|---|---|---|
| `kind` | string | `latent` or `negative`. |
| `file_version` | number | Version of this layout, currently 1. Other versions are refused. |
| `program_version` | string | Version of filmproc that exposed the film. |
| `stock` | string | Film stock key. |
| `film_format` | string | Format key. |
| `pitch_um` | number | Size of one pixel on the film, in µm. |
| `width`, `height` | number | Size of the image in pixels. |
| `ev` | number | Exposure compensation in stops. |
| `ei` | number | Exposure index the film was rated at. |
| `camera_filter` | string or null | Camera filter key, or null for none. |
| `headroom` | number | Highlight headroom in stops. |
| `input_contrast` | number | Contrast that was removed from the input photo. |
| `seed` | number | Random seed for the grain. |

Negatives also have:

| Key | Type | Meaning |
|---|---|---|
| `developer` | string | Developer key. |
| `minutes` | number | Development time in minutes. |
| `temp_c` | number | Developer temperature in °C. |
| `agitation` | string | Agitation key. |
| `push` | number | Push (positive) or pull (negative) in stops, worked out from the time. |
| `grain_seed` | number | Seed that was used for the grain. |
| `card_stops` | list of numbers | Exposures of the grey cards developed with the film, in stops from the metered exposure: -1, 0 and +1. |
| `card_density` | list of lists | Density of each grey card, per layer. Printing uses them to set exposure and filtration. |
| `dmin` | list of numbers | Density of unexposed film (fog), per layer. |
