# Commands and options

```
filmproc [-h] [--version] [-v] COMMAND ...
```

| Command | What it does |
|---|---|
| [`process`](#process) | Expose, develop and print a photo in one go. |
| [`expose`](#expose) | Expose a photo onto film and save the latent image. |
| [`develop`](#develop) | Develop a latent image into a negative. |
| [`print`](#print) | Print or scan a negative. |
| [`view`](#view) | Show a negative as seen on a light table. |
| [`microscope`](#microscope) | Show the grains of a small patch of film. |
| [`curves`](#curves) | Measure a film stock and plot its characteristic curves. |
| [`chart`](#chart) | Create a test chart. |
| [`list`](#list) | List film stocks, developers, formats, filters and development times. |
| [`gui`](#gui) | Open the graphical interface in the web browser. |

## General options

These go before the command, for example `filmproc -v process photo.jpg`.

| Option | Effect |
|---|---|
| `-h`, `--help` | Show help. Also works after a command: `filmproc process --help`. |
| `--version` | Show the version and stop. |
| `-v`, `--verbose` | Show progress details and the total time. |

## Exit status

| Status | Meaning |
|---|---|
| 0 | Success. |
| 1 | An error, shown as `filmproc: error: ...`, for example a missing file or a colour developer for black-and-white film. |
| 2 | Wrong command-line arguments, for example an unknown film stock. |

## process

```
filmproc process INPUT [-o DIR] [--ext {.jpg,.png,.tif}] [--keep-film]
                 [exposure options] [development options] [printing options]
```

Exposes the photo `INPUT`, develops it and prints it. Writes `NAME_negative.EXT` (the negative
on a light table) and `NAME_print.EXT` or `NAME_scan.EXT`, where `NAME` is the input file name
without its extension.

| Option | Default | Effect |
|---|---|---|
| `INPUT` | | The photo: JPEG, PNG, TIFF or any format Pillow reads. 16-bit greyscale PNGs are read at full depth. |
| `-o DIR`, `--output DIR` | next to the input | Folder for the output files. It is created if needed. |
| `--ext EXT` | `.jpg` | File type of the output pictures: `.jpg`, `.png` or `.tif`. With `--bits 16` the output is always `.png`. |
| `--keep-film` | off | Also save the film as `NAME.latent.npz` and `NAME.neg.npz`. |

It also takes all [exposure](#exposure-options), [development](#development-options) and
[printing](#printing-options) options.

## expose

```
filmproc expose INPUT -o FILE.latent.npz [exposure options]
```

| Option | Default | Effect |
|---|---|---|
| `INPUT` | | The photo. |
| `-o FILE`, `--output FILE` | required | Where to save the exposed film. |

It also takes all [exposure options](#exposure-options).

## develop

```
filmproc develop FILE.latent.npz -o FILE.neg.npz [--view IMAGE] [development options]
```

| Option | Default | Effect |
|---|---|---|
| `FILE.latent.npz` | | Exposed film from `expose` or `process --keep-film`. |
| `-o FILE`, `--output FILE` | required | Where to save the negative. |
| `--view IMAGE` | none | Also save the negative as seen on a light table. |

It also takes all [development options](#development-options). The grain comes from the seed
stored in the exposed film, so developing the same file twice with the same settings gives
the same negative.

## print

```
filmproc print FILE.neg.npz -o IMAGE [printing options]
```

| Option | Default | Effect |
|---|---|---|
| `FILE.neg.npz` | | A developed negative. |
| `-o IMAGE`, `--output IMAGE` | required | The output picture. The file type follows the name: `.jpg`, `.png`, `.tif`. |

It also takes all [printing options](#printing-options).

## view

```
filmproc view FILE.neg.npz -o IMAGE
```

Saves the negative as it looks on a light table with 5000 K light.

| Option | Default | Effect |
|---|---|---|
| `FILE.neg.npz` | | A developed negative. |
| `-o IMAGE`, `--output IMAGE` | required | The output picture. |

## microscope

```
filmproc microscope FILE.npz -o IMAGE [--x X] [--y Y] [--size UM] [--pixels N]
                    [--stage STAGE] [--layer LAYER] [--section FRACTION]
```

Draws a small patch of film with every grain placed one by one. See
[Look through the microscope](../guides/microscope.md).

| Option | Default | Effect |
|---|---|---|
| `FILE.npz` | | Exposed film (`.latent.npz`) or a negative (`.neg.npz`). |
| `-o IMAGE`, `--output IMAGE` | required | The output picture. |
| `--x X` | `0.5` | Horizontal position in the frame, from 0 (left) to 1 (right). |
| `--y Y` | `0.5` | Vertical position in the frame, from 0 (top) to 1 (bottom). |
| `--size UM` | `40` | Width of the field of view in µm. |
| `--pixels N` | `800` | Width and height of the output picture in pixels. |
| `--stage STAGE` | `fixed` for a negative, `latent` for exposed film | `latent`: crystals before development. `developed`: silver next to the undeveloped crystals. `fixed`: the finished negative. |
| `--layer LAYER` | `all` | Show one layer only: `blue`, `green` or `red` for colour film, `pan` or `ortho` for black-and-white film, or `all`. |
| `--section FRACTION` | automatic | Fraction of the emulsion thickness to show, more than 0 and at most 1. By default, a slice thin enough to see single grains; for the dye clouds of a finished colour negative, the whole thickness. |

## curves

```
filmproc curves STOCK [-o IMAGE] [development options]
```

Prints the fog, speed point, gradient and granularity of each layer, for the given
development. See [Test a film](../guides/test-a-film.md#measure-a-film) for what the columns
mean.

| Option | Default | Effect |
|---|---|---|
| `STOCK` | | A film stock, see [film stocks](materials.md#film-stocks). |
| `-o IMAGE`, `--output IMAGE` | none | Also save a plot of the characteristic curves. |

It also takes all [development options](#development-options).

## chart

```
filmproc chart -o IMAGE [--width PX]
```

Creates a 3:2 test chart with a grey wedge, colour patches, a gradient, resolution bars and a
lamp. See [Test a film](../guides/test-a-film.md).

| Option | Default | Effect |
|---|---|---|
| `-o IMAGE`, `--output IMAGE` | required | The output picture. |
| `--width PX` | `3000` | Width in pixels. The height is two thirds of it. |

## list

```
filmproc list
```

Lists the film stocks, developers, formats and camera filters, and the recommended development
time for every combination of film and developer.

## gui

```
filmproc gui [--port PORT] [--no-browser]
```

Starts a local server for the graphical interface and opens it in the web browser. The server
only accepts connections from this computer. It stops when you click **Quit** in the
interface, about 15 seconds after the last browser tab with the interface closes, or when you
press Ctrl+C. If it opened the browser itself and no page connects within 2 minutes, it stops
as well. See [Use the graphical interface](../guides/gui.md).

The [single binary](../guides/build-a-binary.md) runs `gui` when it is started without a
command, for example by a double-click. With a command, it works like `filmproc`.

| Option | Default | Effect |
|---|---|---|
| `--port PORT` | any free port | Port to listen on. |
| `--no-browser` | off | Don't open the browser; only print the address. |

## Exposure options

Used by `process` and `expose`.

| Option | Default | Effect |
|---|---|---|
| `--stock STOCK` | `color-400` | The film. See [film stocks](materials.md#film-stocks). |
| `--format FORMAT` | `35mm` | The film format. The photo's long edge fills the frame's long side, so smaller formats show more grain. See [formats](materials.md#formats). |
| `--width PX` | the photo's size | Resize the photo so that its long edge has `PX` pixels. This is the scan resolution: more pixels show finer grain detail and take longer. |
| `--ev EV` | `0` | Exposure compensation in stops, for example `-1` or `+2`. |
| `--ei ISO` | the box speed | Rate the film at this exposure index. Combine with `--push` to push-process. |
| `--filter FILTER` | none | A coloured filter on the lens: `yellow`, `orange`, `red` or `green`. Meant for black-and-white film. The exposure is corrected for the filter, as by a meter reading through it. See [camera filters](materials.md#camera-filters). |
| `--headroom STOPS` | `1.5` | How many stops brighter than white the brightest pixels are taken to be. Photos clip at white, film does not; this lets lamps and the sun glow and halate. `0` turns it off. |
| `--input-contrast X` | `1.3` | Contrast already in the photo, undone before exposure. Camera JPEGs carry about 1.3. Use `1` for scene-linear input. |
| `--seed SEED` | random | Random seed for the grain. The same seed and settings give the same grain. |

## Development options

Used by `process`, `develop` and `curves`.

| Option | Default | Effect |
|---|---|---|
| `--developer DEV` | `d76` for black-and-white, `c41` for colour | The developer. See [developers](materials.md#developers). |
| `--time MIN` | the recommended time | Development time, as minutes (`6.5`) or minutes and seconds (`6:30`). |
| `--temp C` | 20, or 37.8 for `c41` | Developer temperature in °C. Without `--time`, the time is adjusted to match. |
| `--agitation MODE` | `intermittent` | How the tank is agitated: `continuous`, `intermittent`, `minimal` or `stand`. See [agitation](materials.md#agitation). |
| `--push STOPS` | `0` | Push (positive) or pull (negative) in stops. Each stop of push develops 1.33 times longer. Ignored when `--time` is given. |

## Printing options

Used by `process` and `print`.

| Option | Default | Effect |
|---|---|---|
| `--method METHOD` | `print` | `print`: optical print on paper. `scan`: scan and invert. |
| `--timing TIMING` | `metered` | `metered`: set the print exposure from a grey card on the same film. `auto`: from the picture's average, like a lab machine. |
| `--brightness STOPS` | `0` | Make the print lighter (positive) or darker (negative). |
| `--filter-y CC` | `0` | Extra yellow filtration, on top of what the printer chose. Adding yellow removes yellow from the print. Colour prints only. |
| `--filter-m CC` | `0` | Extra magenta filtration. Adding magenta removes magenta from the print. Colour prints only. |
| `--contrast X` | `1.0` | Multiply the paper or scan contrast. |
| `--grade GRADE` | `2` | Black-and-white paper grade, from 0 (soft) to 5 (hard). Fractions such as `2.5` work. |
| `--enlarger TYPE` | `diffuser` | Black-and-white enlarger light: `diffuser` or `condenser`. A condenser gives more contrast and crisper grain. |
| `--paper-tone TONE` | `neutral` | Black-and-white paper tone: `neutral`, `warm` or `cool`. |
| `--blur UM` | `2.5` | Blur of the enlarger lens or scanner, in µm on the film. `0` turns it off. |
| `--bits {8,16}` | `8` | Bits per channel of the output pictures. 16 needs a `.png` file. |
