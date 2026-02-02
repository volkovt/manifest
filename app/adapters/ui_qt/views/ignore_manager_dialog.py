from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import List

from qtpy import QtCore, QtGui, QtWidgets

from app.adapters.infra.threading.worker import Worker
from app.adapters.ui_qt.widgets.neon_button import NeonButton
from app.adapters.ui_qt.widgets.neon_card import NeonCard
from app.adapters.ui_qt.widgets.neon_line_edit import NeonLineEdit
from app.adapters.ui_qt.widgets.toast import Toast
from app.adapters.infra.config.patterns import default_presets, read_gitignore_patterns
from app.core.application.ports.ignore_store_port import IgnorePattern, IgnoreKind
from app.core.application.use_cases.manage_ignores_use_cases import (
    AddIgnoreUseCase,
    DeleteIgnoreUseCase,
    GetSettingUseCase,
    ListIgnoresUseCase,
    SetIgnoreEnabledUseCase,
    UpsertSettingUseCase,
)


class IgnoreManagerDialog(QtWidgets.QDialog):
    changed = QtCore.Signal()
    delta_changed = QtCore.Signal(object)

    def __init__(
        self,
        logger: logging.Logger,
        threadpool: QtCore.QThreadPool,
        list_uc: ListIgnoresUseCase,
        add_uc: AddIgnoreUseCase,
        del_uc: DeleteIgnoreUseCase,
        enable_uc: SetIgnoreEnabledUseCase,
        get_setting_uc: GetSettingUseCase,
        set_setting_uc: UpsertSettingUseCase,
        *,
        root_dir: str | None,
        prefill_kind: str | None = None,
        prefill_pattern: str | None = None,
        prefill_batch: str | None = None,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._log = logger
        self._tp = threadpool
        self._root_dir = root_dir

        self._list_uc = list_uc
        self._add_uc = add_uc
        self._del_uc = del_uc
        self._enable_uc = enable_uc
        self._get_setting_uc = get_setting_uc
        self._set_setting_uc = set_setting_uc

        # ✅ Mantém workers vivos (corrige RUN vs DEBUG)
        self._workers: list[Worker] = []

        self._rendering = False
        self.setWindowTitle("Ignores (SQLite) — Fase 9")
        self.resize(980, 650)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setObjectName("NeonTabs")

        # ---------------- Tab Patterns ----------------
        tab_patterns = QtWidgets.QWidget()
        t1 = QtWidgets.QVBoxLayout(tab_patterns)
        t1.setContentsMargins(10, 10, 10, 10)
        t1.setSpacing(10)

        top = NeonCard()
        top_l = QtWidgets.QHBoxLayout(top)
        top_l.setContentsMargins(14, 14, 14, 14)
        top_l.setSpacing(10)

        self.search = NeonLineEdit("Buscar (pattern)…")
        self.search.textChanged.connect(self._apply_filter)

        self.kind = QtWidgets.QComboBox()
        self.kind.addItems(["exclude", "include"])
        self.kind.setObjectName("NeonCombo")

        self.pattern = NeonLineEdit("Pattern (glob)… ex: node_modules/**")

        self.btn_add = NeonButton("Adicionar")
        self.btn_add.clicked.connect(self._add_single)

        self.btn_refresh = NeonButton("Atualizar")
        self.btn_refresh.clicked.connect(self.reload)

        top_l.addWidget(self.search, 1)
        top_l.addWidget(self.kind)
        top_l.addWidget(self.pattern, 2)
        top_l.addWidget(self.btn_add)
        top_l.addWidget(self.btn_refresh)

        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Enabled", "Kind", "Pattern", "ID"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setSortingEnabled(True)

        # conecta UMA vez
        self.table.itemChanged.connect(self._on_item_changed)

        bottom = QtWidgets.QHBoxLayout()
        self.btn_delete = NeonButton("Remover selecionados")
        self.btn_delete.clicked.connect(self._delete_selected)
        bottom.addWidget(self.btn_delete)
        bottom.addStretch(1)

        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(False)
        bottom.addWidget(self.progress)

        t1.addWidget(top)
        t1.addWidget(self.table, 1)
        t1.addLayout(bottom)

        # ---------------- Tab Tools ----------------
        tab_tools = QtWidgets.QWidget()
        t2 = QtWidgets.QVBoxLayout(tab_tools)
        t2.setContentsMargins(10, 10, 10, 10)
        t2.setSpacing(10)

        tools_card = NeonCard()
        tools_l = QtWidgets.QVBoxLayout(tools_card)
        tools_l.setContentsMargins(14, 14, 14, 14)
        tools_l.setSpacing(10)

        row_settings = QtWidgets.QHBoxLayout()
        self.chk_gitignore = QtWidgets.QCheckBox("Aplicar .gitignore no cálculo (setting)")
        self.chk_gitignore.setChecked(True)
        self._load_settings_async()
        self.chk_gitignore.toggled.connect(self._toggle_gitignore)
        row_settings.addWidget(self.chk_gitignore)
        row_settings.addStretch(1)

        row_presets = QtWidgets.QHBoxLayout()
        self.btn_presets = NeonButton("Inserir presets padrão")
        self.btn_presets.clicked.connect(self._insert_presets)

        self.btn_import_gitignore = NeonButton("Importar .gitignore -> SQLite (exclude)")
        self.btn_import_gitignore.clicked.connect(self._import_gitignore)
        self.btn_import_gitignore.setEnabled(bool(self._root_dir))

        row_presets.addWidget(self.btn_presets)
        row_presets.addWidget(self.btn_import_gitignore)
        row_presets.addStretch(1)

        row_io = QtWidgets.QHBoxLayout()
        self.btn_export = NeonButton("Export JSON")
        self.btn_export.clicked.connect(self._export_json)
        self.btn_import = NeonButton("Import JSON")
        self.btn_import.clicked.connect(self._import_json)
        row_io.addWidget(self.btn_export)
        row_io.addWidget(self.btn_import)
        row_io.addStretch(1)

        batch_card = NeonCard()
        batch_l = QtWidgets.QVBoxLayout(batch_card)
        batch_l.setContentsMargins(14, 14, 14, 14)
        batch_l.setSpacing(10)

        batch_title = QtWidgets.QLabel("Adicionar em massa (1 pattern por linha)")
        batch_title.setStyleSheet("font-weight:700;")

        row_batch = QtWidgets.QHBoxLayout()
        self.batch_kind = QtWidgets.QComboBox()
        self.batch_kind.addItems(["exclude", "include"])
        self.batch_kind.setObjectName("NeonCombo")

        self.btn_batch_add = NeonButton("Adicionar em massa")
        self.btn_batch_add.clicked.connect(self._add_batch)

        row_batch.addWidget(self.batch_kind)
        row_batch.addWidget(self.btn_batch_add)
        row_batch.addStretch(1)

        self.batch_text = QtWidgets.QPlainTextEdit()
        self.batch_text.setPlaceholderText("ex:\nnode_modules/**\ndist/**\nsrc/generated/**")
        if prefill_batch:
            self.batch_text.setPlainText(prefill_batch)

        batch_l.addWidget(batch_title)
        batch_l.addLayout(row_batch)
        batch_l.addWidget(self.batch_text, 1)

        tools_l.addLayout(row_settings)
        tools_l.addLayout(row_presets)
        tools_l.addLayout(row_io)
        tools_l.addWidget(batch_card)

        t2.addWidget(tools_card, 1)

        self.tabs.addTab(tab_patterns, "Patterns")
        self.tabs.addTab(tab_tools, "Tools")
        outer.addWidget(self.tabs)

        if prefill_kind:
            self.kind.setCurrentText(prefill_kind)
        if prefill_pattern:
            self.pattern.setText(prefill_pattern)
            self.pattern.setFocus()

        self._items: List[IgnorePattern] = []
        self.reload()

        QtWidgets.QShortcut(QtGui.QKeySequence("Esc"), self, activated=self.close)

    # ---------------- Worker lifecycle ----------------
    def _start_worker(self, w: Worker) -> None:
        """
        ✅ Mantém referência forte até finished.
        Sem isso, no RUN o GC pode matar o Worker e parecer que botão "não funciona".
        """
        self._workers.append(w)

        def _cleanup() -> None:
            try:
                self._workers.remove(w)
            except ValueError:
                pass

        w.signals.finished.connect(_cleanup)
        self._tp.start(w)

    # ---------------- UI helpers ----------------
    def _apply_filter(self, text: str) -> None:
        text = (text or "").strip().lower()
        for r in range(self.table.rowCount()):
            patt = (self.table.item(r, 2).text() if self.table.item(r, 2) else "").lower()
            show = (text in patt) if text else True
            self.table.setRowHidden(r, not show)

    def _load_settings_async(self) -> None:
        def job(token, report):
            v = self._get_setting_uc.execute("use_gitignore", "1")
            return v == "1"

        w: Worker = Worker(job, user_error_message="Falha ao ler settings.")
        w.signals.result.connect(lambda ok: self.chk_gitignore.setChecked(bool(ok)))
        self._start_worker(w)

    def _set_busy(self, busy: bool, pct: int = 0) -> None:
        self.progress.setVisible(busy)
        self.progress.setValue(pct)
        self.btn_add.setEnabled(not busy)
        self.btn_delete.setEnabled(not busy)
        self.btn_refresh.setEnabled(not busy)
        self.btn_batch_add.setEnabled(not busy)

    def reload(self) -> None:
        self._set_busy(True, 0)

        def job(token, report):
            report(10, "Lendo SQLite…")
            res = self._list_uc.execute()
            report(100, "OK")
            return res.items

        w: Worker = Worker(job, user_error_message="Falha ao carregar ignores.")
        w.signals.progress.connect(lambda pct, msg: self._set_busy(True, pct))
        w.signals.error.connect(lambda umsg, details: self._show_error(umsg, details))
        w.signals.result.connect(self._on_loaded)
        w.signals.finished.connect(lambda: self._set_busy(False, 0))
        self._start_worker(w)

    def _on_loaded(self, items: List[IgnorePattern]) -> None:
        self._items = items
        self._render(items)
        self.changed.emit()

    def _render(self, items: List[IgnorePattern]) -> None:
        self._rendering = True
        self.table.blockSignals(True)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)

        for it in items:
            row = self.table.rowCount()
            self.table.insertRow(row)

            chk = QtWidgets.QTableWidgetItem()
            chk.setFlags(
                chk.flags()
                | QtCore.Qt.ItemIsUserCheckable
                | QtCore.Qt.ItemIsEnabled
                | QtCore.Qt.ItemIsSelectable
            )
            chk.setCheckState(QtCore.Qt.Checked if it.enabled else QtCore.Qt.Unchecked)
            chk.setData(QtCore.Qt.UserRole, it.id)

            kind = QtWidgets.QTableWidgetItem(it.kind)
            patt = QtWidgets.QTableWidgetItem(it.pattern)
            pid = QtWidgets.QTableWidgetItem(str(it.id))

            self.table.setItem(row, 0, chk)
            self.table.setItem(row, 1, kind)
            self.table.setItem(row, 2, patt)
            self.table.setItem(row, 3, pid)

        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()
        self.table.blockSignals(False)
        self._rendering = False
        self._apply_filter(self.search.text())

    def _add_single(self) -> None:
        kind: IgnoreKind = "exclude" if self.kind.currentText() == "exclude" else "include"
        pattern = self.pattern.text().strip()
        if not pattern:
            Toast.show_toast(self, "Informe um pattern.", 2200)
            return

        self._set_busy(True, 0)

        def job(token, report):
            report(20, "Salvando…")
            self._add_uc.execute(kind, pattern, enabled=True)
            report(80, "Recarregando…")
            return self._list_uc.execute().items

        w: Worker = Worker(job, user_error_message="Falha ao adicionar ignore.")
        w.signals.progress.connect(lambda pct, msg: self._set_busy(True, pct))
        w.signals.error.connect(lambda umsg, details: self._show_error(umsg, details))
        w.signals.result.connect(self._on_loaded)
        w.signals.finished.connect(lambda: self._set_busy(False, 0))
        self._start_worker(w)

        self.delta_changed.emit({
            "type": "ignore_delta",
            "op": "add",
            "items": [{"kind": kind, "pattern": pattern, "enabled": True}],
        })

        self.pattern.setText("")

    def _add_batch(self) -> None:
        kind: IgnoreKind = "exclude" if self.batch_kind.currentText() == "exclude" else "include"
        raw = self.batch_text.toPlainText().splitlines()
        pats = [ln.strip() for ln in raw if ln.strip()]
        if not pats:
            Toast.show_toast(self, "Cole patterns (1 por linha).", 2200)
            return

        self._set_busy(True, 0)

        def job(token, report):
            total = max(1, len(pats))
            for i, pat in enumerate(pats):
                if token.is_canceled():
                    break
                self._add_uc.execute(kind, pat, enabled=True)
                if i % 5 == 0 or i == total - 1:
                    report(int((i + 1) * 70 / total), f"Adicionando… {i+1}/{total}")
            report(90, "Recarregando…")
            return self._list_uc.execute().items

        w: Worker = Worker(job, user_error_message="Falha ao adicionar em massa.")
        w.signals.progress.connect(lambda pct, msg: self._set_busy(True, pct))
        w.signals.error.connect(lambda umsg, details: self._show_error(umsg, details))
        w.signals.result.connect(self._on_loaded)
        w.signals.finished.connect(lambda: self._set_busy(False, 0))

        self._start_worker(w)

        self.delta_changed.emit({
            "type": "ignore_delta",
            "op": "add_many",
            "items": [{"kind": kind, "pattern": p, "enabled": True} for p in pats],
        })

    def _delete_selected(self) -> None:
        ids: List[int] = []
        for idx in self.table.selectionModel().selectedRows():
            rid = int(self.table.item(idx.row(), 3).text())
            ids.append(rid)
        if not ids:
            Toast.show_toast(self, "Selecione linhas.", 2200)
            return

        self._set_busy(True, 0)

        def job(token, report):
            total = max(1, len(ids))
            for i, pid in enumerate(ids):
                if token.is_canceled():
                    break
                self._del_uc.execute(pid)
                report(int((i + 1) * 70 / total), f"Removendo… {i+1}/{total}")
            report(90, "Recarregando…")
            return self._list_uc.execute().items

        w: Worker = Worker(job, user_error_message="Falha ao remover.")
        w.signals.progress.connect(lambda pct, msg: self._set_busy(True, pct))
        w.signals.error.connect(lambda umsg, details: self._show_error(umsg, details))
        w.signals.result.connect(self._on_loaded)
        w.signals.finished.connect(lambda: self._set_busy(False, 0))
        self._start_worker(w)

        removed = []
        for idx in self.table.selectionModel().selectedRows():
            rid = int(self.table.item(idx.row(), 3).text())
            kind = self.table.item(idx.row(), 1).text()
            pat = self.table.item(idx.row(), 2).text()
            removed.append({"id": rid, "kind": kind, "pattern": pat})

        self.delta_changed.emit({
            "type": "ignore_delta",
            "op": "remove_many",
            "items": removed,
        })

    def _on_item_changed(self, item: QtWidgets.QTableWidgetItem) -> None:
        if self._rendering:
            return
        if item.column() != 0:
            return

        pid = int(item.data(QtCore.Qt.UserRole))
        enabled = item.checkState() == QtCore.Qt.Checked

        def job(token, report):
            self._enable_uc.execute(pid, enabled)
            return self._list_uc.execute().items

        w: Worker = Worker(job, user_error_message="Falha ao atualizar enabled.")
        w.signals.result.connect(self._on_loaded)
        w.signals.error.connect(lambda umsg, details: self._show_error(umsg, details))

        kind = self.table.item(item.row(), 1).text()
        pat = self.table.item(item.row(), 2).text()

        self.delta_changed.emit({
            "type": "ignore_delta",
            "op": "toggle_enabled",
            "items": [{"id": pid, "kind": kind, "pattern": pat, "enabled": enabled}],
        })

        self._start_worker(w)

    def _toggle_gitignore(self, checked: bool) -> None:
        def job(token, report):
            self._set_setting_uc.execute("use_gitignore", "1" if checked else "0")
            return True

        w: Worker = Worker(job, user_error_message="Falha ao salvar setting.")
        w.signals.result.connect(lambda _: self.changed.emit())
        w.signals.error.connect(lambda umsg, details: self._show_error(umsg, details))
        self._start_worker(w)

    def _insert_presets(self) -> None:
        presets = default_presets()
        self._set_busy(True, 0)

        def job(token, report):
            total = max(1, len(presets))
            for i, pat in enumerate(presets):
                if token.is_canceled():
                    break
                self._add_uc.execute("exclude", pat, enabled=True)
                if i % 5 == 0 or i == total - 1:
                    report(int((i + 1) * 70 / total), f"Inserindo… {i+1}/{total}")
            return self._list_uc.execute().items

        w: Worker = Worker(job, user_error_message="Falha ao inserir presets.")
        w.signals.progress.connect(lambda pct, msg: self._set_busy(True, pct))
        w.signals.result.connect(self._on_loaded)
        w.signals.error.connect(lambda umsg, details: self._show_error(umsg, details))
        w.signals.finished.connect(lambda: self._set_busy(False, 0))
        self._start_worker(w)

        self.delta_changed.emit({
            "type": "ignore_delta",
            "op": "add_many",
            "items": [{"kind": "exclude", "pattern": p, "enabled": True} for p in presets],
        })

    def _import_gitignore(self) -> None:
        if not self._root_dir:
            Toast.show_toast(self, "Selecione um repositório primeiro.", 2200)
            return

        pats = read_gitignore_patterns(self._root_dir)
        if not pats:
            Toast.show_toast(self, ".gitignore vazio ou inexistente.", 2200)
            return

        self._set_busy(True, 0)

        def job(token, report):
            total = max(1, len(pats))
            for i, pat in enumerate(pats):
                if token.is_canceled():
                    break
                self._add_uc.execute("exclude", pat, enabled=True)
                if i % 10 == 0 or i == total - 1:
                    report(int((i + 1) * 70 / total), f"Importando… {i+1}/{total}")
            return self._list_uc.execute().items

        w: Worker = Worker(job, user_error_message="Falha ao importar .gitignore.")
        w.signals.progress.connect(lambda pct, msg: self._set_busy(True, pct))
        w.signals.result.connect(self._on_loaded)
        w.signals.error.connect(lambda umsg, details: self._show_error(umsg, details))
        w.signals.finished.connect(lambda: self._set_busy(False, 0))
        self._start_worker(w)

    def _export_json(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export JSON", "ignores.json", "JSON (*.json)")
        if not path:
            return

        def job(token, report):
            items = self._list_uc.execute().items
            payload = [{"kind": it.kind, "pattern": it.pattern, "enabled": it.enabled} for it in items]
            Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            return True

        w: Worker = Worker(job, user_error_message="Falha ao exportar JSON.")
        w.signals.result.connect(lambda _: Toast.show_toast(self, "Exportado.", 2000))
        w.signals.error.connect(lambda umsg, details: self._show_error(umsg, details))
        self._start_worker(w)

    def _import_json(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import JSON", "", "JSON (*.json)")
        if not path:
            return

        self._set_busy(True, 0)

        def job(token, report):
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, list):
                raise ValueError("JSON deve ser lista")
            total = max(1, len(data))
            for i, row in enumerate(data):
                if token.is_canceled():
                    break
                kind = "exclude" if str(row.get("kind", "exclude")) == "exclude" else "include"
                pattern = str(row.get("pattern", "")).strip()
                enabled = bool(row.get("enabled", True))
                if pattern:
                    self._add_uc.execute(kind, pattern, enabled=enabled)
                if i % 10 == 0 or i == total - 1:
                    report(int((i + 1) * 70 / total), f"Importando… {i+1}/{total}")
            return self._list_uc.execute().items

        w: Worker = Worker(job, user_error_message="Falha ao importar JSON.")
        w.signals.progress.connect(lambda pct, msg: self._set_busy(True, pct))
        w.signals.result.connect(self._on_loaded)
        w.signals.error.connect(lambda umsg, details: self._show_error(umsg, details))
        w.signals.finished.connect(lambda: self._set_busy(False, 0))
        self._start_worker(w)

    def _show_error(self, user_msg: str, details: str) -> None:
        self._log.error("%s\n%s", user_msg, details)
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Critical)
        box.setWindowTitle("Erro")
        box.setText(user_msg)
        box.setDetailedText(details)
        box.exec()
