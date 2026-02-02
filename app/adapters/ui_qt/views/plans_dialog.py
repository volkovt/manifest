from __future__ import annotations

import logging
from qtpy import QtCore, QtWidgets

from app.adapters.infra.threading.worker import Worker
from app.adapters.ui_qt.widgets.neon_button import NeonButton
from app.adapters.ui_qt.widgets.neon_card import NeonCard
from app.adapters.ui_qt.widgets.neon_line_edit import NeonLineEdit
from app.adapters.ui_qt.widgets.toast import Toast


class PlansDialog(QtWidgets.QDialog):
    changed = QtCore.Signal()

    def __init__(
        self,
        logger: logging.Logger,
        threadpool: QtCore.QThreadPool,
        store,
        *,
        set_id: int,
        active_plan_id: int,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._log = logger
        self._tp = threadpool
        self._store = store
        self._set_id = int(set_id)
        self._active_plan_id = int(active_plan_id)
        self._workers: list[Worker] = []

        self.setWindowTitle("Planos de Manifesto")
        self.resize(920, 560)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)

        top = NeonCard()
        top_l = QtWidgets.QHBoxLayout(top)
        top_l.setContentsMargins(14, 14, 14, 14)
        top_l.setSpacing(10)

        self.plan_name = NeonLineEdit("Novo plano… (ex: IA, Review, Testes)")
        self.btn_add = NeonButton("Criar")
        self.btn_add.clicked.connect(self._create)

        self.btn_dup = NeonButton("Duplicar")
        self.btn_dup.clicked.connect(self._duplicate)

        self.btn_del = NeonButton("Excluir")
        self.btn_del.clicked.connect(self._delete)

        top_l.addWidget(self.plan_name, 1)
        top_l.addWidget(self.btn_add)
        top_l.addWidget(self.btn_dup)
        top_l.addWidget(self.btn_del)

        mid = QtWidgets.QHBoxLayout()

        left = NeonCard()
        left_l = QtWidgets.QVBoxLayout(left)
        left_l.setContentsMargins(14, 14, 14, 14)
        left_l.setSpacing(8)

        self.lst = QtWidgets.QListWidget()
        self.lst.currentRowChanged.connect(self._on_selected)

        self.btn_set_active = NeonButton("Definir ativo")
        self.btn_set_active.clicked.connect(self._set_active)

        left_l.addWidget(QtWidgets.QLabel("Planos deste conjunto"))
        left_l.addWidget(self.lst, 1)
        left_l.addWidget(self.btn_set_active)

        right = NeonCard()
        right_l = QtWidgets.QVBoxLayout(right)
        right_l.setContentsMargins(14, 14, 14, 14)
        right_l.setSpacing(10)

        self.chk_minify = QtWidgets.QCheckBox("Remover linhas em branco (minify)")
        self.chk_preview = QtWidgets.QCheckBox("Preview na UI (mostrar no painel direito)")
        self.out_file = NeonLineEdit("Nome do arquivo de saída… (ex: manifesto.md)")

        row_save = QtWidgets.QHBoxLayout()
        self.btn_save = NeonButton("Salvar opções")
        self.btn_save.clicked.connect(self._save_opts)
        row_save.addStretch(1)
        row_save.addWidget(self.btn_save)

        right_l.addWidget(QtWidgets.QLabel("Opções do plano selecionado"))
        right_l.addWidget(self.chk_minify)
        right_l.addWidget(self.chk_preview)
        right_l.addWidget(self.out_file)
        right_l.addLayout(row_save)
        right_l.addStretch(1)

        mid.addWidget(left, 1)
        mid.addWidget(right, 2)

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
        for b in [self.btn_add, self.btn_dup, self.btn_del, self.btn_set_active, self.btn_save]:
            b.setEnabled(not on)

    def reload(self) -> None:
        self._busy(True, 0)

        def job(token, report):
            report(50, "Carregando planos…")
            plans = self._store.list_plans(self._set_id)
            report(100, "OK")
            return plans

        w = Worker(job, user_error_message="Falha ao carregar planos.")
        w.signals.progress.connect(lambda p, m: self._busy(True, p))
        w.signals.result.connect(self._render)
        w.signals.error.connect(lambda um, det: self._show_error(um, det))
        w.signals.finished.connect(lambda: self._busy(False, 0))
        self._start(w)

    def _render(self, plans) -> None:
        self.lst.blockSignals(True)
        self.lst.clear()

        active_idx = 0
        for i, p in enumerate(plans):
            it = QtWidgets.QListWidgetItem(p.name + ("  (ativo)" if p.id == self._active_plan_id else ""))
            it.setData(QtCore.Qt.UserRole, int(p.id))
            it.setData(QtCore.Qt.UserRole + 1, p)  # dto
            self.lst.addItem(it)
            if p.id == self._active_plan_id:
                active_idx = i

        if self.lst.count() > 0:
            self.lst.setCurrentRow(min(active_idx, self.lst.count() - 1))
        self.lst.blockSignals(False)
        self._on_selected(self.lst.currentRow())

    def _current(self):
        cur = self.lst.currentItem()
        if not cur:
            return None
        return cur.data(QtCore.Qt.UserRole + 1)

    def _on_selected(self, _row: int) -> None:
        p = self._current()
        if not p:
            self.chk_minify.setChecked(True)
            self.chk_preview.setChecked(True)
            self.out_file.setText("manifesto.md")
            return
        self.chk_minify.setChecked(bool(p.minify_remove_blank_lines))
        self.chk_preview.setChecked(bool(p.include_preview))
        self.out_file.setText(str(p.output_filename))

    def _create(self) -> None:
        name = self.plan_name.text().strip()
        if not name:
            Toast.show_toast(self, "Informe um nome.", 2200)
            return

        self._busy(True, 0)

        def job(token, report):
            report(40, "Criando…")
            self._store.create_plan(self._set_id, name)
            report(80, "Recarregando…")
            return self._store.list_plans(self._set_id)

        w = Worker(job, user_error_message="Falha ao criar plano.")
        w.signals.progress.connect(lambda p, m: self._busy(True, p))
        w.signals.result.connect(lambda plans: (self._render(plans), self.changed.emit()))
        w.signals.error.connect(lambda um, det: self._show_error(um, det))
        w.signals.finished.connect(lambda: self._busy(False, 0))
        self._start(w)
        self.plan_name.setText("")

    def _duplicate(self) -> None:
        p = self._current()
        if not p:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "Duplicar plano", "Nome do novo plano:", text=p.name + " Copy")
        if not ok:
            return
        name = (name or "").strip()
        if not name:
            return

        self._busy(True, 0)

        def job(token, report):
            self._store.duplicate_plan(int(p.id), name)
            return self._store.list_plans(self._set_id)

        w = Worker(job, user_error_message="Falha ao duplicar.")
        w.signals.result.connect(lambda plans: (self._render(plans), self.changed.emit()))
        w.signals.error.connect(lambda um, det: self._show_error(um, det))
        w.signals.finished.connect(lambda: self._busy(False, 0))
        self._start(w)

    def _delete(self) -> None:
        p = self._current()
        if not p:
            return

        if QtWidgets.QMessageBox.question(self, "Confirmar", f"Excluir o plano '{p.name}'?") != QtWidgets.QMessageBox.Yes:
            return

        self._busy(True, 0)

        def job(token, report):
            self._store.delete_plan(int(p.id))
            # se apagou o ativo, aponta para o primeiro
            plans = self._store.list_plans(self._set_id)
            if plans:
                first = plans[0]
                self._store.set_active_plan_id(int(first.id))
                self._active_plan_id = int(first.id)
            return plans

        w = Worker(job, user_error_message="Falha ao excluir.")
        w.signals.result.connect(lambda plans: (self._render(plans), self.changed.emit()))
        w.signals.error.connect(lambda um, det: self._show_error(um, det))
        w.signals.finished.connect(lambda: self._busy(False, 0))
        self._start(w)

    def _set_active(self) -> None:
        p = self._current()
        if not p:
            return

        self._busy(True, 0)

        def job(token, report):
            self._store.set_active_plan_id(int(p.id))
            return int(p.id)

        w = Worker(job, user_error_message="Falha ao setar ativo.")
        w.signals.result.connect(lambda pid: self._after_set_active(pid))
        w.signals.error.connect(lambda um, det: self._show_error(um, det))
        w.signals.finished.connect(lambda: self._busy(False, 0))
        self._start(w)

    def _after_set_active(self, pid: int) -> None:
        self._active_plan_id = int(pid)
        self.reload()
        self.changed.emit()

    def _save_opts(self) -> None:
        p = self._current()
        if not p:
            return
        out = self.out_file.text().strip()
        if not out:
            Toast.show_toast(self, "Informe output_filename.", 2200)
            return

        minify = bool(self.chk_minify.isChecked())
        preview = bool(self.chk_preview.isChecked())

        self._busy(True, 0)

        def job(token, report):
            self._store.update_plan(
                int(p.id),
                minify_remove_blank_lines=minify,
                output_filename=out,
                include_preview=preview,
            )
            return self._store.list_plans(self._set_id)

        w = Worker(job, user_error_message="Falha ao salvar plano.")
        w.signals.result.connect(lambda plans: (self._render(plans), self.changed.emit()))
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
