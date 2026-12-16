# Introduction

This page explains how film works and how filmproc simulates each step. You don't need to know
any of it to use filmproc, but it helps you understand what the options do.

## The four steps

A film photo is made in four steps, and filmproc follows the same steps:

1. **Exposure.** Light from the scene falls on the film and leaves an invisible *latent image*.
2. **Development.** A chemical developer turns the exposed grains into black silver. The result
   is a *negative*: light parts of the scene are dark on the film.
3. **Fixing** (and, for colour film, bleaching). The chemicals remove what must not stay on the
   film. Now the negative no longer reacts to light.
4. **Printing or scanning.** Light shines through the negative onto photographic paper, which
   reverses the tones again. Or a scanner measures the negative and a computer reverses it.

`filmproc process` runs all steps at once. The `expose`, `develop` and `print` commands run them
one at a time, so that you can develop or print the same film in different ways. `filmproc gui`
runs them in a graphical interface in your web browser.

## What film is made of

Film is a thin plastic *base* (about 0.125 mm thick) coated with an *emulsion*: gelatine that
holds billions of tiny crystals of silver halide. These crystals are the *grains*. They are
about 0.3 to 2 µm (micrometres, thousandths of a millimetre) across.

- **Bigger grains** catch more light, so the film is faster (more sensitive). But each grain
  becomes a bigger speck of silver, so the picture looks grainier. This is why ISO 3200 film is
  grainy and ISO 100 film is smooth.
- **Grain sizes are mixed.** Real emulsions contain fast, medium and slow parts. filmproc gives
  every layer three *sublayers* like that, and inside each sublayer the grains vary in size and
  sensitivity. This mix is what gives film its wide range of tones.
- **Crystal shape.** Classic films have chunky, roughly cubic grains. Modern "T-grain" films
  have flat, plate-shaped (*tabular*) grains that catch light well for their volume.

**Black-and-white film** has one layer. *Panchromatic* film sees all colours. *Orthochromatic*
film is blind to red, so red things come out dark in the print.

**Colour negative film** has three layers on top of each other: one sensitive to blue, one to
green and one to red light. Each layer later makes a dye in the opposite colour: yellow,
magenta and cyan.

## Exposure

filmproc starts from an ordinary photo (JPEG, PNG, TIFF and so on).

1. **Undo the photo's tone curve.** Camera pictures already have contrast added. filmproc takes
   that out (`--input-contrast`, default 1.3) so that the film and paper can add their own.
2. **Give highlights headroom.** In a photo, the sun and a white wall are both just "white".
   On film, the sun is far brighter. filmproc makes near-white pixels up to 1.5 stops brighter
   (`--headroom`), so lamps and the sun can glow and halate.
3. **Turn colours into light.** Film reacts to the spectrum of light, not to RGB values. Every
   pixel becomes a smooth spectrum, and each film layer collects the light it is sensitive to.
4. **Meter the exposure.** An 18 % grey in the photo gets exactly the exposure a light meter
   would give it at the film's speed. `--ev` and `--ei` change that.
5. **Light inside the film.** Light scatters a little in the emulsion, which softens fine
   detail. Some light passes through the film and reflects off the back of the base. It comes
   back as a soft ring around bright spots: *halation*. Most films have a layer that stops
   it; `color-800-halation` doesn't, and shows red glows around lights.

### The latent image

A grain becomes developable only after it has absorbed several photons (about four). Photons
arrive at random, so two neighbouring grains with the same light can end up differently. This
randomness is one cause of grain. filmproc calculates, for every exposure, how many grains of
each size have received enough photons.

The result of this step is the latent image, stored per layer as the logarithm of the exposure.

## Development

The developer turns grains with a latent image into metallic silver. How far it gets depends on:

- **Time and temperature.** Longer or warmer development makes the negative denser and more
  contrasty. Without `--time`, filmproc uses the recommended time and adjusts it for the
  temperature, like a time-and-temperature chart.
- **The developer.** Some developers dissolve a little silver and give smoother grain (D-76,
  XTOL). Others keep the grain crisp and sharp (Rodinal). See
  [the developer list](reference/materials.md#developers).
- **Agitation.** Where much silver forms, the developer is used up. Fresh developer then flows
  in from thinner areas nearby. Dense areas come out a little denser along their edges, and
  thin areas a little thinner: *edge effects*, which make pictures look sharper. With less
  agitation, the edge effects get stronger. Stand development (no agitation) in a dilute
  developer shows them most.
- **Fog.** A few grains develop without any exposure. Longer, warmer development gives more fog.

**Pushing** means rating the film at a higher speed (underexposing it) and developing it longer
to make up for it. Shadows still lose detail, but contrast and grain go up. **Pulling** is the
opposite. See [Push and pull film](guides/push-and-pull.md).

### Colour development

In colour film the used developer reacts with *couplers* in each layer and forms a cloud of dye
around each developed grain. Afterwards a bleach removes all the silver, so only the dye stays.
Two more parts of real colour film are simulated:

- **Coloured couplers** are already orange before development. Where dye forms they are used
  up; elsewhere they stay. This gives colour negatives their *orange mask*, which corrects for
  the dyes absorbing colours they shouldn't.
- **DIR couplers** release a substance that slows development nearby. This makes edges
  sharper and colours cleaner.

### How grain is simulated

One pixel of the output covers hundreds or thousands of grains. Placing each grain would be
far too slow, so filmproc uses statistics instead. For each layer it knows the average density
of a pixel and how much that density varies, for every exposure and amount of development. Each
pixel then gets a random density with exactly that average and variation.

So grain follows the same rules as in real film:

- Faster films with bigger grains look grainier.
- Smaller film formats look grainier at the same picture size, because each pixel then covers a
  smaller piece of film with fewer grains.
- Measured over a larger area, grain averages out. The amount follows *Selwyn's law*: the
  variation times the square root of the area stays the same.

Only the `microscope` command places grains one by one, for a small patch of film. See
[Look through the microscope](guides/microscope.md).

## The negative

How dark a part of the negative is, is measured as *density*: the base-10 logarithm of how much
the light is weakened. Density 1 lets 1/10 of the light through, density 2 lets 1/100 through.

The *characteristic curve* shows density against exposure. It has a *toe* (a slow start in the
shadows), a straight middle part and a *shoulder* (it flattens in the brightest highlights).
Its steepness in the middle is the *gradient*. Negative film has a low gradient of about 0.6,
so it can record a very wide range of brightness. `filmproc curves` plots these curves.

![Characteristic curve of bw-400 in D-76](images/curves-bw-400.png)

*The characteristic curve of `bw-400` in D-76: density against exposure in stops. The blue
line marks the speed point, where the density first rises clearly above fog.*

## Printing and scanning

**Printing.** The enlarger shines light through the negative onto paper. The paper is a
negative material too, so the tones are reversed again.

- To find the exposure, filmproc reads a grey card that it exposed and developed on the same
  film. A grey card exposed normally then prints as mid grey, and a picture that was
  underexposed prints darker, just like in a real darkroom. With `--timing auto` it sets the
  exposure from the average of the picture instead, like a lab machine.
- **Colour paper** has three layers too. Yellow and magenta *filtration* in the enlarger
  balances the colour. It is given in *CC* units (colour compensation, 1 CC = 0.01 density).
  filmproc finds the filtration that prints the grey card neutral.
- **Black-and-white paper** comes in *grades* from 0 (soft, low contrast) to 5 (hard, high
  contrast).

**Scanning.** A scanner measures the negative with narrow bands of blue, green and red light.
filmproc then inverts the image and balances it on the grey card. The scan uses a gentle
contrast curve instead of the paper's.

## Words used in these pages

| Word | Meaning |
|---|---|
| Base | The clear plastic the emulsion is coated on. |
| Box speed | The ISO speed printed on the film box. |
| CC | Colour compensation unit for filters: 1 CC = 0.01 density. |
| Density | How much light the film blocks: the base-10 logarithm of incoming light divided by passing light. |
| EI | Exposure index: the speed you set on the light meter. It can differ from the box speed. |
| Emulsion | The gelatine layer that holds the grains. |
| Fog | Density from grains that develop without exposure. |
| Gradient | Steepness of the characteristic curve: change in density per change in log exposure. |
| Grain | A silver halide crystal, or the speckled look it gives the picture. |
| Granularity | A measure of grain: the variation of density, multiplied by 1000, measured through a 48 µm circle at density 1. |
| Halation | Glow around bright spots, from light reflected off the back of the film base. |
| Latent image | The invisible change that exposure leaves in a grain. |
| Orange mask | The orange colour of colour negatives, from coloured couplers. |
| Paper grade | Contrast of black-and-white paper, from 0 (soft) to 5 (hard). |
| Push, pull | Develop longer (push) or shorter (pull) than normal, usually after rating the film faster or slower. |
| Stop | A factor of two in light. One stop more exposure means twice the light. |
