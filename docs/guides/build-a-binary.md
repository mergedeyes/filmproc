# Build a single binary

This guide packs filmproc into one file, a *binary*, that runs without Python or uv. You can
copy it to another computer with the same operating system and start it with a double-click.

## Steps

1. Install uv and get the code, as in steps 1 and 2 of
   [Install with uv](../installation.md#install-with-uv).

2. In the `filmproc` folder, build the binary:

   ```sh
   uv run --group build pyinstaller --noconfirm packaging/filmproc.spec
   ```

   uv first installs [PyInstaller](https://pyinstaller.org/), the tool that packs a Python
   program and everything it needs into one file. The build takes less than a minute on a
   recent computer and prints many lines. Lines that start with `WARNING` are normal.

3. Check the binary. It is `dist/filmproc`, about 70 MB (`dist\filmproc.exe` on Windows):

   ```sh
   ./dist/filmproc --version
   ```

   This prints `filmproc 0.1.0`.

4. Double-click the binary, or start it without a command:

   ```sh
   ./dist/filmproc
   ```

   It opens the graphical interface in your browser, as `filmproc gui` does. You don't need
   the terminal for it: to stop filmproc, click **Quit** or close the browser tab. See
   [Stop the interface](gui.md#stop-the-interface).

5. To use the command line, give the binary a command, just as you would to `filmproc`:

   ```sh
   ./dist/filmproc process photo.jpg --stock bw-400
   ```

   [Commands and options](../reference/commands.md) lists every command.

## Good to know

- A binary runs only on the operating system and the kind of processor it was built on.
  PyInstaller cannot build for another system: build the Windows binary on Windows and the
  macOS binary on a Mac.
- Each start first unpacks the program into a temporary folder, so the binary takes a moment
  longer to start than an installed filmproc. The folder is removed when filmproc stops.
- The build also leaves a `build` folder with intermediate files. You can delete it.
- So far the binary has only been tried on Linux. Windows and macOS builds are *not yet*
  tested.
