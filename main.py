"""Desktop app entry point. Prefer: python -m sortinghat gui"""

from __future__ import annotations

import sys


def main() -> int:
    from sortinghat.gui.app import main as gui_main

    return gui_main()


if __name__ == "__main__":
    raise SystemExit(main())
