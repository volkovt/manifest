from __future__ import annotations
from qtpy import QtWidgets

class NeonLineEdit(QtWidgets.QLineEdit):
    def __init__(self,placeholder:str="",parent:QtWidgets.QWidget|None=None)->None:
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setObjectName("NeonLineEdit")
        self.setClearButtonEnabled(True)
