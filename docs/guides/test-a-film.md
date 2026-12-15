# Test a film

This guide compares films with the built-in test chart and with measured curves. Use it to
choose a film, or to see what a developer or push does.

## Steps

1. Create the test chart:

   ```sh
   filmproc chart -o chart.png
   ```

   The chart is 3000 × 2000 pixels (change it with `--width`). It contains:

   - a grey wedge across the top, in half-stop steps from 7.5 stops below mid grey up to white;
   - 24 colour patches, similar to a colour checker;
   - a smooth gradient from black to white, to judge tones and grain;
   - black-and-white bars that get finer, to judge sharpness;
   - a dark area with a bright lamp, a thin bright line and a grey box, to show halation.

2. Run the chart through the films you want to compare. Use the same `--seed` so that only the
   film changes:

   ```sh
   filmproc process chart.png -o bw100 --stock bw-100 --seed 1
   filmproc process chart.png -o bw400 --stock bw-400 --seed 1
   filmproc process chart.png -o bw3200 --stock bw-3200 --seed 1
   ```

3. Open the prints and compare them at 100 % zoom.

![The resolution bars printed from bw-100, bw-400 and bw-3200](../images/grain-bw.jpg)

*Part of the chart at 100 %, printed from `bw-100`, `bw-400` and `bw-3200` (left to right).
The grain grows with the film speed, best seen in the grey around the bars.*

![The lamp on color-400 and on color-800-halation](../images/halation.jpg)

*The lamp and the thin line on `color-400` (left) and on `color-800-halation` (right). Without
an anti-halation layer, light reflected from the film base makes a red glow.*

## Measure a film

`filmproc curves` measures a film without any picture. It prints its fog, speed, contrast and
grain, and can plot its characteristic curves:

```sh
filmproc curves bw-400 -o bw-400.png
```

```
B&W 400 (classic), D-76 type, stock, 6:45 at 20 °C
layer       fog  speed point  gradient  granularity
pan        0.09     -3.34 st      0.66         12.8
```

| Column | Meaning |
|---|---|
| fog | Density of unexposed film, without the film base. |
| speed point | Where the density first rises clearly above fog (0.10 for black-and-white, 0.15 for colour film), in stops below a metered mid grey. Further below means more shadow speed. |
| gradient | Average steepness from mid grey to 3 stops over. |
| granularity | How grainy the film is: the RMS variation of density times 1000, through a 48 µm circle at density 1 above fog. |

Colour films get one line per layer. All development options work here too, so you can see
the effect of a developer, a push or a temperature:

```sh
filmproc curves bw-400 --developer rodinal-1+25
filmproc curves bw-400 --push 2 -o pushed.png
```

## Tips

- For exact steps on the grey wedge, add `--input-contrast 1 --headroom 0`. By default
  filmproc treats the chart like a camera photo: it removes some contrast and brightens the
  near-white patches.
- The measured values of every film are listed in
  [Films, developers and paper](../reference/materials.md#film-stocks).
