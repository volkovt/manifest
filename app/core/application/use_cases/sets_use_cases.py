from __future__ import annotations

from dataclasses import dataclass
from typing import List, Protocol


@dataclass(frozen=True)
class SetItem:
    id: int
    profile_id: int
    name: str


@dataclass(frozen=True)
class SetList:
    items: List[SetItem]


class SetStorePort(Protocol):
    def list_sets(self, profile_id: int) -> SetList: ...
    def create_set(self, profile_id: int, name: str) -> SetItem: ...
    def rename_set(self, set_id: int, new_name: str) -> None: ...
    def delete_set(self, set_id: int) -> None: ...

    def get_active_set_id(self) -> int: ...
    def set_active_set_id(self, set_id: int) -> None: ...


class ListSetsUseCase:
    def __init__(self, store: SetStorePort) -> None:
        self._store = store

    def execute(self, profile_id: int) -> SetList:
        return self._store.list_sets(profile_id)


class CreateSetUseCase:
    def __init__(self, store: SetStorePort) -> None:
        self._store = store

    def execute(self, profile_id: int, name: str) -> SetItem:
        return self._store.create_set(profile_id, name)


class RenameSetUseCase:
    def __init__(self, store: SetStorePort) -> None:
        self._store = store

    def execute(self, set_id: int, new_name: str) -> None:
        self._store.rename_set(set_id, new_name)


class DeleteSetUseCase:
    def __init__(self, store: SetStorePort) -> None:
        self._store = store

    def execute(self, set_id: int) -> None:
        self._store.delete_set(set_id)


class GetActiveSetUseCase:
    def __init__(self, store: SetStorePort) -> None:
        self._store = store

    def execute(self) -> int:
        return self._store.get_active_set_id()


class SetActiveSetUseCase:
    def __init__(self, store: SetStorePort) -> None:
        self._store = store

    def execute(self, set_id: int) -> None:
        self._store.set_active_set_id(set_id)
