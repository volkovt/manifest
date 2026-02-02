from __future__ import annotations
from app.bootstrap.init_app import init_app
from app.adapters.ui_qt.views.main_window import MainWindow

def main() -> int:
    app, logger = init_app()
    win = MainWindow(logger)
    win.show()
    return app.exec()

if __name__ == "__main__":
    raise SystemExit(main())
