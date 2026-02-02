from __future__ import annotations
from qtpy import QtCore

class WorkerSignals(QtCore.QObject):
    started=QtCore.Signal()
    progress=QtCore.Signal(int,str)
    result=QtCore.Signal(object)
    error=QtCore.Signal(str,str)
    finished=QtCore.Signal()
    canceled=QtCore.Signal()
