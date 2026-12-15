# Work step by step

`filmproc process` does everything at once. This guide runs the steps one by one instead. Then
you can develop the same exposed film in different ways, or make many prints from one
negative, without starting over.

Between the steps, the film is saved in two kinds of file:

- `.latent.npz`: exposed film that is not developed yet.
- `.neg.npz`: a developed negative.

## Steps

1. Expose the photo onto film:

   ```sh
   filmproc expose photo.jpg -o photo.latent.npz --stock bw-400 --width 3000
   ```

2. Develop the film. `--view` also saves a picture of the negative:

   ```sh
   filmproc develop photo.latent.npz -o photo.neg.npz --developer rodinal-1+50 --view photo_negative.jpg
   ```

3. Print the negative:

   ```sh
   filmproc print photo.neg.npz -o photo_print.jpg
   ```

4. Make more prints from the same negative, for example a harder one on warm-tone paper, and a
   scan:

   ```sh
   filmproc print photo.neg.npz -o photo_hard.jpg --grade 3 --paper-tone warm
   filmproc print photo.neg.npz -o photo_scan.jpg --method scan
   ```

Each print of the same negative has the same grain, because the grain is part of the negative.

## Developing the same film twice

You can develop one `.latent.npz` file as often as you like, for example once normally and
once with stand development:

```sh
filmproc develop photo.latent.npz -o normal.neg.npz
filmproc develop photo.latent.npz -o stand.neg.npz --developer rodinal-1+50 --agitation stand
```

The exposure is the same both times; only the development differs. The random seed for the
grain is stored in the exposed film, so developing the same file again with the same settings
gives exactly the same negative. To get different grain, expose again with another `--seed`.

## Other things you can do with the files

- `filmproc view photo.neg.npz -o light_table.jpg` shows a negative on a light table.
- `filmproc microscope photo.neg.npz -o grains.png` shows its grains; see
  [Look through the microscope](microscope.md).
- `filmproc process photo.jpg --keep-film` saves both files while it processes.

The file contents are described in [Film files](../reference/film-files.md).
