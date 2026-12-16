# Look through the microscope

The `microscope` command shows a tiny patch of film, 40 µm wide by default, with every grain
drawn one by one. It works on exposed film (`.latent.npz`) and on developed negatives
(`.neg.npz`).

You need a film file. Make one with `--keep-film`:

```sh
filmproc process photo.jpg --stock bw-400 --width 3000 --keep-film
```

This saves `photo.latent.npz` and `photo.neg.npz` next to the photo.

The graphical interface has the same view in its Microscope tab, without any files; see
[Use the graphical interface](gui.md#microscope).

## Steps

1. Pick a spot. `--x` and `--y` give the position in the frame, from 0 to 1: `--x 0` is the left
   edge, `--y 0` the top. Mid-tones show the most going on.

2. Look at the crystals before development:

   ```sh
   filmproc microscope photo.neg.npz -o latent.png --x 0.62 --y 0.75 --stage latent
   ```

   filmproc reports what it drew, for example:

   ```
   3,706 grains in a 40 µm field at (1488, 1012) px, 613 of them with a latent image (section 0.168 of the emulsion thickness)
   ```

3. Look at the same spot during development, and after fixing:

   ```sh
   filmproc microscope photo.neg.npz -o developed.png --x 0.62 --y 0.75 --stage developed
   filmproc microscope photo.neg.npz -o fixed.png --x 0.62 --y 0.75
   ```

![Grains of bw-400 before development, after development and after fixing](../images/microscope-bw.jpg)

*The same 40 µm of `bw-400` at three stages. Left: silver halide crystals; a dot marks a
crystal with a latent image. Middle: developed grains have become black clumps of silver.
Right: the fixer has removed the undeveloped crystals.*

## The three stages

| `--stage` | What you see |
|---|---|
| `latent` | The crystals before development. Cubic grains look like squares, tabular grains like flat hexagons. A dot marks each crystal with a latent image. (The real latent image is a few silver atoms, far too small to see.) |
| `developed` | Developed grains have turned into clumps of silver. The undeveloped crystals are still there. |
| `fixed` | The finished negative. Black-and-white film shows only the silver. Colour film has been bleached too, so only the dye clouds are left. |

Without `--stage`, you get `fixed` for a negative and `latent` for exposed film. For exposed
film that is not developed yet, `developed` and `fixed` show what the film's normal
development would do.

## Section thickness

The emulsion is several grains thick. Looking through all of it, the grains hide each other.
So by default filmproc shows a thin slice, like a slice cut for a real microscope. The slice is
just thick enough to fill the view about once with crystals. The message tells you the
fraction of the emulsion it used.

- `--section 1` shows the whole thickness. A dense negative then looks almost black.
- `--section 0.05` shows a thinner slice than the default.

The finished colour negative (`fixed`) is the exception: its dye clouds are transparent and
blend into each other, so filmproc shows the whole thickness by default.

![Colour film: developed grains, the finished dye image and only the magenta layer](../images/microscope-colour.jpg)

*`color-400`. Left: developed silver among undeveloped crystals, seen through the orange
coloured couplers. Middle: the finished negative, dye clouds of all three layers. Right: only
the green-sensitive layer and its magenta dye (`--layer green`).*

## More options

| Option | Effect |
|---|---|
| `--size 20` | A smaller field of view, so you zoom in. |
| `--pixels 1600` | A bigger output picture. |
| `--layer green` | Only one layer: `blue`, `green` or `red` for colour film, `pan` or `ortho` for black-and-white film. |

All options are listed in [Commands and options](../reference/commands.md#microscope).
