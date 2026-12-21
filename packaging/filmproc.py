"""Entry point of the single filmproc binary that packaging/filmproc.spec builds.

Started without a command, as by a double-click, the binary opens the graphical interface.
With a command it is the normal filmproc command line.
"""

import sys

from film_processor.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["gui"]))
