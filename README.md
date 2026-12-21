# filmproc

**filmproc** turns a digital photo into a simulated analog film photo. It exposes the photo onto
a virtual film made of silver halide grains, develops the film into a negative, and then prints
the negative on photographic paper or scans it.

It is for photographers, students and the curious who want to see how film really behaves:
why fast film is grainy, what pushing does, where the orange mask comes from, or how a red
filter darkens a sky.

![A NASA photo of the Earth (left), the simulated colour negative (middle) and the print made from it (right)](docs/images/earth-colour.jpg)

*Left: the input photo (NASA, ISS064-E-29444, public domain). Middle: the colour negative,
with its orange mask. Right: the print made from that negative.*

## Why filmproc

- **Physics, not a filter.** Each pixel gets the statistics of real grains: photons hit
  crystals of different sizes, a latent image forms, and the developer turns some grains into
  silver. Tone, grain and colour all come out of that process.
- **Layers like real film.** Colour film has blue, green and red layers, each with fast, medium
  and slow emulsions. Light scatters in the emulsion and reflects off the film base, which
  causes halation.
- **A real darkroom.** Choose the developer, time, temperature and agitation. Push or pull the
  film. Print with paper grades and colour filtration, or scan and invert.
- **See the grains.** The microscope view shows a few micrometres of your negative with every
  crystal and silver clump drawn one by one.
- **Command line or browser.** Use the `filmproc` commands in scripts, or the graphical
  interface with a live preview.

## Features

- 7 film stocks: 3 colour negative films and 4 black-and-white films, from ISO 80 to 3200
- 7 developers, 4 agitation styles, push and pull, time and temperature
- Edge effects from developer exhaustion and diffusion
- Halation, emulsion scatter, colour couplers that make the orange mask
- Optical printing on colour or black-and-white paper, or a scan
- Film formats from Super 8 to 4x5 inch sheet film
- Camera filters for black-and-white film
- Characteristic curves and grain measurements for every stock
- A built-in test chart
- A graphical interface in the web browser: live preview, microscope, curves and batch
  processing
- Can be built into a single file that opens the interface with a double-click

## Getting started

You need [uv](https://docs.astral.sh/uv/) (or Python 3.11 or newer with pip).

```sh
git clone https://github.com/mergedeyes/filmproc.git
cd filmproc
uv sync
uv run filmproc process photo.jpg --stock bw-400
```

This writes `photo_negative.jpg` and `photo_print.jpg` next to `photo.jpg`.
Run `uv run filmproc list` to see all films and developers.

To work in the graphical interface instead, run:

```sh
uv run filmproc gui
```

![The filmproc interface in the browser, with a colour print and the settings panel](docs/images/gui-print.jpg)

*The graphical interface: the print in the middle, film, development and print settings on
the right.*

To get one file that runs without Python and starts with a double-click, see
[Build a single binary](docs/guides/build-a-binary.md).

## Documentation

- [Documentation index](docs/README.md)
- [Introduction: how film works, and how filmproc simulates it](docs/introduction.md)
- [Installation](docs/installation.md)
- Guides: [process a photo](docs/guides/process-a-photo.md),
  [use the graphical interface](docs/guides/gui.md),
  [work step by step](docs/guides/step-by-step.md),
  [push and pull film](docs/guides/push-and-pull.md),
  [print and scan](docs/guides/print-and-scan.md),
  [look through the microscope](docs/guides/microscope.md),
  [test a film](docs/guides/test-a-film.md),
  [build a single binary](docs/guides/build-a-binary.md)
- Reference: [commands and options](docs/reference/commands.md),
  [films, developers and paper](docs/reference/materials.md),
  [film files](docs/reference/film-files.md)

The film stocks are generic. Each one is modelled *in the spirit of* a well-known film, not as
an exact copy of it.

## License

filmproc is free software: you can use, change and share it under the terms of the
[GNU General Public License](LICENSE), version 3 or (at your option) any later version.
