from __future__ import annotations

import traceback
from typing import Callable, Generic, TypeVar

from qtpy import QtCore

from app.adapters.infra.threading.cancel_token import CancelToken
from app.adapters.infra.threading.worker_signals import WorkerSignals

T = TypeVar("T")


class Worker(QtCore.QRunnable, Generic[T]):
    """
    QRunnable que executa uma função em background (QThreadPool) e reporta via signals.
    IMPORTANTE: setAutoDelete(False) para evitar sumiço do wrapper em cenários de GC/timing.
    """

    def __init__(
        self,
        fn: Callable[[CancelToken, Callable[[int, str], None]], T],
        *,
        user_error_message: str = "Falha ao executar tarefa.",
    ) -> None:
        super().__init__()
        # Evita que o Qt destrua o runnable automaticamente ao terminar.
        # Isso, junto com manter uma referência em Python, elimina o bug RUN vs DEBUG.
        self.setAutoDelete(False)

        self.signals = WorkerSignals()
        self._fn = fn
        self._token = CancelToken()
        self._user_error_message = user_error_message

    def cancel(self) -> None:
        self._token.cancel()

    @QtCore.Slot()
    def run(self) -> None:
        self.signals.started.emit()

        def report(pct: int, msg: str) -> None:
            self.signals.progress.emit(int(pct), str(msg))

        try:
            result = self._fn(self._token, report)
            if self._token.is_canceled():
                self.signals.canceled.emit()
            else:
                self.signals.result.emit(result)
        except Exception as ex:
            details = "".join(traceback.format_exception(type(ex), ex, ex.__traceback__))
            self.signals.error.emit(self._user_error_message, details)
        finally:
            self.signals.finished.emit()
