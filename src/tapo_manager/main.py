from __future__ import annotations

import os
import sys

from PySide6.QtWidgets import QApplication

from .gui import MainWindow


def main() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")

    app = QApplication(sys.argv)
    app.setApplicationName("Tapo Camera Manager")
    app.setOrganizationName("TapoManager")

    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
