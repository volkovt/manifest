from __future__ import annotations
from dataclasses import dataclass
from typing import List
from app.core.application.ports.ignore_store_port import IgnoreKind, IgnorePattern, IgnoreStorePort

@dataclass(frozen=True)
class ListIgnoresResponse:
    items: List[IgnorePattern]

class ListIgnoresUseCase:
    def __init__(self, store: IgnoreStorePort) -> None:
        self._store=store
    def execute(self) -> ListIgnoresResponse:
        return ListIgnoresResponse(items=self._store.list_all())

class AddIgnoreUseCase:
    def __init__(self, store: IgnoreStorePort) -> None:
        self._store=store
    def execute(self, kind: IgnoreKind, pattern: str, enabled: bool=True) -> IgnorePattern:
        return self._store.add(kind, pattern, enabled=enabled)

class DeleteIgnoreUseCase:
    def __init__(self, store: IgnoreStorePort) -> None:
        self._store=store
    def execute(self, pattern_id: int) -> None:
        self._store.delete(pattern_id)

class SetIgnoreEnabledUseCase:
    def __init__(self, store: IgnoreStorePort) -> None:
        self._store=store
    def execute(self, pattern_id: int, enabled: bool) -> None:
        self._store.set_enabled(pattern_id, enabled)

class UpsertSettingUseCase:
    def __init__(self, store: IgnoreStorePort) -> None:
        self._store=store
    def execute(self, key: str, value: str) -> None:
        self._store.upsert_setting(key, value)

class GetSettingUseCase:
    def __init__(self, store: IgnoreStorePort) -> None:
        self._store=store
    def execute(self, key: str, default: str) -> str:
        return self._store.get_setting(key, default)
