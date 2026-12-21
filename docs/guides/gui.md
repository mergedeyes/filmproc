# Use the graphical interface

filmproc has a graphical interface that runs in your web browser. You change the film,
development and print settings in a panel and see the result a moment later. It covers
exposing, developing, printing and scanning, the microscope, the curves and batch processing.
Saving film files and making the test chart still need the commands.

The interface runs only on your own computer. Nothing is uploaded to the internet.

## Steps

1. Start it:

   ```sh
   filmproc gui
   ```

   (Type `uv run filmproc gui` if you installed with `uv sync`. If you
   [built the single binary](build-a-binary.md), double-click it instead.)

   filmproc starts a small local server and opens the interface in your browser. The terminal
   shows its address, for example `http://127.0.0.1:43521/`. Keep the terminal open while you
   work.

2. Click **Open photo…**, or drop a photo onto the window.

3. Choose a film in the **Film** section on the right. The print appears in the middle after a
   second or two.

4. Change the settings. The preview updates after every change. The sections are:

   | Section | What you set |
   |---|---|
   | Film | Film stock, film format and the size of the preview. |
   | Exposure | Exposure in stops, the speed you rate the film at, a lens filter (black-and-white film), and how the photo is read. |
   | Development | Developer, agitation, push or pull, and if you like, the exact time and temperature. |
   | Curves | The film's characteristic curve and its grain, for the current development. |
   | Print | Print or scan, brightness, contrast, paper grade or colour filters, and the enlarger. |

   Double-click the name of a slider to set it back to its default.

5. Use the tabs above the picture to switch between the **Original**, the **Negative** on a
   light table, and the **Print** (or **Scan**).

6. Click **Export…** to save the result. Choose the picture, the size and the file type. The
   film is then exposed, developed and printed again at that size.

7. When you are done, click **Quit** at the top right, or just close the browser tab. See
   [Stop the interface](#stop-the-interface).

![The graphical interface with a colour print of the Earth](../images/gui-print.jpg)

*The interface with a print on `color-400`. The settings panel is on the right, the status line
at the bottom says what was done.*

## Preview and grain

The preview is made at a reduced size (1200 pixels on the long edge by default), so it updates
quickly. Grain depends on the size: at a small size each pixel covers more film, so the grain
averages out and looks finer. To judge the grain, set **Preview size** to 2000 px or full size,
and zoom in.

- Scroll over the picture to zoom, and drag it to move it around.
- Double-click the picture to switch between the whole picture and 100 %.
- **Fit** and **100%** above the picture do the same.

The exported picture always has the size you choose in the export dialog. Its grain is
simulated for that size.

## Rating, push and time

When you change **Rated at** in the Exposure section, the push in the Development section
follows: rating ISO 400 film at 1600 sets a push of +2. You can change the push afterwards.

To set the development time yourself, tick **Set** next to **Time** and type the time as
minutes (`9.5`) or minutes and seconds (`9:30`). The push slider is then off, and the line
below shows which push that time amounts to. See [Push and pull film](push-and-pull.md).

The **Grain seed** fixes the grain, so it stays the same while you change other settings.
Click **New** for different grain.

## Microscope

The **Microscope** tab shows a 40 µm patch of the film with every grain drawn one by one.

1. Click the small picture on the left to choose where to look.
2. Choose the stage: **Latent** (crystals before development), **Developed** (silver next to
   the undeveloped crystals) or **Fixed** (the finished negative).
3. If you like, choose a single layer, a bigger or smaller field of view, or the section: how
   much of the emulsion thickness to show.

The view follows your settings: change the film or the development, and the grains change too.
See [Look through the microscope](microscope.md) for what you see.

![The microscope tab showing developed grains of bw-400](../images/gui-microscope.jpg)

*The Microscope tab: developed silver clumps among undeveloped crystals of `bw-400`.*

## Batch processing

To run several photos through the same settings:

1. Set up the film, development and print as you want them.
2. Click **Batch…** and choose the photos.
3. Choose what to save (the print or scan, the negative, or both), the size and the file type.
4. Click **Start**. Each photo is processed in turn, and the results are downloaded as one ZIP
   file at the end.

Click **Stop** to end the batch early. The photos that are already done are still downloaded.

## Stop the interface

The server behind the interface stops in any of these ways:

| What you do | When it stops |
|---|---|
| Click **Quit** at the top right | Right away. |
| Close the last browser tab with the interface | About 15 seconds later. Reloading the page does not stop it. |
| Press Ctrl+C in the terminal | Right away. |

When the server has stopped, an open page says *filmproc has stopped*. Start filmproc again to
go on. It starts afresh: the photo and the settings you had are not kept.

If filmproc opened the browser itself but no page has connected after 2 minutes, it stops too,
so that a double-clicked binary never keeps running unseen. With `--no-browser` it waits as
long as it takes.

## Options of `filmproc gui`

| Option | Effect |
|---|---|
| `--port PORT` | Use this port instead of a free one that filmproc picks. |
| `--no-browser` | Don't open the browser; open the address shown in the terminal yourself. |

The address only works on this computer, and only while `filmproc gui` runs. Without
`--port`, each start uses another port, so a bookmark only keeps working with a fixed port.
