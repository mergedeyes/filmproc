# Installation

filmproc is a Python program with a command line and a graphical interface in the web
browser. It runs on Linux, macOS and Windows.

## Requirements

- Python 3.11 or newer
- The Python packages NumPy, SciPy and Pillow (installed automatically)
- A web browser, for the graphical interface

The easiest way is [uv](https://docs.astral.sh/uv/), a tool that installs Python and the
packages for you.

## Install with uv

1. Install uv by following [its installation guide](https://docs.astral.sh/uv/getting-started/installation/).
2. Get the code and open a terminal in its folder:

   ```sh
   git clone https://github.com/mergedeyes/filmproc.git
   cd filmproc
   ```

3. Install filmproc and its packages:

   ```sh
   uv sync
   ```

4. Check that it works:

   ```sh
   uv run filmproc --version
   ```

   This prints `filmproc 0.1.0`.

Inside the folder, start every command with `uv run`, for example `uv run filmproc list`.

To use `filmproc` from any folder without `uv run`, install it as a tool instead:

```sh
uv tool install .
filmproc --version
```

## Install with pip

1. Get the code as in step 2 of [Install with uv](#install-with-uv), and open a terminal in the `filmproc` folder.
2. Create and activate a virtual environment:

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   ```

   On Windows, activate it with `.venv\Scripts\activate`.

3. Install filmproc:

   ```sh
   pip install .
   ```

4. Check that it works:

   ```sh
   filmproc --version
   ```

## Build a single binary

You can also pack filmproc into one file that runs without Python, for example to give it to
someone else. Started with a double-click, it opens the graphical interface. See
[Build a single binary](guides/build-a-binary.md).

## For developers

The tests and the linter are in the `dev` dependency group, which `uv sync` installs:

```sh
uv run pytest
uv run ruff check src tests
```

## Next steps

Read [Process a photo](guides/process-a-photo.md) to make your first film picture, or
[Use the graphical interface](guides/gui.md) to work in the browser.
