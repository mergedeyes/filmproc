# Process a photo

This guide turns a photo into a film negative and a print with one command.

The examples use `filmproc`. If you installed with `uv sync`, type `uv run filmproc` instead.

## Steps

1. Pick a photo, for example `photo.jpg`. Any JPEG, PNG or TIFF works.

2. Choose a film. List the films with:

   ```sh
   filmproc list
   ```

   The films starting with `color-` are colour negative films, the ones starting with `bw-` are
   black-and-white films.

3. Process the photo:

   ```sh
   filmproc process photo.jpg --stock bw-400 --width 3000
   ```

   `--width 3000` scales the photo so that its long edge is 3000 pixels. This is like scanning
   the film at that resolution: more pixels show the grain in more detail and take longer.
   Without `--width`, the photo keeps its size.

   filmproc tells you what it did:

   ```
   Exposed B&W 400 (classic) (35mm, 3000x2000 px, 12.0 µm per pixel) at EI 400
   Developed in D-76 type, stock for 6:45 at 20 °C, intermittent agitation
   Printed on grade 2 paper (neutral)
   Wrote photo_negative.jpg and photo_print.jpg
   ```

4. Open the two pictures next to `photo.jpg`:

   - `photo_negative.jpg` is the negative as it looks on a light table.
   - `photo_print.jpg` is the print.

![A black-and-white negative and its print](../images/earth-bw.jpg)

*The NASA photo (ISS064-E-29444, public domain) on `bw-400` with a red filter
(`--filter red`): negative (left) and print (right).*

## Changing the result

| You want | Add |
|---|---|
| Output in another folder | `-o out` |
| A colour film | `--stock color-400` (or `color-100`, `color-800-halation`) |
| A brighter or darker exposure | `--ev +1` or `--ev -1` (stops) |
| More grain | a smaller format, for example `--format half` or `--format 110` |
| Less grain | a bigger format, for example `--format 6x7` |
| A scan instead of a print | `--method scan` |
| The same grain every time | `--seed 1` (any number) |
| PNG files | `--ext .png` |
| 16-bit PNG files | `--bits 16` |
| To keep the film for later | `--keep-film` (see [Work step by step](step-by-step.md)) |

The film format matters because filmproc maps the whole photo onto one frame. On a small frame
each pixel covers less film and fewer grains, so the picture looks grainier.

## Tips

- filmproc meters the photo like a camera: an 18 % grey in the photo gets a normal exposure.
  A photo that is mostly dark or mostly bright still prints with the same exposure, as on real
  film. Use `--ev` to correct, or `--brightness` at printing time.
- Camera JPEGs already contain extra contrast, which filmproc removes before exposure. If your
  input is a linear image without a tone curve, add `--input-contrast 1`.

All options are listed in [Commands and options](../reference/commands.md#process).
