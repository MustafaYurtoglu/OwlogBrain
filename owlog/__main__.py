"""python3 -m owlog"""

import sys

MIN_PYTHON = (3, 12)

if sys.version_info < MIN_PYTHON:
    found = "{0}.{1}.{2}".format(*sys.version_info[:3])
    sys.stderr.write(
        "owlog requires Python 3.12 or newer (found Python " + found + ").\n"
    )
    raise SystemExit(2)

from owlog.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
