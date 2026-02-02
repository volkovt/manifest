from __future__ import annotations

import logging
import sys
import traceback
from pathlib import Path

from qtpy import QtCore, QtWidgets

from app.adapters.infra.logging.logger_setup import setup_logger


def _app_dir() -> Path:
    # .../app/bootstrap/init_app.py -> parents[1] = .../app
    return Path(__file__).resolve().parents[1]


class SafeApplication(QtWidgets.QApplication):
    """
    Captura exceções disparadas durante processamento de eventos/slots.
    Isso resolve o sintoma clássico de "no RUN, clicar não faz nada".
    """

    def __init__(self, argv: list[str], logger: logging.Logger) -> None:
        super().__init__(argv)
        self._log = logger
        self._last_error_ts = 0

    def notify(self, receiver: QtCore.QObject, event: QtCore.QEvent) -> bool:  # type: ignore[override]
        try:
            return super().notify(receiver, event)
        except Exception as ex:
            details = "".join(traceback.format_exception(type(ex), ex, ex.__traceback__))
            self._log.error("Unhandled Qt exception:\n%s", details)

            # Evita spam caso algo dispare muitas vezes
            now = int(QtCore.QDateTime.currentSecsSinceEpoch())
            if now - self._last_error_ts >= 2:
                self._last_error_ts = now
                active = self.activeWindow()
                if active is not None:
                    box = QtWidgets.QMessageBox(active)
                    box.setIcon(QtWidgets.QMessageBox.Critical)
                    box.setWindowTitle("Erro inesperado")
                    box.setText("Ocorreu um erro inesperado durante uma ação da interface.")
                    box.setInformativeText("Consulte app/logs/app.log para detalhes.")
                    box.setDetailedText(details)
                    box.exec()

            return False


def load_qss(app: QtWidgets.QApplication) -> None:
    qss_path = _app_dir() / "adapters" / "ui_qt" / "qss" / "neon.qss"
    try:
        app.setStyleSheet(qss_path.read_text(encoding="utf-8"))
    except Exception:
        pass


def install_global_exception_hook(app: QtWidgets.QApplication, logger: logging.Logger) -> None:
    def excepthook(exc_type, exc, tb):  # type: ignore[no-untyped-def]
        details = "".join(traceback.format_exception(exc_type, exc, tb))
        logger.error("Unhandled exception:\n%s", details)
        active = app.activeWindow()
        if active is not None:
            box = QtWidgets.QMessageBox(active)
            box.setIcon(QtWidgets.QMessageBox.Critical)
            box.setWindowTitle("Erro inesperado")
            box.setText("Ocorreu um erro inesperado.")
            box.setInformativeText("Consulte app/logs/app.log para detalhes.")
            box.setDetailedText(details)
            box.exec()

    sys.excepthook = excepthook


def init_app() -> tuple[QtWidgets.QApplication, logging.Logger]:
    logger = setup_logger()
    app = SafeApplication(sys.argv, logger)
    load_qss(app)
    install_global_exception_hook(app, logger)
    logger.info("App inicializado.")
    return app, logger
