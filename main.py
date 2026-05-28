from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6 import QtWidgets

from ui.main_window import MainWindow


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
    )

    app = QtWidgets.QApplication(sys.argv)

    base_dir = Path(__file__).resolve().parent
    window = MainWindow(app_base_dir=base_dir)
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

