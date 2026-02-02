from __future__ import annotations
from qtpy import QtWidgets

class NeonCard(QtWidgets.QFrame):
    def __init__(self,parent:QtWidgets.QWidget|None=None)->None:
        super().__init__(parent)
        self.setObjectName("NeonCard")
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
