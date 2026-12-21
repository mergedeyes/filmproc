# PyInstaller recipe for one self-contained filmproc binary. Build it from the project folder:
#
#     uv run --group build pyinstaller --noconfirm packaging/filmproc.spec
#
# The result is dist/filmproc (dist/filmproc.exe on Windows). PyInstaller cannot cross-build:
# each operating system builds its own binary.

from pathlib import Path

root = Path(SPECPATH).parent

a = Analysis(
    [str(root / "packaging" / "filmproc.py")],
    pathex=[str(root / "src")],
    # The GUI page is read from next to the server module, so it goes to the same place.
    datas=[(str(root / "src" / "film_processor" / "gui" / "static"),
            "film_processor/gui/static")],
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="filmproc",
    # A console window shows the address and lets Windows users stop the server by closing it.
    console=True,
    upx=False,
)
