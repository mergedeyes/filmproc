# Print and scan

This guide shows how to control the positive picture made from a negative: its brightness,
contrast and colour. You need a developed negative (`.neg.npz`); see
[Work step by step](step-by-step.md). All options here also work with `filmproc process`.

## Print or scan

There are two ways to make a positive (`--method`):

- `print` (default): an optical print on photographic paper, as in a darkroom. The paper adds
  its own contrast and its own deep blacks.
- `scan`: a film scanner measures the negative, and the picture is inverted on the computer
  with a gentle tone curve instead of the paper's.

```sh
filmproc print photo.neg.npz -o photo_print.jpg
filmproc print photo.neg.npz -o photo_scan.jpg --method scan
```

![A colour negative of the test chart and its print](../images/chart-colour.jpg)

*The test chart on `color-400`: the negative with its orange mask (left) and the print (right).
The printer chose 44Y 41M filtration to print the grey card neutral.*

## Steps to adjust a print

1. Make a first print and look at the message. For colour film it shows the filtration that
   filmproc chose:

   ```
   Printed on colour paper with 44Y 41M filtration
   ```

2. Adjust the brightness in stops. Positive values give a lighter print:

   ```sh
   filmproc print photo.neg.npz -o lighter.jpg --brightness 0.5
   ```

3. Adjust the contrast.

   - Black-and-white: choose a paper grade from 0 (soft) to 5 (hard). Half grades like `2.5`
     work too. The default is 2.

     ```sh
     filmproc print photo.neg.npz -o hard.jpg --grade 4
     ```

   - Colour film or a scan: multiply the contrast with `--contrast`, for example `1.2`. It
     also works on black-and-white paper, on top of the grade.

4. Correct a colour cast (colour film only). Add filtration of the colour you want to remove,
   in CC units. Like most colour enlargers, filmproc only has yellow and magenta filters. For
   blue, green and cyan casts, take filtration away instead (negative values).

   | The print is too | Add |
   |---|---|
   | yellow | `--filter-y 5` |
   | blue | `--filter-y -5` |
   | magenta | `--filter-m 5` |
   | green | `--filter-m -5` |
   | red | `--filter-y 5 --filter-m 5` |
   | cyan | `--filter-y -5 --filter-m -5` |

   This is the darkroom rule: adding a filter removes its colour from the print. 5 CC is a
   small step, 20 CC a big one.

## How the exposure is chosen

With the default `--timing metered`, filmproc reads a grey card that was exposed and developed
on the same film. A normally exposed grey card prints as mid grey. If the picture itself was
over- or underexposed, the print shows it, as in a real darkroom.

With `--timing auto`, filmproc sets the exposure so that the average of the picture prints as
mid grey, like a lab machine. This helps with badly exposed pictures. It fails on pictures that
are mostly dark or mostly bright: a night sky turns grey, and snow turns grey too.

## Black-and-white paper

| Option | Choices | Effect |
|---|---|---|
| `--grade` | 0 to 5 | Paper contrast. |
| `--paper-tone` | `neutral`, `warm`, `cool` | Colour of the paper and its blacks. |
| `--enlarger` | `diffuser`, `condenser` | A condenser enlarger prints about 1.3 times as contrasty, with crisper grain. |

## Sharpness and file type

- `--blur` sets the blur of the enlarger lens or scanner, in µm on the film. The default 2.5
  is a good lens. Use `0` for no blur, or larger values for a softer look.
- `--bits 16` writes a 16-bit PNG for editing. The output name must end in `.png`.

All options are listed in [Commands and options](../reference/commands.md#print).
