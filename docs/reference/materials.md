# Films, developers and paper

`filmproc list` prints the same keys. The film stocks are generic: each is modelled *in the
spirit of* a well-known film, not as a copy of it.

## Film stocks

Use the key with `--stock`, or as the first argument of `curves`.

| Key | Type | ISO | Layers | Character |
|---|---|---|---|---|
| `color-100` | colour negative | 100 | blue, green, red | Fine grain, punchy contrast and saturated colour, in the spirit of Kodak Ektar 100. |
| `color-400` | colour negative | 400 | blue, green, red | Low contrast, wide latitude, soft skin tones and moderate grain, in the spirit of Kodak Portra 400. |
| `color-800-halation` | colour negative | 800 | blue, green, red | Fast, visible grain, no anti-halation layer: red-orange glows around bright lights. In the spirit of CineStill 800T, but simulated as a daylight film. |
| `bw-100` | black-and-white | 100 | pan | Very fine grain from flat tabular crystals, crisp detail, in the spirit of Kodak T-Max 100. |
| `bw-400` | black-and-white | 400 | pan | Classic cubic grain: gritty, forgiving, contrasty when pushed, in the spirit of Kodak Tri-X and Ilford HP5 Plus. |
| `bw-3200` | black-and-white | 3200 | pan | For low light: large tabular grains, raised fog and strong grain, in the spirit of Ilford Delta 3200. |
| `bw-ortho-80` | black-and-white | 80 | ortho | Orthochromatic, blind to red light: lips and red objects go dark, skies go pale, in the spirit of Ilford Ortho Plus. |

*pan* (panchromatic) layers see all colours, *ortho* (orthochromatic) layers see blue and
green only.

### Measured values

What `filmproc curves` measures for each film at its recommended development. For colour films
the table shows the green layer.

| Key | Developer and time | Fog | Speed point | Gradient | Granularity |
|---|---|---|---|---|---|
| `color-100` | c41, 3:15 at 37.8 °C | 0.10 | -3.00 stops | 0.62 | 6.4 |
| `color-400` | c41, 3:15 at 37.8 °C | 0.12 | -3.00 stops | 0.58 | 11.1 |
| `color-800-halation` | c41, 3:15 at 37.8 °C | 0.14 | -3.08 stops | 0.58 | 13.4 |
| `bw-100` | d76, 7:05 at 20 °C | 0.06 | -3.34 stops | 0.66 | 6.1 |
| `bw-400` | d76, 6:45 at 20 °C | 0.09 | -3.34 stops | 0.66 | 12.8 |
| `bw-3200` | d76, 9:27 at 20 °C | 0.16 | -3.34 stops | 0.61 | 17.2 |
| `bw-ortho-80` | d76, 6:05 at 20 °C | 0.05 | -3.34 stops | 0.75 | 7.0 |

The columns are explained in [Test a film](../guides/test-a-film.md#measure-a-film).

## Developers

Use the key with `--developer`. The time is the recommended time for a typical film at the
temperature shown. Each film adjusts it: `filmproc list` prints the time for every combination.

| Key | Name | For | Time | Character |
|---|---|---|---|---|
| `d76` | D-76 type, stock | black-and-white | 6:45 at 20 °C | Classic fine-grain developer: full speed, smooth grain, normal sharpness. |
| `d76-1+1` | D-76 type, diluted 1+1 | black-and-white | 9:45 at 20 °C | A little sharper and grainier than stock. |
| `rodinal-1+25` | Rodinal type, 1+25 | black-and-white | 7:00 at 20 °C | Does not dissolve silver: crisp, well-defined grain, high sharpness. |
| `rodinal-1+50` | Rodinal type, 1+50 | black-and-white | 13:00 at 20 °C | Dilute and quickly used up: strong edge effects, dense highlights held back. |
| `hc110-b` | HC-110 type, dilution B | black-and-white | 7:30 at 20 °C | Versatile: medium grain, good sharpness, clean fog. |
| `xtol` | XTOL type, stock | black-and-white | 6:15 at 20 °C | Fine grain with a little more shadow speed. |
| `c41` | C-41 colour negative process | colour | 3:15 at 37.8 °C | The standard colour negative process. |

A colour film needs `c41`, and a black-and-white film needs one of the others; any other
combination is an error.

**Temperature.** Development speeds up by about 9 % per °C (10 % for `c41`). Without `--time`,
filmproc changes the time to match: for example D-76 at 24 °C takes 4:43 instead of 6:45.

## Agitation

Use the key with `--agitation`.

| Key | Meaning | Edge effects |
|---|---|---|
| `continuous` | The tank is moved all the time, like a rotary processor. | weakest |
| `intermittent` | A few inversions every minute. The usual method. | normal |
| `minimal` | A few inversions every few minutes. | stronger |
| `stand` | No agitation after the start. | strongest, and dense areas develop less |

Edge effects are strongest with stand development in a dilute developer such as
`rodinal-1+50`.

## Formats

Use the key with `--format`. The photo's long edge fills the long side of the frame. The same
number of pixels on a smaller frame shows more grain.

| Key | Format | Frame size |
|---|---|---|
| `super8` | Super 8 cine frame | 5.79 × 4.01 mm |
| `16mm` | 16 mm cine frame | 10.26 × 7.49 mm |
| `110` | 110 cartridge | 17 × 13 mm |
| `half` | 35 mm half frame | 24 × 18 mm |
| `35mm` | 35 mm full frame | 36 × 24 mm |
| `645` | 120 roll film, 6×4.5 | 56 × 41.5 mm |
| `6x6` | 120 roll film, 6×6 | 56 × 56 mm |
| `6x7` | 120 roll film, 6×7 | 70 × 56 mm |
| `6x9` | 120 roll film, 6×9 | 84 × 56 mm |
| `4x5` | 4×5 inch sheet film | 121 × 97 mm |

## Camera filters

Use the key with `--filter`. They are meant for black-and-white film, where they change how
colours turn into greys.

| Key | Effect |
|---|---|
| `yellow` | Darker blue sky, natural tones. |
| `orange` | Dramatic sky, smoother skin. |
| `red` | Near-black blue sky, strong contrast. |
| `green` | Lighter foliage, darker skin and reds. |

The exposure is corrected for the filter, as if the light meter read through it. Grey stays
the same grey.

## Paper

These options only apply to black-and-white prints, except where noted.

### Paper grades

`--grade` sets the contrast of black-and-white paper. Fractions such as `2.5` work, like a
variable-contrast paper. The *exposure range* is how many log units of exposure the paper needs
to go from paper white to near black: a smaller range means harder paper.

| Grade | Contrast | Exposure range |
|---|---|---|
| 0 | very soft | 1.55 |
| 1 | soft | 1.30 |
| 2 | normal | 1.10 |
| 3 | hard | 0.90 |
| 4 | very hard | 0.72 |
| 5 | extra hard | 0.57 |

### Enlargers

| Key | Effect |
|---|---|
| `diffuser` | Diffuse light. Prints the negative's density as it is. |
| `condenser` | Focused light. Silver grains scatter part of it out of the beam (the Callier effect), so the negative prints about 1.3 times as contrasty, with crisper grain. |

### Paper tones

| Key | Paper and image colour |
|---|---|
| `neutral` | Neutral white paper, neutral black. |
| `warm` | Slightly cream paper, brown-black image. |
| `cool` | Slightly blue-white paper, blue-black image. |

### Colour paper

Colour prints have no grade. Use `--contrast` to change the contrast, and `--filter-y` and
`--filter-m` to change the colour; see [Print and scan](../guides/print-and-scan.md).
