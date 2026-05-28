from __future__ import annotations

import logging
import sys

from PySide6 import QtWidgets

from sortinghat.gui.main_window import MainWindow
from sortinghat.paths import project_root


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
    )

    app = QtWidgets.QApplication(sys.argv)
    window = MainWindow(app_base_dir=project_root())
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
