from __future__ import annotations

import logging
from pathlib import Path

from qtpy import QtCore, QtWidgets

from app.adapters.infra.threading.worker import Worker


def _app_dir() -> Path:
    # .../app/adapters/ui_qt/widgets/dev_panel.py -> parents[3] = .../app
    return Path(__file__).resolve().parents[3]


class DevPanel(QtWidgets.QFrame):
    def __init__(
        self,
        logger: logging.Logger,
        threadpool: QtCore.QThreadPool,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._log = logger
        self._tp = threadpool
        self._workers: list[Worker] = []

        self.setObjectName("DevPanel")
        self.setMaximumHeight(0)
        self._expanded = False

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        row = QtWidgets.QHBoxLayout()
        self.lbl = QtWidgets.QLabel("DEV PANEL — logs e status")
        self.btn_reload = QtWidgets.QPushButton("Recarregar log")
        self.btn_reload.setObjectName("NeonButton")
        row.addWidget(self.lbl)
        row.addStretch(1)
        row.addWidget(self.btn_reload)

        self.info = QtWidgets.QLabel("—")
        self.info.setWordWrap(True)

        self.log_view = QtWidgets.QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setPlaceholderText("app/logs/app.log")

        layout.addLayout(row)
        layout.addWidget(self.info)
        layout.addWidget(self.log_view, 1)

        self._anim = QtCore.QPropertyAnimation(self, b"maximumHeight", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QtCore.QEasingCurve.OutCubic)

        self.btn_reload.clicked.connect(self.reload_log_async)

    def _start(self, w: Worker) -> None:
        self._workers.append(w)

        def _cleanup() -> None:
            try:
                self._workers.remove(w)
            except ValueError:
                pass

        w.signals.finished.connect(_cleanup)
        self._tp.start(w)

    def toggle(self) -> None:
        self._expanded = not self._expanded
        start = self.maximumHeight()
        end = 260 if self._expanded else 0
        self._anim.stop()
        self._anim.setStartValue(start)
        self._anim.setEndValue(end)
        self._anim.start()

    def set_info(self, text: str) -> None:
        self.info.setText(text)

    def reload_log_async(self) -> None:
        self.btn_reload.setEnabled(False)
        self.log_view.setPlainText("Carregando log… (background)")

        def job(token, report):
            p = _app_dir() / "logs" / "app.log"
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                txt = ""
            return txt[-50_000:]

        w = Worker(job, user_error_message="Falha ao ler log.")
        w.signals.result.connect(lambda text: self.log_view.setPlainText(text))
        w.signals.error.connect(lambda um, det: self._show_error(um, det))
        w.signals.finished.connect(lambda: self.btn_reload.setEnabled(True))
        self._start(w)

    def _show_error(self, user_msg: str, details: str) -> None:
        self._log.error("%s\n%s", user_msg, details)
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Critical)
        box.setWindowTitle("Erro")
        box.setText(user_msg)
        box.setDetailedText(details)
        box.exec()
