from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import List

from qtpy import QtCore, QtWidgets

from app.adapters.infra.filesystem.local_repo_reader import LocalRepoReader, ReaderLimits
from app.adapters.infra.threading.worker import Worker
from app.adapters.infra.persistence.sqlite_ignore_store import SqliteIgnoreStore
from app.adapters.infra.config.patterns import (
    matches_any_glob,
    first_matching_glob,
    MatchRule,
    read_gitignore_rules,
    match_last_rule,
)
from app.adapters.ui_qt.widgets.toast import Toast
from app.core.application.ports.ignore_store_port import IgnorePattern
from app.core.application.use_cases.manage_ignores_use_cases import (
    AddIgnoreUseCase,
    DeleteIgnoreUseCase,
    GetSettingUseCase,
    ListIgnoresUseCase,
    SetIgnoreEnabledUseCase,
    UpsertSettingUseCase,
)
from app.core.application.use_cases.load_repo_use_case import LoadRepoRequest, LoadRepoResponse, LoadRepoUseCase
from app.core.application.use_cases.generate_manifest_use_case import (
    GenerateManifestRequest,
    GenerateManifestResponse,
    GenerateManifestUseCase,
)
from app.core.application.ports.repo_reader_port import RepoNode

ROLE_REL_PATH = int(QtCore.Qt.UserRole + 1)
ROLE_IS_DIR = int(QtCore.Qt.UserRole + 2)
ROLE_SIZE = int(QtCore.Qt.UserRole + 3)
ROLE_EXCLUDED = int(QtCore.Qt.UserRole + 50)


def _app_dir() -> Path:
    # .../app/adapters/ui_qt/controllers/main_controller.py -> parents[3] = .../app
    return Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class AppState:
    root_dir: str | None
    busy: bool
    progress_pct: int
    progress_msg: str
    included_count: int
    sqlite_excludes: int
    sqlite_includes: int
    use_gitignore: bool
    last_manifest: GenerateManifestResponse | None


class MainController(QtCore.QObject):
    state_changed = QtCore.Signal()
    ignores_changed = QtCore.Signal()
    settings_changed = QtCore.Signal()

    def __init__(
        self,
        logger: logging.Logger,
        threadpool: QtCore.QThreadPool,
        parent: QtCore.QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._log = logger
        self._tp = threadpool

        self._repo_reader = LocalRepoReader(ReaderLimits(max_file_bytes=3_000_000, skip_hidden=True))
        self._load_uc = LoadRepoUseCase(self._repo_reader)
        self._gen_uc = GenerateManifestUseCase(self._repo_reader)

        base_dir = _app_dir()
        db_path = str(base_dir / "data" / "session.db")
        self._store = SqliteIgnoreStore(db_path)

        # ✅ mantém workers vivos (anti RUN-vs-DEBUG)
        self._workers: list[Worker] = []

        # Active selection caches (carregados via store; seguem como cache rápido)
        self._active_profile_id: int = self._store.get_active_profile_id()
        self._active_set_id: int = self._store.get_active_set_id()

        self.ign_list_uc = ListIgnoresUseCase(self._store)
        self.ign_add_uc = AddIgnoreUseCase(self._store)
        self.ign_del_uc = DeleteIgnoreUseCase(self._store)
        self.ign_enable_uc = SetIgnoreEnabledUseCase(self._store)
        self.get_setting_uc = GetSettingUseCase(self._store)
        self.set_setting_uc = UpsertSettingUseCase(self._store)

        self.root_dir: str | None = None
        self.nodes: list[RepoNode] = []

        self._active_worker: Worker | None = None
        self._progress_pct = 0
        self._progress_msg = ""
        self._last_manifest: GenerateManifestResponse | None = None

        # caches (sempre carregados via workers)
        self._sqlite_ignores: list[IgnorePattern] = []
        self._gitignore_rules: list[MatchRule] = []
        self._use_gitignore_cache: bool = True

        self.refresh_settings_async()
        self.refresh_sqlite_ignores_async()

    # ---------------- Worker lifecycle ----------------
    def _start_worker(self, w: Worker) -> None:
        self._workers.append(w)

        def _cleanup() -> None:
            try:
                self._workers.remove(w)
            except ValueError:
                pass

        w.signals.finished.connect(_cleanup)
        self._tp.start(w)

    # ---------------- state ----------------
    def get_state(self) -> AppState:
        included = len(self.compute_included_files())
        return AppState(
            root_dir=self.root_dir,
            busy=self.is_busy(),
            progress_pct=self._progress_pct,
            progress_msg=self._progress_msg,
            included_count=included,
            sqlite_excludes=len(self.sqlite_exclude_globs()),
            sqlite_includes=len(self.sqlite_include_globs()),
            use_gitignore=self._use_gitignore_cache,
            last_manifest=self._last_manifest,
        )

    def is_busy(self) -> bool:
        return self._active_worker is not None

    def cancel_active(self) -> None:
        if self._active_worker:
            self._active_worker.cancel()

    # -------- SQLite (background) --------
    def refresh_settings_async(self) -> None:
        def job(token, report):
            report(10, "Lendo settings do SQLite…")
            v = self.get_setting_uc.execute("use_gitignore", "1")
            report(100, "OK")
            return v == "1"

        w: Worker = Worker(job, user_error_message="Falha ao ler settings do SQLite.")
        w.signals.result.connect(self._on_settings_loaded)
        self._start_worker(w)

    def _on_settings_loaded(self, use_gitignore: bool) -> None:
        self._use_gitignore_cache = bool(use_gitignore)
        self.settings_changed.emit()
        self.state_changed.emit()
        if self.root_dir:
            self.refresh_gitignore_cache_async()

    def refresh_sqlite_ignores_async(self) -> None:
        def job(token, report):
            report(10, "Lendo ignores do SQLite…")
            set_id = self._store.get_active_set_id()
            items = self._store.list_ignores(set_id)
            report(100, "OK")
            return items

        w: Worker = Worker(job, user_error_message="Falha ao ler ignores do SQLite.")
        w.signals.result.connect(self._on_sqlite_loaded)
        self._start_worker(w)

    def _on_sqlite_loaded(self, items: list[IgnorePattern]) -> None:
        self._sqlite_ignores = items
        self.ignores_changed.emit()
        self.state_changed.emit()

    def sqlite_include_globs(self) -> list[str]:
        return [i.pattern for i in self._sqlite_ignores if i.enabled and i.kind == "include"]

    def sqlite_exclude_globs(self) -> list[str]:
        return [i.pattern for i in self._sqlite_ignores if i.enabled and i.kind == "exclude"]

    # -------- gitignore cache (background) --------
    def refresh_gitignore_cache_async(self) -> None:
        if not self.root_dir or not self._use_gitignore_cache:
            self._gitignore_rules = []
            self.state_changed.emit()
            self.ignores_changed.emit()
            return

        root_dir = self.root_dir

        def job(token, report):
            report(10, "Lendo .gitignore…")
            rules = read_gitignore_rules(root_dir)
            report(100, "OK")
            return rules

        w: Worker = Worker(job, user_error_message="Falha ao ler .gitignore.")
        w.signals.result.connect(self._set_gitignore_rules)
        self._start_worker(w)

    def _set_gitignore_rules(self, rules: list[MatchRule]) -> None:
        self._gitignore_rules = list(rules or [])
        self.state_changed.emit()
        self.ignores_changed.emit()

    # -------- Repo loading (background) --------
    def pick_repository(self, parent: QtWidgets.QWidget) -> None:
        path = QtWidgets.QFileDialog.getExistingDirectory(parent, "Selecione o repositório")
        if not path:
            return
        self.load_repository_async(parent, path)

    def load_repository_async(self, parent: QtWidgets.QWidget, path: str) -> None:
        if self.is_busy():
            Toast.show_toast(parent, "Já existe uma tarefa em andamento.", 2600)
            return

        def job(token, report):
            def is_canceled() -> bool:
                return token.is_canceled()

            return self._load_uc.execute(LoadRepoRequest(root_dir=path), is_canceled=is_canceled, report=report)

        w: Worker = Worker(job, user_error_message="Falha ao carregar repositório.")
        self._active_worker = w
        w.signals.started.connect(lambda: self._set_progress(0, f"Carregando: {path}"))
        w.signals.progress.connect(lambda pct, msg: self._set_progress(pct, msg))
        w.signals.error.connect(lambda umsg, details: self._handle_error(parent, umsg, details))
        w.signals.canceled.connect(lambda: self._set_progress(0, "Carregamento cancelado."))
        w.signals.result.connect(lambda res: self._on_repo_loaded(parent, res))
        w.signals.finished.connect(self._on_worker_finished)
        self._tp.start(w)
        self.state_changed.emit()

    def _on_repo_loaded(self, parent: QtWidgets.QWidget, res: LoadRepoResponse) -> None:
        self.root_dir = res.root_dir
        self.nodes = res.nodes
        Toast.show_toast(parent, "Repositório carregado.", 2200)
        self._set_progress(100, "Pronto.")
        self.state_changed.emit()
        self.refresh_gitignore_cache_async()

    # -------- Progress / errors --------
    def _set_progress(self, pct: int, msg: str) -> None:
        self._progress_pct = int(max(0, min(100, pct)))
        self._progress_msg = str(msg)
        self.state_changed.emit()

    def _handle_error(self, parent: QtWidgets.QWidget, user_msg: str, details: str) -> None:
        self._log.error("%s\n%s", user_msg, details)
        Toast.show_toast(parent, user_msg, 3200)
        box = QtWidgets.QMessageBox(parent)
        box.setIcon(QtWidgets.QMessageBox.Critical)
        box.setWindowTitle("Erro")
        box.setText(user_msg)
        box.setDetailedText(details)
        box.exec()

    def _on_worker_finished(self) -> None:
        self._active_worker = None
        self.state_changed.emit()

    # -------- Exclusion logic (only caches) --------
    def explain_exclusion(self, rel_path: str) -> str:
        rel = (rel_path or "").replace("\\", "/").rstrip("/")

        pat_ex = first_matching_glob(rel, self.sqlite_exclude_globs())
        if pat_ex:
            return f"EXCL: SQLite exclude pattern `{pat_ex}`"

        inc = list(self.sqlite_include_globs())
        if inc:
            ok = matches_any_glob(rel, inc)
            if not ok:
                sample = ", ".join([f"`{p}`" for p in inc[:4]]) + ("…" if len(inc) > 4 else "")
                return f"EXCL: não casa com includes ({sample})"
            return "INCL: passou por include (SQLite)"

        last_rule, excluded = match_last_rule(rel, self._gitignore_rules)
        if last_rule:
            tag = "EXCL" if excluded else "INCL"
            return f"{tag}: .gitignore ({last_rule.kind}) `{last_rule.pattern}`"

        return "INCL: sem includes, sem excludes"

    def is_excluded(self, rel_path: str) -> bool:
        rel = (rel_path or "").replace("\\", "/").rstrip("/")

        if matches_any_glob(rel, self.sqlite_exclude_globs()):
            return True

        inc = list(self.sqlite_include_globs())
        if inc:
            return not matches_any_glob(rel, inc)

        if self._use_gitignore_cache and self._gitignore_rules:
            _, excluded = match_last_rule(rel, self._gitignore_rules)
            return excluded

        return False

    def compute_included_files(self) -> List[str]:
        if not self.root_dir:
            return []
        files = [n.rel_path.replace("\\", "/") for n in self.nodes if not n.is_dir]
        included = [p for p in files if not self.is_excluded(p)]
        included.sort()
        return included

    # -------- Manifest generation (background) --------
    def generate_manifest_async(self, parent: QtWidgets.QWidget, output_dir: str | None = None) -> None:
        if not self.root_dir:
            Toast.show_toast(parent, "Selecione um repositório primeiro.", 2400)
            return
        if self.is_busy():
            Toast.show_toast(parent, "Já existe uma tarefa em andamento.", 2600)
            return

        out_dir = (output_dir or "").strip() or self.root_dir
        included = self.compute_included_files()
        if not included:
            Toast.show_toast(parent, "Nenhum arquivo incluído (verifique ignores).", 2600)
            return

        def job(token, report):
            def is_canceled() -> bool:
                return token.is_canceled()

            plan = self.get_active_plan_sync()
            resp = self._gen_uc.execute(
                GenerateManifestRequest(
                    root_dir=self.root_dir or "",
                    included_rel_paths=included,
                    output_dir=out_dir,
                    minify_remove_blank_lines=bool(plan["minify_remove_blank_lines"]),
                ),
                is_canceled=is_canceled,
                report=report,
            )

            try:
                desired = str(plan["output_filename"]).strip()
                if desired and resp.output_path:
                    out_path = Path(resp.output_path)
                    if out_path.name != desired:
                        new_path = out_path.with_name(desired)
                        out_path.replace(new_path)
                        resp = GenerateManifestResponse(
                            output_path=str(new_path),
                            file_count=resp.file_count,
                            total_chars=resp.total_chars,
                            est_tokens=resp.est_tokens,
                            preview=resp.preview,
                        )
            except Exception:
                pass

            if not bool(plan.get("include_preview", True)):
                try:
                    resp = GenerateManifestResponse(
                        output_path=resp.output_path,
                        file_count=resp.file_count,
                        total_chars=resp.total_chars,
                        est_tokens=resp.est_tokens,
                        preview="",
                    )
                except Exception:
                    pass

            return resp

        w: Worker = Worker(job, user_error_message="Falha ao gerar manifesto.")
        self._active_worker = w
        w.signals.started.connect(lambda: self._set_progress(0, "Iniciando geração…"))
        w.signals.progress.connect(lambda pct, msg: self._set_progress(pct, msg))
        w.signals.error.connect(lambda umsg, details: self._handle_error(parent, umsg, details))
        w.signals.canceled.connect(lambda: self._set_progress(0, "Geração cancelada."))
        w.signals.result.connect(lambda resp: self._on_manifest_done(parent, resp))
        w.signals.finished.connect(self._on_worker_finished)
        self._tp.start(w)
        self.state_changed.emit()

    def _on_manifest_done(self, parent: QtWidgets.QWidget, resp: GenerateManifestResponse) -> None:
        self._last_manifest = resp
        Toast.show_toast(parent, f"manifesto.md gerado! ({resp.file_count} arquivos)", 3200)
        self._set_progress(100, "Concluído.")
        self.state_changed.emit()

    # ---------------- Profiles/Sets sync helpers (called only inside Worker jobs) ----------------
    def list_profiles_sets_sync(self) -> dict:
        profiles = [{"id": p.id, "name": p.name} for p in self._store.list_profiles()]
        active_profile_id = self._store.get_active_profile_id()
        return {"profiles": profiles, "active_profile_id": active_profile_id}

    def list_sets_sync(self, profile_id: int) -> list[dict]:
        sets = self._store.list_sets(int(profile_id))
        return [{"id": s.id, "profile_id": s.profile_id, "name": s.name} for s in sets]

    def create_profile_sync(self, name: str) -> None:
        p = self._store.create_profile(name)
        self._store.create_set(p.id, "Default")

    def delete_profile_sync(self, profile_id: int) -> None:
        self._store.delete_profile(int(profile_id))
        self._store._ensure_defaults()

    def create_set_sync(self, profile_id: int, name: str) -> None:
        self._store.create_set(int(profile_id), name)

    def rename_set_sync(self, set_id: int, new_name: str) -> None:
        self._store.rename_set(int(set_id), new_name)

    def delete_set_sync(self, set_id: int) -> None:
        self._store.delete_set(int(set_id))
        self._store._ensure_defaults()

    def set_active_profile_and_first_set_sync(self, profile_id: int) -> None:
        self._store.set_active_profile_id(int(profile_id))
        sets = self._store.list_sets(int(profile_id))
        if not sets:
            s = self._store.create_set(int(profile_id), "Default")
            self._store.set_active_set_id(int(s.id))
        else:
            self._store.set_active_set_id(int(sets[0].id))

    def set_active_set_sync(self, set_id: int) -> None:
        self._store.set_active_set_id(int(set_id))

    def get_active_plan_sync(self) -> dict:
        set_id = self._store.get_active_set_id()
        plan_id = self._store.get_active_plan_id()

        first_id = self._store.ensure_default_plan_for_set(set_id)
        if plan_id <= 0:
            plan_id = first_id
            self._store.set_active_plan_id(plan_id)

        plans = self._store.list_plans(set_id)
        active = None
        for p in plans:
            if int(p.id) == int(plan_id):
                active = p
                break

        if active is None and plans:
            active = plans[0]
            self._store.set_active_plan_id(int(active.id))

        if active is None:
            return {"minify_remove_blank_lines": True, "output_filename": "manifesto.md", "include_preview": True}

        return {
            "id": int(active.id),
            "name": str(active.name),
            "minify_remove_blank_lines": bool(active.minify_remove_blank_lines),
            "output_filename": str(active.output_filename),
            "include_preview": bool(active.include_preview),
        }
