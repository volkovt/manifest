from __future__ import annotations
from qtpy import QtWidgets

class NeonButton(QtWidgets.QPushButton):
    def __init__(self,text:str="",parent:QtWidgets.QWidget|None=None)->None:
        super().__init__(text,parent)
        self.setObjectName("NeonButton")
