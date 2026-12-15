# Push and pull film

*Pushing* means you rate a film faster than its box speed, so it gets less light, and then
develop it longer to make up for it. Photographers do this in low light. *Pulling* is the
opposite: rate it slower and develop it shorter, for lower contrast.

In filmproc, `--ei` sets the speed you rate the film at, and `--push` sets the development.

## Steps

1. Work out the number of stops. Every doubling of the speed is one stop. For an ISO 400 film:

   | Rated at (`--ei`) | Push (`--push`) |
   |---|---|
   | 200 | -1 (pull) |
   | 400 | 0 (normal) |
   | 800 | +1 |
   | 1600 | +2 |
   | 3200 | +3 |

2. Process the photo with both options:

   ```sh
   filmproc process photo.jpg --stock bw-400 --ei 1600 --push 2
   ```

   filmproc develops 1.33 times longer for every stop of push, and prints the time it used:

   ```
   Exposed B&W 400 (classic) (35mm, ...) at EI 1600
   Developed in D-76 type, stock for 11:56 at 20 °C, intermittent agitation, push +2.0
   ```

3. Compare the print with a normal one. The pushed print has more contrast, more grain, more
   fog, and darker, emptier shadows.

## What pushing does to the film

Longer development cannot create shadow detail that the light never recorded. It mainly makes
the mid-tones and highlights denser. `filmproc curves` shows this for `bw-400` in D-76:

| Push | Gradient | Shadow speed gain | Fog | Granularity |
|---|---|---|---|---|
| -1 | 0.56 | -0.3 stops | 0.05 | 11.2 |
| 0 | 0.66 | 0 | 0.09 | 12.8 |
| +1 | 0.75 | +0.4 stops | 0.13 | 14.4 |
| +2 | 0.83 | +0.9 stops | 0.17 | 15.8 |

Pushing two stops gains less than one stop of real shadow speed. The rest of the
underexposure shows as lost shadow detail, as with real film.

To see these numbers for any film:

```sh
filmproc curves bw-400 --push 2 -o pushed.png
```

## Setting the time yourself

Instead of `--push`, you can give the time directly with `--time` (minutes, or minutes and
seconds such as `9:30`). filmproc then reports which push that time amounts to:

```sh
filmproc process photo.jpg --stock bw-400 --ei 800 --time 10
```

`--push` is ignored when `--time` is given.

## Temperature

Warmer developer works faster. If you set `--temp` without `--time`, filmproc shortens or
lengthens the time to match, like a time-and-temperature chart. For example, D-76 at 24 °C
gives 4:43 instead of 6:45. If you set both, the film is developed for exactly that time at
that temperature, so a warmer bath means more development.

Colour film uses the C-41 process at 37.8 °C. Pushing works the same way.
