from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from app.core.application.ports.ignore_store_port import IgnorePattern


@dataclass(frozen=True)
class ProfileDto:
    id: int
    name: str


@dataclass(frozen=True)
class SetDto:
    id: int
    profile_id: int
    name: str


@dataclass(frozen=True)
class PlanDto:
    id: int
    set_id: int
    name: str
    minify_remove_blank_lines: bool
    output_filename: str
    include_preview: bool


class SqliteIgnoreStore:
    """
    Store SQLite com:
    - settings
    - profiles
    - sets (por profile)
    - ignores (por set)
    - plans (por set)
    - seleção ativa: active_profile_id, active_set_id, active_plan_id
    - migração automática de schema antigo
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = str(db_path)
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)

        self._lock = threading.Lock()
        self._init_schema()
        self._migrate_legacy_if_needed()
        self._ensure_defaults()

    # ---------------- low-level ----------------
    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self._db_path, timeout=30.0)
        con.row_factory = sqlite3.Row
        return con

    def _table_exists(self, con: sqlite3.Connection, name: str) -> bool:
        row = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (name,),
        ).fetchone()
        return row is not None

    def _column_exists(self, con: sqlite3.Connection, table: str, column: str) -> bool:
        rows = con.execute(f"PRAGMA table_info({table});").fetchall()
        for r in rows:
            if str(r["name"]) == column:
                return True
        return False

    def _init_schema(self) -> None:
        with self._lock, self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                  key TEXT PRIMARY KEY,
                  value TEXT NOT NULL
                );
                """
            )

            con.execute(
                """
                CREATE TABLE IF NOT EXISTS profiles (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  name TEXT NOT NULL UNIQUE
                );
                """
            )

            con.execute(
                """
                CREATE TABLE IF NOT EXISTS sets (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  profile_id INTEGER NOT NULL,
                  name TEXT NOT NULL,
                  UNIQUE(profile_id, name),
                  FOREIGN KEY(profile_id) REFERENCES profiles(id) ON DELETE CASCADE
                );
                """
            )

            con.execute(
                """
                CREATE TABLE IF NOT EXISTS ignores (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  set_id INTEGER NOT NULL,
                  kind TEXT NOT NULL CHECK(kind IN ('include','exclude')),
                  pattern TEXT NOT NULL,
                  enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
                  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY(set_id) REFERENCES sets(id) ON DELETE CASCADE
                );
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_ignores_set ON ignores(set_id);")
            con.execute("CREATE INDEX IF NOT EXISTS idx_sets_profile ON sets(profile_id);")

            # ✅ Plans por Set
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS plans (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  set_id INTEGER NOT NULL,
                  name TEXT NOT NULL,
                  minify_remove_blank_lines INTEGER NOT NULL CHECK(minify_remove_blank_lines IN (0,1)),
                  output_filename TEXT NOT NULL,
                  include_preview INTEGER NOT NULL CHECK(include_preview IN (0,1)),
                  UNIQUE(set_id, name),
                  FOREIGN KEY(set_id) REFERENCES sets(id) ON DELETE CASCADE
                );
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_plans_set ON plans(set_id);")

            con.commit()

    # ---------------- migration ----------------
    def _migrate_legacy_if_needed(self) -> None:
        """
        Se existia um schema antigo com tabela ignores sem set_id, migra para set_id default.
        """
        with self._lock, self._connect() as con:
            if not self._table_exists(con, "ignores"):
                return

            has_set_id = self._column_exists(con, "ignores", "set_id")
            if has_set_id:
                return

            con.execute("INSERT OR IGNORE INTO profiles(name) VALUES (?)", ("Default",))
            prof = con.execute("SELECT id FROM profiles WHERE name=?", ("Default",)).fetchone()
            profile_id = int(prof["id"])

            con.execute(
                "INSERT OR IGNORE INTO sets(profile_id, name) VALUES (?,?)",
                (profile_id, "Default"),
            )
            srow = con.execute(
                "SELECT id FROM sets WHERE profile_id=? AND name=?",
                (profile_id, "Default"),
            ).fetchone()
            set_id = int(srow["id"])

            con.execute(
                """
                CREATE TABLE IF NOT EXISTS ignores_new (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  set_id INTEGER NOT NULL,
                  kind TEXT NOT NULL CHECK(kind IN ('include','exclude')),
                  pattern TEXT NOT NULL,
                  enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
                  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY(set_id) REFERENCES sets(id) ON DELETE CASCADE
                );
                """
            )

            rows = con.execute("SELECT id, kind, pattern, enabled FROM ignores").fetchall()
            for r in rows:
                con.execute(
                    "INSERT INTO ignores_new(set_id, kind, pattern, enabled) VALUES (?,?,?,?)",
                    (set_id, str(r["kind"]), str(r["pattern"]), int(r["enabled"])),
                )

            con.execute("DROP TABLE ignores;")
            con.execute("ALTER TABLE ignores_new RENAME TO ignores;")
            con.execute("CREATE INDEX IF NOT EXISTS idx_ignores_set ON ignores(set_id);")
            con.commit()

    def _ensure_defaults(self) -> None:
        """
        Garante:
        - existe Default profile e Default set
        - existe pelo menos 1 plan no set ativo
        - settings active_* preenchidos
        """
        with self._lock, self._connect() as con:
            con.execute("INSERT OR IGNORE INTO profiles(name) VALUES (?)", ("Default",))
            prof = con.execute("SELECT id FROM profiles WHERE name=?", ("Default",)).fetchone()
            profile_id = int(prof["id"])

            con.execute(
                "INSERT OR IGNORE INTO sets(profile_id, name) VALUES (?,?)",
                (profile_id, "Default"),
            )
            srow = con.execute(
                "SELECT id FROM sets WHERE profile_id=? AND name=?",
                (profile_id, "Default"),
            ).fetchone()
            set_id = int(srow["id"])

            # active_profile_id
            ap = con.execute("SELECT value FROM settings WHERE key='active_profile_id'").fetchone()
            if ap is None:
                con.execute("INSERT INTO settings(key,value) VALUES ('active_profile_id',?)", (str(profile_id),))

            # active_set_id
            aset = con.execute("SELECT value FROM settings WHERE key='active_set_id'").fetchone()
            if aset is None:
                con.execute("INSERT INTO settings(key,value) VALUES ('active_set_id',?)", (str(set_id),))

            # garante pelo menos 1 plan no set default
            con.execute(
                """
                INSERT OR IGNORE INTO plans(set_id, name, minify_remove_blank_lines, output_filename, include_preview)
                VALUES (?,?,?,?,?)
                """,
                (set_id, "Default", 1, "manifesto.md", 1),
            )

            # active_plan_id
            aplan = con.execute("SELECT value FROM settings WHERE key='active_plan_id'").fetchone()
            if aplan is None:
                prow = con.execute(
                    "SELECT id FROM plans WHERE set_id=? ORDER BY name ASC LIMIT 1",
                    (set_id,),
                ).fetchone()
                plan_id = int(prow["id"])
                con.execute("INSERT INTO settings(key,value) VALUES ('active_plan_id',?)", (str(plan_id),))

            con.commit()

    # ---------------- settings ----------------
    def get_setting(self, key: str, default: str) -> str:
        with self._lock, self._connect() as con:
            row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return str(row["value"]) if row else str(default)

    def upsert_setting(self, key: str, value: str) -> None:
        with self._lock, self._connect() as con:
            con.execute(
                "INSERT INTO settings(key,value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )
            con.commit()

    # ---------------- active selection ----------------
    def get_active_profile_id(self) -> int:
        return int(self.get_setting("active_profile_id", "1"))

    def get_active_set_id(self) -> int:
        return int(self.get_setting("active_set_id", "1"))

    def get_active_plan_id(self) -> int:
        return int(self.get_setting("active_plan_id", "1"))

    def set_active_profile_id(self, profile_id: int) -> None:
        self.upsert_setting("active_profile_id", str(int(profile_id)))

    def set_active_set_id(self, set_id: int) -> None:
        self.upsert_setting("active_set_id", str(int(set_id)))

    def set_active_plan_id(self, plan_id: int) -> None:
        self.upsert_setting("active_plan_id", str(int(plan_id)))

    # ---------------- profiles ----------------
    def list_profiles(self) -> List[ProfileDto]:
        with self._lock, self._connect() as con:
            rows = con.execute("SELECT id, name FROM profiles ORDER BY name ASC").fetchall()
            return [ProfileDto(id=int(r["id"]), name=str(r["name"])) for r in rows]

    def create_profile(self, name: str) -> ProfileDto:
        name = (name or "").strip()
        if not name:
            raise ValueError("Nome do perfil é obrigatório.")
        with self._lock, self._connect() as con:
            con.execute("INSERT INTO profiles(name) VALUES (?)", (name,))
            row = con.execute("SELECT id, name FROM profiles WHERE name=?", (name,)).fetchone()
            con.commit()
            return ProfileDto(id=int(row["id"]), name=str(row["name"]))

    def delete_profile(self, profile_id: int) -> None:
        with self._lock, self._connect() as con:
            con.execute("DELETE FROM profiles WHERE id=?", (int(profile_id),))
            con.commit()

    # ---------------- sets ----------------
    def list_sets(self, profile_id: int) -> List[SetDto]:
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT id, profile_id, name FROM sets WHERE profile_id=? ORDER BY name ASC",
                (int(profile_id),),
            ).fetchall()
            return [SetDto(id=int(r["id"]), profile_id=int(r["profile_id"]), name=str(r["name"])) for r in rows]

    def create_set(self, profile_id: int, name: str) -> SetDto:
        name = (name or "").strip()
        if not name:
            raise ValueError("Nome do conjunto é obrigatório.")
        with self._lock, self._connect() as con:
            con.execute("INSERT INTO sets(profile_id, name) VALUES (?,?)", (int(profile_id), name))
            row = con.execute(
                "SELECT id, profile_id, name FROM sets WHERE profile_id=? AND name=?",
                (int(profile_id), name),
            ).fetchone()
            con.commit()
            return SetDto(id=int(row["id"]), profile_id=int(row["profile_id"]), name=str(row["name"]))

    def rename_set(self, set_id: int, new_name: str) -> None:
        new_name = (new_name or "").strip()
        if not new_name:
            raise ValueError("Nome é obrigatório.")
        with self._lock, self._connect() as con:
            con.execute("UPDATE sets SET name=? WHERE id=?", (new_name, int(set_id)))
            con.commit()

    def delete_set(self, set_id: int) -> None:
        with self._lock, self._connect() as con:
            con.execute("DELETE FROM sets WHERE id=?", (int(set_id),))
            con.commit()

    # ---------------- ignores (scoped by set) ----------------
    def list_ignores(self, set_id: int) -> List[IgnorePattern]:
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT id, kind, pattern, enabled FROM ignores WHERE set_id=? ORDER BY kind ASC, pattern ASC",
                (int(set_id),),
            ).fetchall()
            return [
                IgnorePattern(
                    id=int(r["id"]),
                    kind=str(r["kind"]),
                    pattern=str(r["pattern"]),
                    enabled=bool(int(r["enabled"])),
                )
                for r in rows
            ]

    def add_ignore(self, set_id: int, kind: str, pattern: str, enabled: bool) -> None:
        kind = str(kind)
        pattern = (pattern or "").strip()
        if kind not in ("include", "exclude"):
            raise ValueError("kind inválido.")
        if not pattern:
            raise ValueError("pattern obrigatório.")
        with self._lock, self._connect() as con:
            con.execute(
                "INSERT INTO ignores(set_id, kind, pattern, enabled) VALUES (?,?,?,?)",
                (int(set_id), kind, pattern, 1 if enabled else 0),
            )
            con.commit()

    def delete_ignore(self, ignore_id: int) -> None:
        with self._lock, self._connect() as con:
            con.execute("DELETE FROM ignores WHERE id=?", (int(ignore_id),))
            con.commit()

    def set_ignore_enabled(self, ignore_id: int, enabled: bool) -> None:
        with self._lock, self._connect() as con:
            con.execute(
                "UPDATE ignores SET enabled=? WHERE id=?",
                (1 if enabled else 0, int(ignore_id)),
            )
            con.commit()

    # ---------------- plans (scoped by set) ----------------
    def list_plans(self, set_id: int) -> List[PlanDto]:
        with self._lock, self._connect() as con:
            rows = con.execute(
                """
                SELECT id, set_id, name, minify_remove_blank_lines, output_filename, include_preview
                FROM plans WHERE set_id=?
                ORDER BY name ASC
                """,
                (int(set_id),),
            ).fetchall()
            return [
                PlanDto(
                    id=int(r["id"]),
                    set_id=int(r["set_id"]),
                    name=str(r["name"]),
                    minify_remove_blank_lines=bool(int(r["minify_remove_blank_lines"])),
                    output_filename=str(r["output_filename"]),
                    include_preview=bool(int(r["include_preview"])),
                )
                for r in rows
            ]

    def create_plan(self, set_id: int, name: str) -> PlanDto:
        name = (name or "").strip()
        if not name:
            raise ValueError("Nome do plano é obrigatório.")
        with self._lock, self._connect() as con:
            con.execute(
                """
                INSERT INTO plans(set_id, name, minify_remove_blank_lines, output_filename, include_preview)
                VALUES (?,?,?,?,?)
                """,
                (int(set_id), name, 1, "manifesto.md", 1),
            )
            row = con.execute(
                "SELECT id, set_id, name, minify_remove_blank_lines, output_filename, include_preview FROM plans WHERE set_id=? AND name=?",
                (int(set_id), name),
            ).fetchone()
            con.commit()
            return PlanDto(
                id=int(row["id"]),
                set_id=int(row["set_id"]),
                name=str(row["name"]),
                minify_remove_blank_lines=bool(int(row["minify_remove_blank_lines"])),
                output_filename=str(row["output_filename"]),
                include_preview=bool(int(row["include_preview"])),
            )

    def update_plan(
        self,
        plan_id: int,
        *,
        name: Optional[str] = None,
        minify_remove_blank_lines: Optional[bool] = None,
        output_filename: Optional[str] = None,
        include_preview: Optional[bool] = None,
    ) -> None:
        fields = []
        params = []
        if name is not None:
            nm = (name or "").strip()
            if not nm:
                raise ValueError("Nome inválido.")
            fields.append("name=?")
            params.append(nm)
        if minify_remove_blank_lines is not None:
            fields.append("minify_remove_blank_lines=?")
            params.append(1 if minify_remove_blank_lines else 0)
        if output_filename is not None:
            fn = (output_filename or "").strip()
            if not fn:
                raise ValueError("output_filename inválido.")
            fields.append("output_filename=?")
            params.append(fn)
        if include_preview is not None:
            fields.append("include_preview=?")
            params.append(1 if include_preview else 0)

        if not fields:
            return

        params.append(int(plan_id))
        with self._lock, self._connect() as con:
            con.execute(f"UPDATE plans SET {', '.join(fields)} WHERE id=?", params)
            con.commit()

    def delete_plan(self, plan_id: int) -> None:
        with self._lock, self._connect() as con:
            con.execute("DELETE FROM plans WHERE id=?", (int(plan_id),))
            con.commit()

    def duplicate_plan(self, plan_id: int, new_name: str) -> PlanDto:
        new_name = (new_name or "").strip()
        if not new_name:
            raise ValueError("Nome é obrigatório.")
        with self._lock, self._connect() as con:
            src = con.execute(
                "SELECT set_id, minify_remove_blank_lines, output_filename, include_preview FROM plans WHERE id=?",
                (int(plan_id),),
            ).fetchone()
            if src is None:
                raise ValueError("Plano não encontrado.")

            con.execute(
                """
                INSERT INTO plans(set_id, name, minify_remove_blank_lines, output_filename, include_preview)
                VALUES (?,?,?,?,?)
                """,
                (
                    int(src["set_id"]),
                    new_name,
                    int(src["minify_remove_blank_lines"]),
                    str(src["output_filename"]),
                    int(src["include_preview"]),
                ),
            )
            row = con.execute(
                "SELECT id, set_id, name, minify_remove_blank_lines, output_filename, include_preview FROM plans WHERE set_id=? AND name=?",
                (int(src["set_id"]), new_name),
            ).fetchone()
            con.commit()
            return PlanDto(
                id=int(row["id"]),
                set_id=int(row["set_id"]),
                name=str(row["name"]),
                minify_remove_blank_lines=bool(int(row["minify_remove_blank_lines"])),
                output_filename=str(row["output_filename"]),
                include_preview=bool(int(row["include_preview"])),
            )

    def ensure_default_plan_for_set(self, set_id: int) -> int:
        """
        Garante pelo menos 1 plan no set. Retorna o id do primeiro plan.
        """
        with self._lock, self._connect() as con:
            con.execute(
                """
                INSERT OR IGNORE INTO plans(set_id, name, minify_remove_blank_lines, output_filename, include_preview)
                VALUES (?,?,?,?,?)
                """,
                (int(set_id), "Default", 1, "manifesto.md", 1),
            )
            row = con.execute(
                "SELECT id FROM plans WHERE set_id=? ORDER BY name ASC LIMIT 1",
                (int(set_id),),
            ).fetchone()
            con.commit()
            return int(row["id"])

    # ---------------- Compat: API antiga (para manter use cases antigos funcionando) ----------------
    def list_all(self):
        # Lista ignores do set ativo
        set_id = self.get_active_set_id()
        return self.list_ignores(set_id)

    def add(self, kind: str, pattern: str, enabled: bool = True):
        # Adiciona ignore no set ativo e retorna IgnorePattern inserido
        set_id = self.get_active_set_id()

        # Insere
        self.add_ignore(set_id, kind, pattern, enabled)

        # Busca o último inserido (mais robusto do que depender de lastrowid em outro método)
        # Se quiser otimizar, podemos refatorar add_ignore para retornar o id.
        with self._lock, self._connect() as con:
            row = con.execute(
                """
                SELECT id, kind, pattern, enabled
                FROM ignores
                WHERE set_id = ?
                ORDER BY id DESC LIMIT 1
                """,
                (int(set_id),),
            ).fetchone()

        from app.core.application.ports.ignore_store_port import IgnorePattern
        return IgnorePattern(
            id=int(row["id"]),
            kind=str(row["kind"]),
            pattern=str(row["pattern"]),
            enabled=bool(int(row["enabled"])),
        )

    def delete(self, pattern_id: int) -> None:
        self.delete_ignore(int(pattern_id))

    def set_enabled(self, pattern_id: int, enabled: bool) -> None:
        self.set_ignore_enabled(int(pattern_id), bool(enabled))

