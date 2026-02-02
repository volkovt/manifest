from __future__ import annotations

import logging
from qtpy import QtCore, QtWidgets

from app.adapters.infra.threading.worker import Worker
from app.adapters.ui_qt.widgets.neon_button import NeonButton
from app.adapters.ui_qt.widgets.neon_card import NeonCard
from app.adapters.ui_qt.widgets.neon_line_edit import NeonLineEdit
from app.adapters.ui_qt.widgets.toast import Toast


class ProfilesSetsDialog(QtWidgets.QDialog):
    changed = QtCore.Signal()

    def __init__(
        self,
        logger: logging.Logger,
        threadpool: QtCore.QThreadPool,
        controller,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._log = logger
        self._tp = threadpool
        self._c = controller
        self._workers: list[Worker] = []

        self.setWindowTitle("Perfis e Conjuntos")
        self.resize(820, 520)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)

        top = NeonCard()
        top_l = QtWidgets.QHBoxLayout(top)
        top_l.setContentsMargins(14, 14, 14, 14)
        top_l.setSpacing(10)

        self.profile_name = NeonLineEdit("Novo perfil…")
        self.btn_add_profile = NeonButton("Criar Perfil")
        self.btn_add_profile.clicked.connect(self._create_profile)

        self.set_name = NeonLineEdit("Novo conjunto…")
        self.btn_add_set = NeonButton("Criar Conjunto")
        self.btn_add_set.clicked.connect(self._create_set)

        top_l.addWidget(self.profile_name, 1)
        top_l.addWidget(self.btn_add_profile)
        top_l.addSpacing(16)
        top_l.addWidget(self.set_name, 1)
        top_l.addWidget(self.btn_add_set)

        mid = QtWidgets.QHBoxLayout()

        left = NeonCard()
        left_l = QtWidgets.QVBoxLayout(left)
        left_l.setContentsMargins(14, 14, 14, 14)
        left_l.setSpacing(8)

        self.lst_profiles = QtWidgets.QListWidget()
        self.lst_profiles.currentRowChanged.connect(self._on_profile_selected)

        self.btn_del_profile = NeonButton("Excluir Perfil")
        self.btn_del_profile.clicked.connect(self._delete_profile)

        left_l.addWidget(QtWidgets.QLabel("Perfis"))
        left_l.addWidget(self.lst_profiles, 1)
        left_l.addWidget(self.btn_del_profile)

        right = NeonCard()
        right_l = QtWidgets.QVBoxLayout(right)
        right_l.setContentsMargins(14, 14, 14, 14)
        right_l.setSpacing(8)

        self.lst_sets = QtWidgets.QListWidget()

        row = QtWidgets.QHBoxLayout()
        self.btn_rename_set = NeonButton("Renomear")
        self.btn_rename_set.clicked.connect(self._rename_set)
        self.btn_del_set = NeonButton("Excluir Conjunto")
        self.btn_del_set.clicked.connect(self._delete_set)
        row.addWidget(self.btn_rename_set)
        row.addWidget(self.btn_del_set)
        row.addStretch(1)

        right_l.addWidget(QtWidgets.QLabel("Conjuntos do perfil selecionado"))
        right_l.addWidget(self.lst_sets, 1)
        right_l.addLayout(row)

        mid.addWidget(left, 1)
        mid.addWidget(right, 1)

        bottom = QtWidgets.QHBoxLayout()
        self.progress = QtWidgets.QProgressBar()
        self.progress.setVisible(False)
        self.progress.setRange(0, 100)

        self.btn_close = NeonButton("Fechar")
        self.btn_close.clicked.connect(self.close)

        bottom.addWidget(self.progress, 1)
        bottom.addWidget(self.btn_close)

        outer.addWidget(top)
        outer.addLayout(mid, 1)
        outer.addLayout(bottom)

        self.reload()

    def _start(self, w: Worker) -> None:
        self._workers.append(w)

        def _cleanup() -> None:
            try:
                self._workers.remove(w)
            except ValueError:
                pass

        w.signals.finished.connect(_cleanup)
        self._tp.start(w)

    def _busy(self, on: bool, pct: int = 0) -> None:
        self.progress.setVisible(on)
        self.progress.setValue(pct)
        for b in [self.btn_add_profile, self.btn_add_set, self.btn_del_profile, self.btn_del_set, self.btn_rename_set]:
            b.setEnabled(not on)

    def reload(self) -> None:
        self._busy(True, 0)

        def job(token, report):
            report(40, "Carregando…")
            data = self._c.list_profiles_sets_sync()
            report(100, "OK")
            return data

        w = Worker(job, user_error_message="Falha ao carregar perfis/conjuntos.")
        w.signals.progress.connect(lambda p, m: self._busy(True, p))
        w.signals.result.connect(self._render)
        w.signals.error.connect(lambda um, det: self._show_error(um, det))
        w.signals.finished.connect(lambda: self._busy(False, 0))
        self._start(w)

    def _render(self, data: dict) -> None:
        profiles = data.get("profiles", [])
        active_profile_id = int(data.get("active_profile_id") or 0)
        sets_map = data.get("sets_map", {})

        self.lst_profiles.blockSignals(True)
        self.lst_profiles.clear()

        active_idx = 0
        for i, p in enumerate(profiles):
            item = QtWidgets.QListWidgetItem(p["name"])
            item.setData(QtCore.Qt.UserRole, int(p["id"]))
            self.lst_profiles.addItem(item)
            if int(p["id"]) == active_profile_id:
                active_idx = i

        self.lst_profiles.setCurrentRow(active_idx)
        self.lst_profiles.blockSignals(False)

        self._render_sets_for_current()

    def _render_sets_for_current(self) -> None:
        cur = self.lst_profiles.currentItem()
        self.lst_sets.clear()
        if not cur:
            return
        pid = int(cur.data(QtCore.Qt.UserRole))
        sets = self._c.list_sets_sync(pid)
        for s in sets:
            item = QtWidgets.QListWidgetItem(s["name"])
            item.setData(QtCore.Qt.UserRole, int(s["id"]))
            self.lst_sets.addItem(item)

    def _on_profile_selected(self, _row: int) -> None:
        self._render_sets_for_current()

    def _create_profile(self) -> None:
        name = self.profile_name.text().strip()
        if not name:
            Toast.show_toast(self, "Informe um nome de perfil.", 2200)
            return

        self._busy(True, 0)

        def job(token, report):
            report(40, "Criando perfil…")
            self._c.create_profile_sync(name)
            report(80, "Recarregando…")
            return self._c.list_profiles_sets_sync()

        w = Worker(job, user_error_message="Falha ao criar perfil.")
        w.signals.progress.connect(lambda p, m: self._busy(True, p))
        w.signals.result.connect(lambda data: (self._render(data), self.changed.emit()))
        w.signals.error.connect(lambda um, det: self._show_error(um, det))
        w.signals.finished.connect(lambda: self._busy(False, 0))
        self._start(w)
        self.profile_name.setText("")

    def _delete_profile(self) -> None:
        cur = self.lst_profiles.currentItem()
        if not cur:
            return
        pid = int(cur.data(QtCore.Qt.UserRole))

        if QtWidgets.QMessageBox.question(self, "Confirmar", "Excluir este perfil (e todos os conjuntos/ignores)?") != QtWidgets.QMessageBox.Yes:
            return

        self._busy(True, 0)

        def job(token, report):
            report(40, "Excluindo…")
            self._c.delete_profile_sync(pid)
            report(80, "Recarregando…")
            return self._c.list_profiles_sets_sync()

        w = Worker(job, user_error_message="Falha ao excluir perfil.")
        w.signals.progress.connect(lambda p, m: self._busy(True, p))
        w.signals.result.connect(lambda data: (self._render(data), self.changed.emit()))
        w.signals.error.connect(lambda um, det: self._show_error(um, det))
        w.signals.finished.connect(lambda: self._busy(False, 0))
        self._start(w)

    def _create_set(self) -> None:
        cur = self.lst_profiles.currentItem()
        if not cur:
            Toast.show_toast(self, "Selecione um perfil.", 2200)
            return
        pid = int(cur.data(QtCore.Qt.UserRole))
        name = self.set_name.text().strip()
        if not name:
            Toast.show_toast(self, "Informe um nome de conjunto.", 2200)
            return

        self._busy(True, 0)

        def job(token, report):
            report(40, "Criando conjunto…")
            self._c.create_set_sync(pid, name)
            report(80, "OK")
            return True

        w = Worker(job, user_error_message="Falha ao criar conjunto.")
        w.signals.progress.connect(lambda p, m: self._busy(True, p))
        w.signals.result.connect(lambda _: (self._render_sets_for_current(), self.changed.emit()))
        w.signals.error.connect(lambda um, det: self._show_error(um, det))
        w.signals.finished.connect(lambda: self._busy(False, 0))
        self._start(w)
        self.set_name.setText("")

    def _rename_set(self) -> None:
        cur = self.lst_sets.currentItem()
        if not cur:
            return
        sid = int(cur.data(QtCore.Qt.UserRole))
        old = cur.text()

        name, ok = QtWidgets.QInputDialog.getText(self, "Renomear conjunto", "Novo nome:", text=old)
        if not ok:
            return
        name = (name or "").strip()
        if not name:
            return

        self._busy(True, 0)

        def job(token, report):
            self._c.rename_set_sync(sid, name)
            return True

        w = Worker(job, user_error_message="Falha ao renomear.")
        w.signals.result.connect(lambda _: (self._render_sets_for_current(), self.changed.emit()))
        w.signals.error.connect(lambda um, det: self._show_error(um, det))
        w.signals.finished.connect(lambda: self._busy(False, 0))
        self._start(w)

    def _delete_set(self) -> None:
        cur = self.lst_sets.currentItem()
        if not cur:
            return
        sid = int(cur.data(QtCore.Qt.UserRole))

        if QtWidgets.QMessageBox.question(self, "Confirmar", "Excluir este conjunto (e seus ignores)?") != QtWidgets.QMessageBox.Yes:
            return

        self._busy(True, 0)

        def job(token, report):
            self._c.delete_set_sync(sid)
            return True

        w = Worker(job, user_error_message="Falha ao excluir conjunto.")
        w.signals.result.connect(lambda _: (self._render_sets_for_current(), self.changed.emit()))
        w.signals.error.connect(lambda um, det: self._show_error(um, det))
        w.signals.finished.connect(lambda: self._busy(False, 0))
        self._start(w)

    def _show_error(self, user_msg: str, details: str) -> None:
        self._log.error("%s\n%s", user_msg, details)
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Critical)
        box.setWindowTitle("Erro")
        box.setText(user_msg)
        box.setDetailedText(details)
        box.exec()
