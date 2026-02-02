from __future__ import annotations
from qtpy import QtCore, QtWidgets

class Toast(QtWidgets.QFrame):
    def __init__(self, parent: QtWidgets.QWidget, text: str, msec: int=2500)->None:
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setWindowFlags(QtCore.Qt.ToolTip | QtCore.Qt.FramelessWindowHint)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)

        layout=QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(14,10,14,10)
        layout.setSpacing(10)
        dot=QtWidgets.QLabel("●"); dot.setObjectName("ToastDot")
        lbl=QtWidgets.QLabel(text); lbl.setWordWrap(True); lbl.setObjectName("ToastText")
        layout.addWidget(dot); layout.addWidget(lbl,1)

        self._opacity=QtWidgets.QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._opacity); self._opacity.setOpacity(0.0)

        self._anim_in=QtCore.QPropertyAnimation(self._opacity,b"opacity",self)
        self._anim_in.setDuration(180); self._anim_in.setStartValue(0.0); self._anim_in.setEndValue(1.0)
        self._anim_in.setEasingCurve(QtCore.QEasingCurve.OutCubic)

        self._anim_out=QtCore.QPropertyAnimation(self._opacity,b"opacity",self)
        self._anim_out.setDuration(220); self._anim_out.setStartValue(1.0); self._anim_out.setEndValue(0.0)
        self._anim_out.setEasingCurve(QtCore.QEasingCurve.InCubic)
        self._anim_out.finished.connect(self.close)

        QtCore.QTimer.singleShot(10,self._anim_in.start)
        QtCore.QTimer.singleShot(msec,self._anim_out.start)

    @staticmethod
    def show_toast(parent: QtWidgets.QWidget, text: str, msec: int=2500)->None:
        t=Toast(parent,text,msec=msec)
        t.adjustSize()
        geo=parent.frameGeometry()
        x=geo.x()+geo.width()-t.width()-22
        y=geo.y()+geo.height()-t.height()-22
        t.move(max(10,x),max(10,y))
        t.show()
