from __future__ import annotations
import threading

class CancelToken:
    def __init__(self)->None:
        self._ev=threading.Event()
    def cancel(self)->None:
        self._ev.set()
    def is_canceled(self)->bool:
        return self._ev.is_set()
