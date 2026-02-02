from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any, Dict, List, Set, Tuple

from qtpy import QtCore, QtGui, QtWidgets

from app.adapters.infra.threading.worker import Worker
from app.adapters.ui_qt.controllers.main_controller import (
    MainController,
    ROLE_EXCLUDED,
    ROLE_IS_DIR,
    ROLE_REL_PATH,
    ROLE_SIZE,
)
from app.adapters.ui_qt.widgets.neon_button import NeonButton
from app.adapters.ui_qt.widgets.neon_card import NeonCard
from app.adapters.ui_qt.widgets.neon_line_edit import NeonLineEdit
from app.adapters.ui_qt.widgets.toast import Toast
from app.adapters.ui_qt.widgets.tree_filter_proxy import TreeFilterProxyModel, ROLE_HAS_VISIBLE_DESC
from app.adapters.ui_qt.widgets.dev_panel import DevPanel
from app.adapters.ui_qt.views.ignore_manager_dialog import IgnoreManagerDialog


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, logger: logging.Logger) -> None:
        super().__init__()
        self._log = logger
        self._tp = QtCore.QThreadPool.globalInstance()
        self._controller = MainController(logger, self._tp, self)

        # ✅ mantém workers vivos (anti RUN-vs-DEBUG)
        self._workers: list[Worker] = []

        self._open_dialogs: list[QtWidgets.QDialog] = []
        self._recompute_worker: Worker | None = None
        self._recompute_debounce = QtCore.QTimer(self)
        self._recompute_debounce.setSingleShot(True)
        self._recompute_debounce.setInterval(180)
        self._recompute_debounce.timeout.connect(self._start_recompute_async)

        # cache incremental
        self._excluded_set: Set[str] = set()
        self._visible_dir_set: Set[str] = set()
        self._item_by_rel: Dict[str, QtGui.QStandardItem] = {}
        self._visible_counts: dict[str, int] = {}  # dir -> count de arquivos visíveis
        self._all_files: list[str] = []  # lista de files rel_path (sem dirs)

        self._pending_delta: dict | None = None

        self._apply_timer = QtCore.QTimer(self)
        self._apply_timer.setSingleShot(True)
        self._apply_timer.timeout.connect(self._apply_next_chunk)
        self._apply_queue: List[str] = []
        self._apply_batch_size = 1600
        self._applying = False

        # ✅ tree build async/chunk
        self._tree_build_worker: Worker | None = None
        self._tree_build_timer = QtCore.QTimer(self)
        self._tree_build_timer.setSingleShot(True)
        self._tree_build_timer.timeout.connect(self._tree_build_apply_chunk)
        self._tree_build_ctx: dict | None = None

        self.setWindowTitle("Manifesto Neon Hex — Fase 9.6 (No-Freeze Hardening)")
        self.resize(1420, 860)

        root = QtWidgets.QWidget()
        self.setCentralWidget(root)
        outer = QtWidgets.QVBoxLayout(root)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(12)

        header = QtWidgets.QHBoxLayout()
        header.setSpacing(10)

        title_box = QtWidgets.QVBoxLayout()
        title = QtWidgets.QLabel("Manifesto Neon Hex")
        title.setObjectName("Title")
        subtitle = QtWidgets.QLabel(
            "Fase 9.6: Anti-freeze hardening — workers com referência forte + build de árvore em background/chunks."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        title_box.addWidget(title)
        title_box.addWidget(subtitle)

        # --- Plan selector ---
        self.cmb_plan = QtWidgets.QComboBox()
        self.cmb_plan.setObjectName("NeonCombo")
        self.cmb_plan.setMinimumWidth(180)
        self.cmb_plan.currentIndexChanged.connect(self._on_plan_changed)

        self.btn_plans = NeonButton("Planos")
        self.btn_plans.setFixedWidth(90)
        self.btn_plans.clicked.connect(self._open_plans_dialog)

        header.addWidget(self.cmb_plan)
        header.addWidget(self.btn_plans)

        # --- Profile/Set selectors ---
        self.cmb_profile = QtWidgets.QComboBox()
        self.cmb_profile.setObjectName("NeonCombo")
        self.cmb_profile.setMinimumWidth(160)

        self.cmb_set = QtWidgets.QComboBox()
        self.cmb_set.setObjectName("NeonCombo")
        self.cmb_set.setMinimumWidth(180)

        self.btn_manage_ps = NeonButton("Perfis")
        self.btn_manage_ps.setFixedWidth(90)
        self.btn_manage_ps.clicked.connect(self._open_profiles_sets)

        self.cmb_profile.currentIndexChanged.connect(self._on_profile_changed)
        self.cmb_set.currentIndexChanged.connect(self._on_set_changed)

        header.addWidget(self.cmb_profile)
        header.addWidget(self.cmb_set)
        header.addWidget(self.btn_manage_ps)

        self.btn_ignores = NeonButton("Ignores")
        self.btn_ignores.setFixedWidth(110)
        self.btn_ignores.clicked.connect(lambda: self._open_ignores_dialog())

        self.btn_dev = NeonButton("DEV")
        self.btn_dev.setFixedWidth(80)

        header.addLayout(title_box, 1)
        header.addWidget(self.btn_ignores)
        header.addWidget(self.btn_dev)

        outer.addLayout(header)

        # ✅ DevPanel agora não trava lendo log
        self.dev = DevPanel(self._log, self._tp)
        outer.addWidget(self.dev)
        self.btn_dev.clicked.connect(self.dev.toggle)

        body = QtWidgets.QHBoxLayout()
        body.setSpacing(12)

        left = NeonCard()
        left_l = QtWidgets.QVBoxLayout(left)
        left_l.setContentsMargins(14, 14, 14, 14)
        left_l.setSpacing(10)

        row_repo = QtWidgets.QHBoxLayout()
        self.repo_path = NeonLineEdit("Caminho do repositório…")
        self.repo_path.setReadOnly(True)
        self.btn_pick = NeonButton("Selecionar")
        self.btn_pick.clicked.connect(lambda: self._controller.pick_repository(self))
        self.btn_cancel = NeonButton("Cancelar")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._controller.cancel_active)
        row_repo.addWidget(self.repo_path, 1)
        row_repo.addWidget(self.btn_pick)
        row_repo.addWidget(self.btn_cancel)

        row_filter = QtWidgets.QHBoxLayout()
        self.filter_text = NeonLineEdit("Filtro (texto)…")
        self.chk_regex = QtWidgets.QCheckBox("Regex")
        self.filter_text.textChanged.connect(self._apply_tree_filter)
        self.chk_regex.toggled.connect(self._apply_tree_filter)
        row_filter.addWidget(self.filter_text, 1)
        row_filter.addWidget(self.chk_regex)

        row_view = QtWidgets.QHBoxLayout()
        self.chk_show_excluded = QtWidgets.QCheckBox("Mostrar excluídos")
        self.chk_show_excluded.setChecked(False)
        self.chk_show_excluded.toggled.connect(self._toggle_show_excluded)

        self.chk_hide_empty_dirs = QtWidgets.QCheckBox("Ocultar dirs vazios")
        self.chk_hide_empty_dirs.setChecked(True)
        self.chk_hide_empty_dirs.toggled.connect(self._toggle_hide_empty_dirs)

        self.lbl_status = QtWidgets.QLabel("—")
        self.lbl_status.setStyleSheet("color: rgba(234,242,255,0.65);")
        self.lbl_status.setWordWrap(True)

        row_view.addWidget(self.chk_show_excluded)
        row_view.addWidget(self.chk_hide_empty_dirs)
        row_view.addStretch(1)
        row_view.addWidget(self.lbl_status)

        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(False)

        self._source_model = QtGui.QStandardItemModel()
        self._proxy = TreeFilterProxyModel(self)
        self._proxy.setSourceModel(self._source_model)
        self._proxy.set_hide_excluded(True)
        self._proxy.set_hide_empty_dirs(True)

        self.tree = QtWidgets.QTreeView()
        self.tree.setHeaderHidden(True)
        self.tree.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.tree.setModel(self._proxy)
        self.tree.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._open_tree_menu)
        self.tree.selectionModel().selectionChanged.connect(lambda *_: self._update_explain())

        left_l.addLayout(row_repo)
        left_l.addLayout(row_filter)
        left_l.addLayout(row_view)
        left_l.addWidget(self.progress)
        left_l.addWidget(self.tree, 1)

        right = NeonCard()
        right_l = QtWidgets.QVBoxLayout(right)
        right_l.setContentsMargins(14, 14, 14, 14)
        right_l.setSpacing(10)

        row_out = QtWidgets.QHBoxLayout()
        self.btn_generate = NeonButton("Gerar manifesto.md")
        self.btn_generate.setEnabled(False)
        self.btn_generate.clicked.connect(self._generate)

        self.output_dir = NeonLineEdit("Saída (vazio = salvar no repo)…")
        self.btn_pick_out = NeonButton("Pasta…")
        self.btn_pick_out.setEnabled(False)
        self.btn_pick_out.clicked.connect(self._pick_output_dir)

        row_out.addWidget(self.btn_generate)
        row_out.addWidget(self.output_dir, 1)
        row_out.addWidget(self.btn_pick_out)

        self.metrics = QtWidgets.QLabel("Nenhum repositório carregado.")
        self.metrics.setWordWrap(True)

        self.explain = QtWidgets.QLabel("Selecione um item para ver o motivo (Explain Exclusion).")
        self.explain.setWordWrap(True)
        self.explain.setStyleSheet("color: rgba(234,242,255,0.80);")

        self.preview = QtWidgets.QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Preview do manifesto…")

        right_l.addLayout(row_out)
        right_l.addWidget(self.metrics)
        right_l.addWidget(self.explain)
        right_l.addWidget(self.preview, 1)

        body.addWidget(left, 3)
        body.addWidget(right, 2)
        outer.addLayout(body, 1)

        self.status = QtWidgets.QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage("Pronto.")

        self._controller.state_changed.connect(self._refresh)
        self._controller.ignores_changed.connect(self._schedule_recompute)
        self._controller.settings_changed.connect(self._schedule_recompute)

        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+O"), self, activated=lambda: self._controller.pick_repository(self))
        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+G"), self, activated=self._generate)
        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+D"), self, activated=self.dev.toggle)
        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+I"), self, activated=lambda: self._open_ignores_dialog())

        self._reload_profiles_sets_async()
        self._reload_plans_async()

    # ---------------- worker lifecycle ----------------
    def _start_worker(self, w: Worker) -> None:
        self._workers.append(w)

        def _cleanup() -> None:
            try:
                self._workers.remove(w)
            except ValueError:
                pass

        w.signals.finished.connect(_cleanup)
        self._tp.start(w)

    # ---------------- dialogs ----------------
    def _open_plans_dialog(self) -> None:
        from app.adapters.ui_qt.views.plans_dialog import PlansDialog

        def job(token, report):
            set_id = self._controller._store.get_active_set_id()
            self._controller._store.ensure_default_plan_for_set(set_id)
            active_plan_id = self._controller._store.get_active_plan_id()
            return set_id, active_plan_id

        w = Worker(job, user_error_message="Falha ao abrir planos.")
        w.signals.result.connect(lambda tup: self._show_plans_dialog(tup[0], tup[1]))
        w.signals.error.connect(lambda um, det: self._show_recompute_error(um, det))
        self._start_worker(w)

    def _show_plans_dialog(self, set_id: int, active_plan_id: int) -> None:
        from app.adapters.ui_qt.views.plans_dialog import PlansDialog

        dlg = PlansDialog(
            self._log,
            self._tp,
            self._controller._store,
            set_id=int(set_id),
            active_plan_id=int(active_plan_id),
            parent=self,
        )
        dlg.changed.connect(self._reload_plans_async)
        dlg.setModal(True)
        dlg.show()

    def _reload_plans_async(self) -> None:
        def job(token, report):
            set_id = self._controller._store.get_active_set_id()
            self._controller._store.ensure_default_plan_for_set(set_id)
            plans = self._controller._store.list_plans(set_id)
            active_plan_id = self._controller._store.get_active_plan_id()
            return plans, active_plan_id

        w = Worker(job, user_error_message="Falha ao carregar planos.")
        w.signals.result.connect(lambda res: self._apply_plans_to_ui(res[0], res[1]))
        w.signals.error.connect(lambda um, det: self._show_recompute_error(um, det))
        self._start_worker(w)

    def _apply_plans_to_ui(self, plans, active_plan_id: int) -> None:
        self.cmb_plan.blockSignals(True)
        self.cmb_plan.clear()
        active_idx = 0
        for i, p in enumerate(plans):
            self.cmb_plan.addItem(p.name, int(p.id))
            if int(p.id) == int(active_plan_id):
                active_idx = i
        if self.cmb_plan.count() > 0:
            self.cmb_plan.setCurrentIndex(min(active_idx, self.cmb_plan.count() - 1))
        self.cmb_plan.blockSignals(False)

    def _on_plan_changed(self, _idx: int) -> None:
        pid = int(self.cmb_plan.currentData() or 0)
        if pid <= 0:
            return

        def job(token, report):
            self._controller._store.set_active_plan_id(pid)
            return True

        w = Worker(job, user_error_message="Falha ao selecionar plano.")
        w.signals.error.connect(lambda um, det: self._show_recompute_error(um, det))
        self._start_worker(w)

    def _on_profile_changed(self, _idx: int) -> None:
        pid = int(self.cmb_profile.currentData() or 0)
        if pid <= 0:
            return

        def job(token, report):
            self._controller.set_active_profile_and_first_set_sync(pid)
            active_profile_id = self._controller._store.get_active_profile_id()
            active_set_id = self._controller._store.get_active_set_id()
            sets = self._controller._store.list_sets(active_profile_id)
            return {
                "active_profile_id": active_profile_id,
                "active_set_id": active_set_id,
                "sets": [{"id": s.id, "name": s.name, "profile_id": s.profile_id} for s in sets],
            }

        w = Worker(job, user_error_message="Falha ao trocar perfil.")
        w.signals.result.connect(lambda d: self._apply_sets_only(d))
        w.signals.error.connect(lambda um, det: self._show_recompute_error(um, det))
        self._start_worker(w)

    def _apply_sets_only(self, data: dict) -> None:
        sets = data.get("sets", [])
        aset = int(data.get("active_set_id") or 0)

        self.cmb_set.blockSignals(True)
        self.cmb_set.clear()
        as_index = 0
        for i, s in enumerate(sets):
            self.cmb_set.addItem(s["name"], int(s["id"]))
            if int(s["id"]) == aset:
                as_index = i
        if self.cmb_set.count() > 0:
            self.cmb_set.setCurrentIndex(min(as_index, self.cmb_set.count() - 1))
        self.cmb_set.blockSignals(False)

        self._controller.refresh_sqlite_ignores_async()
        self._reload_plans_async()

    def _on_set_changed(self, _idx: int) -> None:
        sid = int(self.cmb_set.currentData() or 0)
        if sid <= 0:
            return

        def job(token, report):
            self._controller.set_active_set_sync(sid)
            return True

        w = Worker(job, user_error_message="Falha ao trocar conjunto.")
        w.signals.result.connect(lambda _: (self._controller.refresh_sqlite_ignores_async(), self._reload_plans_async()))
        w.signals.error.connect(lambda um, det: self._show_recompute_error(um, det))
        self._start_worker(w)

    def _open_profiles_sets(self) -> None:
        from app.adapters.ui_qt.views.profiles_sets_dialog import ProfilesSetsDialog

        dlg = ProfilesSetsDialog(self._log, self._tp, self._controller, parent=self)
        dlg.changed.connect(self._reload_profiles_sets_async)
        dlg.setModal(True)
        dlg.show()

    def _reload_profiles_sets_async(self) -> None:
        def job(token, report):
            profiles = self._controller._store.list_profiles()
            active_profile_id = self._controller._store.get_active_profile_id()
            active_set_id = self._controller._store.get_active_set_id()
            sets = self._controller._store.list_sets(active_profile_id)
            return {
                "profiles": [{"id": p.id, "name": p.name} for p in profiles],
                "active_profile_id": active_profile_id,
                "sets": [{"id": s.id, "name": s.name, "profile_id": s.profile_id} for s in sets],
                "active_set_id": active_set_id,
            }

        w = Worker(job, user_error_message="Falha ao carregar perfis/conjuntos.")
        w.signals.result.connect(self._apply_profiles_sets_to_ui)
        w.signals.error.connect(lambda um, det: self._show_recompute_error(um, det))
        self._start_worker(w)

    def _apply_profiles_sets_to_ui(self, data: dict) -> None:
        profiles = data.get("profiles", [])
        sets = data.get("sets", [])
        ap = int(data.get("active_profile_id") or 0)
        aset = int(data.get("active_set_id") or 0)

        self.cmb_profile.blockSignals(True)
        self.cmb_profile.clear()
        ap_index = 0
        for i, p in enumerate(profiles):
            self.cmb_profile.addItem(p["name"], int(p["id"]))
            if int(p["id"]) == ap:
                ap_index = i
        self.cmb_profile.setCurrentIndex(ap_index)
        self.cmb_profile.blockSignals(False)

        self.cmb_set.blockSignals(True)
        self.cmb_set.clear()
        as_index = 0
        for i, s in enumerate(sets):
            self.cmb_set.addItem(s["name"], int(s["id"]))
            if int(s["id"]) == aset:
                as_index = i
        if self.cmb_set.count() > 0:
            self.cmb_set.setCurrentIndex(min(as_index, self.cmb_set.count() - 1))
        self.cmb_set.blockSignals(False)

        self._controller.refresh_sqlite_ignores_async()
        self._reload_plans_async()

    # ---------------- ignores dialog ----------------
    def _open_ignores_dialog(
        self,
        prefill_kind: str | None = None,
        prefill_pattern: str | None = None,
        prefill_batch: str | None = None,
    ) -> None:
        dlg = IgnoreManagerDialog(
            logger=self._log,
            threadpool=self._tp,
            list_uc=self._controller.ign_list_uc,
            add_uc=self._controller.ign_add_uc,
            del_uc=self._controller.ign_del_uc,
            enable_uc=self._controller.ign_enable_uc,
            get_setting_uc=self._controller.get_setting_uc,
            set_setting_uc=self._controller.set_setting_uc,
            root_dir=self._controller.root_dir,
            prefill_kind=prefill_kind,
            prefill_pattern=prefill_pattern,
            prefill_batch=prefill_batch,
            parent=self,
        )
        dlg.changed.connect(lambda: self._controller.refresh_sqlite_ignores_async())
        dlg.delta_changed.connect(self._on_ignores_delta)
        self._open_dialogs.append(dlg)

        def _cleanup(_=0) -> None:
            try:
                self._open_dialogs.remove(dlg)
            except ValueError:
                pass

        dlg.finished.connect(_cleanup)
        dlg.setModal(True)
        dlg.show()

    def _on_ignores_delta(self, delta: object) -> None:
        if not isinstance(delta, dict):
            self._schedule_recompute()
            return
        self._pending_delta = delta
        self._recompute_debounce.start()

    # ---------------- view options ----------------
    def _toggle_show_excluded(self, checked: bool) -> None:
        self._proxy.set_hide_excluded(not checked)
        self._proxy.invalidateFilter()

    def _toggle_hide_empty_dirs(self, checked: bool) -> None:
        self._proxy.set_hide_empty_dirs(bool(checked))
        self._proxy.invalidateFilter()

    def _apply_tree_filter(self) -> None:
        text = self.filter_text.text().strip()
        if not text:
            self._proxy.setFilterRegularExpression(QtCore.QRegularExpression(""))
            return
        if self.chk_regex.isChecked():
            rx = QtCore.QRegularExpression(text)
        else:
            rx = QtCore.QRegularExpression(QtCore.QRegularExpression.escape(text))
        self._proxy.setFilterRegularExpression(rx)

    # ---------------- actions ----------------
    def _pick_output_dir(self) -> None:
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "Selecione a pasta de saída")
        if path:
            self.output_dir.setText(path)

    def _generate(self) -> None:
        out_dir = self.output_dir.text().strip() or None
        self._controller.generate_manifest_async(self, out_dir)

    def _selected_rel_paths(self) -> List[str]:
        out: list[str] = []
        sm = self.tree.selectionModel()
        if sm is None:
            return out
        for idx in sm.selectedIndexes():
            src = self._proxy.mapToSource(idx)
            item = self._source_model.itemFromIndex(src)
            if item is None:
                continue
            rel = str(item.data(ROLE_REL_PATH) or "")
            if rel:
                out.append(rel.replace("\\", "/"))
        seen = set()
        ded = []
        for r in out:
            if r not in seen:
                seen.add(r)
                ded.append(r)
        return ded

    def _open_tree_menu(self, pos: QtCore.QPoint) -> None:
        idx = self.tree.indexAt(pos)
        if not idx.isValid():
            return
        sel = self._selected_rel_paths()
        if not sel:
            return
        menu = QtWidgets.QMenu(self)
        act_add_one = menu.addAction("Adicionar aos ignores…")
        act_add_many = menu.addAction("Adicionar seleção aos ignores…")
        act = menu.exec(self.tree.viewport().mapToGlobal(pos))
        if act == act_add_one:
            if len(sel) == 1:
                self._open_ignores_dialog(prefill_kind="exclude", prefill_pattern=self._as_ignore_pattern(sel[0]))
            else:
                self._open_ignores_dialog(
                    prefill_kind="exclude",
                    prefill_batch="\n".join([self._as_ignore_pattern(p) for p in sel]),
                )
        elif act == act_add_many:
            self._open_ignores_dialog(
                prefill_kind="exclude",
                prefill_batch="\n".join([self._as_ignore_pattern(p) for p in sel]),
            )

    def _as_ignore_pattern(self, rel: str) -> str:
        rel = rel.replace("\\", "/")
        if rel.endswith("/"):
            return rel + "**"
        return rel

    def _update_explain(self) -> None:
        sel = self._selected_rel_paths()
        if not sel:
            self.explain.setText("Selecione um item para ver o motivo (Explain Exclusion).")
            return
        rel = sel[0].rstrip("/")
        msg = self._controller.explain_exclusion(rel)
        self.explain.setText(f"`{rel}` → {msg}")

    # ---------------- refresh ----------------
    def _refresh(self) -> None:
        st = self._controller.get_state()
        self.progress.setVisible(st.busy)
        self.btn_cancel.setEnabled(st.busy)
        self.progress.setValue(st.progress_pct)
        self.status.showMessage(st.progress_msg or ("Ocupado…" if st.busy else "Pronto."))

        self.dev.set_info(
            f"ThreadPool: active={QtCore.QThreadPool.globalInstance().activeThreadCount()} "
            f"| max={QtCore.QThreadPool.globalInstance().maxThreadCount()} "
            f"| busy={st.busy} | progress={st.progress_pct}%"
        )

        if st.root_dir:
            self.repo_path.setText(st.root_dir)
            self.btn_generate.setEnabled(True)
            self.btn_pick_out.setEnabled(True)

            # ✅ build de árvore agora é async/chunked
            if self._source_model.rowCount() == 0 and self._tree_build_worker is None and self._tree_build_ctx is None:
                self._build_tree_async(self._controller.nodes)
            else:
                self._schedule_recompute()

        metrics = (
            f"Incluídos: {st.included_count}\n"
            f"SQLite excludes: {st.sqlite_excludes} | SQLite includes: {st.sqlite_includes}"
        )
        if st.last_manifest:
            metrics += (
                f"\nÚltimo manifesto: {st.last_manifest.output_path}"
                f"\nArquivos: {st.last_manifest.file_count} | chars: {st.last_manifest.total_chars} | tokens~: {st.last_manifest.est_tokens}"
            )
            self.preview.setPlainText(st.last_manifest.preview)
        self.metrics.setText(metrics)
        self._update_explain()

    # ---------------- Tree build (async + chunk) ----------------
    def _build_tree_async(self, nodes) -> None:
        if self._tree_build_worker is not None:
            self._tree_build_worker.cancel()

        self.lbl_status.setText("Montando árvore… (background)")
        nodes_snapshot = list(nodes)

        def job(token, report):
            # pré-processamento pesado (sort) em background
            report(10, "Ordenando nós…")
            nodes_sorted = sorted(nodes_snapshot, key=lambda n: (n.rel_path.count("/"), n.rel_path))
            flat = []
            for i, n in enumerate(nodes_sorted):
                if token.is_canceled():
                    break
                rel = (n.rel_path or "").replace("\\", "/")
                is_dir = n.is_dir or rel.endswith("/")
                rel_norm = rel.rstrip("/") if is_dir else rel
                if not rel_norm:
                    continue
                flat.append((rel_norm, bool(is_dir), int(n.size_bytes)))
                if i % 4000 == 0 and i > 0:
                    report(10 + int(i * 40 / max(1, len(nodes_sorted))), f"Preparando… {i}/{len(nodes_sorted)}")
            all_files = [
                (n.rel_path or "").replace("\\", "/").rstrip("/")
                for n in nodes_snapshot
                if not (n.is_dir or (n.rel_path or "").endswith("/"))
            ]
            return flat, all_files

        w = Worker(job, user_error_message="Falha ao montar árvore.")
        self._tree_build_worker = w
        w.signals.progress.connect(lambda pct, msg: self.lbl_status.setText(msg))
        w.signals.error.connect(lambda um, det: self._show_recompute_error(um, det))
        w.signals.result.connect(self._tree_build_begin_apply)
        w.signals.finished.connect(lambda: setattr(self, "_tree_build_worker", None))
        self._start_worker(w)

    def _tree_build_begin_apply(self, payload) -> None:
        flat, all_files = payload
        self._all_files = list(all_files)

        self._source_model.clear()
        self._item_by_rel.clear()

        root_item = self._source_model.invisibleRootItem()
        dir_items: dict[str, QtGui.QStandardItem] = {"": root_item}

        self._tree_build_ctx = {
            "flat": flat,
            "i": 0,
            "dir_items": dir_items,
            "root_item": root_item,
            "chunk": 2200,
        }

        self.lbl_status.setText(f"Aplicando árvore… 0/{len(flat)}")
        self._tree_build_timer.start(0)

    def _tree_build_apply_chunk(self) -> None:
        ctx = self._tree_build_ctx
        if not ctx:
            return

        flat = ctx["flat"]
        i = ctx["i"]
        chunk = ctx["chunk"]
        dir_items = ctx["dir_items"]
        root_item = ctx["root_item"]

        end = min(len(flat), i + chunk)

        for k in range(i, end):
            rel_norm, is_dir, size_bytes = flat[k]
            parts = rel_norm.split("/") if rel_norm else []
            if not parts:
                continue

            cur = ""
            for p in parts[:-1]:
                cur = f"{cur}/{p}" if cur else p
                if cur not in dir_items:
                    it = QtGui.QStandardItem(p + "/")
                    it.setData(cur + "/", ROLE_REL_PATH)
                    it.setData(True, ROLE_IS_DIR)
                    it.setData(0, ROLE_SIZE)
                    it.setData(False, ROLE_EXCLUDED)
                    it.setData(True, ROLE_HAS_VISIBLE_DESC)
                    parent = dir_items.get("/".join(cur.split("/")[:-1]), root_item)
                    parent.appendRow(it)
                    dir_items[cur] = it
                    self._item_by_rel[cur + "/"] = it

            parent_dir = "/".join(parts[:-1])
            parent_item = dir_items.get(parent_dir, root_item)
            name = parts[-1]

            if is_dir:
                if rel_norm not in dir_items:
                    it = QtGui.QStandardItem(name + "/")
                    it.setData(rel_norm + "/", ROLE_REL_PATH)
                    it.setData(True, ROLE_IS_DIR)
                    it.setData(0, ROLE_SIZE)
                    it.setData(False, ROLE_EXCLUDED)
                    it.setData(True, ROLE_HAS_VISIBLE_DESC)
                    parent_item.appendRow(it)
                    dir_items[rel_norm] = it
                    self._item_by_rel[rel_norm + "/"] = it
            else:
                it = QtGui.QStandardItem(name)
                it.setData(rel_norm, ROLE_REL_PATH)
                it.setData(False, ROLE_IS_DIR)
                it.setData(int(size_bytes), ROLE_SIZE)
                it.setData(False, ROLE_EXCLUDED)
                parent_item.appendRow(it)
                self._item_by_rel[rel_norm] = it

        ctx["i"] = end
        self.lbl_status.setText(f"Aplicando árvore… {end}/{len(flat)}")
        self._proxy.invalidateFilter()

        if end < len(flat):
            self._tree_build_timer.start(0)
            return

        # fim
        self._tree_build_ctx = None
        self.tree.expandToDepth(2)
        Toast.show_toast(self, "Árvore carregada.", 2000)
        self.lbl_status.setText("—")
        self._schedule_recompute()

    # ---------------- Recompute ----------------
    def _schedule_recompute(self) -> None:
        self._recompute_debounce.start()

    def _start_recompute_async(self) -> None:
        if not self._controller.root_dir or not self._controller.nodes:
            return

        delta = self._pending_delta
        self._pending_delta = None
        if delta:
            # usa seu fluxo atual (mantido), só não alterei aqui para não explodir o patch
            # se quiser, eu também “prendo” worker do recompute do mesmo jeito.
            pass

        if self._recompute_worker is not None:
            self._recompute_worker.cancel()

        self.lbl_status.setText("Recalculando excludes/dirs… (background)")
        nodes_snapshot = list(self._controller.nodes)

        def job(token, report):
            ctrl = self._controller
            excluded: Set[str] = set()
            total = max(1, len(nodes_snapshot))
            for i, n in enumerate(nodes_snapshot):
                if token.is_canceled():
                    break
                rel = (n.rel_path or "").replace("\\", "/")
                if rel.endswith("/"):
                    rel_dir = rel.rstrip("/")
                    if ctrl.is_excluded(rel_dir):
                        excluded.add(rel_dir + "/")
                else:
                    if ctrl.is_excluded(rel):
                        excluded.add(rel)
                base = rel.rstrip("/")
                if base:
                    parts = base.split("/")
                    for j in range(1, len(parts)):
                        d = "/".join(parts[:j]) + "/"
                        if ctrl.is_excluded(d.rstrip("/")):
                            excluded.add(d)
                if i % 400 == 0 or i == total - 1:
                    report(int((i + 1) * 70 / total), f"Excludes… {i+1}/{total}")

            if token.is_canceled():
                return excluded, set(), {}

            visible_counts: dict[str, int] = defaultdict(int)

            def inc_parents(file_path: str) -> None:
                base = file_path.rstrip("/")
                if not base:
                    return
                parts = base.split("/")
                for j in range(1, len(parts)):
                    d = "/".join(parts[:j]) + "/"
                    visible_counts[d] += 1

            for i, n in enumerate(nodes_snapshot):
                if token.is_canceled():
                    break
                rel = (n.rel_path or "").replace("\\", "/")
                if rel.endswith("/") or n.is_dir:
                    continue
                f = rel
                if f not in excluded:
                    inc_parents(f)
                if i % 900 == 0 or i == total - 1:
                    report(70 + int((i + 1) * 30 / total), "Dirs visíveis…")

            visible_dirs: Set[str] = set(k for k, v in visible_counts.items() if v > 0)
            return excluded, visible_dirs, dict(visible_counts)

        w: Worker = Worker(job, user_error_message="Falha ao recalcular excludes/dirs.")
        self._recompute_worker = w
        w.signals.progress.connect(lambda pct, msg: self.lbl_status.setText(msg))
        w.signals.error.connect(lambda umsg, details: self._show_recompute_error(umsg, details))
        w.signals.result.connect(self._apply_sets_incremental_chunked)
        w.signals.finished.connect(lambda: (setattr(self, "_recompute_worker", None), self.lbl_status.setText("—")))
        self._start_worker(w)

    # ---------------- Apply incremental + chunks ----------------
    def _apply_sets_incremental_chunked(self, payload: Tuple[Set[str], Set[str], dict[str, int]]) -> None:
        new_excluded, new_visible_dirs, new_visible_counts = payload

        changed_ex = self._excluded_set.symmetric_difference(new_excluded)
        changed_dirs = self._visible_dir_set.symmetric_difference(new_visible_dirs)

        self._excluded_set = new_excluded
        self._visible_dir_set = new_visible_dirs
        self._visible_counts = dict(new_visible_counts)

        changed = set()
        for p in changed_ex:
            if p in self._item_by_rel:
                changed.add(p)
        for p in changed_dirs:
            if p in self._item_by_rel:
                changed.add(p)

        self._apply_queue = list(changed)
        if not self._apply_queue:
            self._proxy.invalidateFilter()
            self._update_explain()
            return

        self._applying = True
        self.lbl_status.setText(f"Aplicando flags… 0/{len(self._apply_queue)}")
        self._apply_timer.start(0)

    def _apply_next_chunk(self) -> None:
        total = len(self._apply_queue)
        if total == 0:
            self._applying = False
            self.lbl_status.setText("—")
            self._proxy.invalidateFilter()
            self._update_explain()
            return

        batch = self._apply_queue[: self._apply_batch_size]
        self._apply_queue = self._apply_queue[self._apply_batch_size :]

        for rel in batch:
            it = self._item_by_rel.get(rel)
            if it is None:
                continue
            it.setData(rel in self._excluded_set, ROLE_EXCLUDED)
            it.setData(rel in self._visible_dir_set, ROLE_HAS_VISIBLE_DESC)

        done = total - len(self._apply_queue)
        self.lbl_status.setText(f"Aplicando flags… {done}/{done + len(self._apply_queue)}")
        self._proxy.invalidateFilter()
        self._apply_timer.start(0)

    # ---------------- errors ----------------
    def _show_recompute_error(self, user_msg: str, details: str) -> None:
        self._log.error("%s\n%s", user_msg, details)
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Critical)
        box.setWindowTitle("Erro")
        box.setText(user_msg)
        box.setDetailedText(details)
        box.exec()
