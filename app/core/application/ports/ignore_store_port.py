from __future__ import annotations
from dataclasses import dataclass
from typing import List, Protocol, Literal

IgnoreKind = Literal["exclude", "include"]

@dataclass(frozen=True)
class IgnorePattern:
    id: int
    kind: IgnoreKind
    pattern: str
    enabled: bool

class IgnoreStorePort(Protocol):
    def list_all(self) -> List[IgnorePattern]:
        raise NotImplementedError
    def add(self, kind: IgnoreKind, pattern: str, enabled: bool = True) -> IgnorePattern:
        raise NotImplementedError
    def delete(self, pattern_id: int) -> None:
        raise NotImplementedError
    def set_enabled(self, pattern_id: int, enabled: bool) -> None:
        raise NotImplementedError
    def upsert_setting(self, key: str, value: str) -> None:
        raise NotImplementedError
    def get_setting(self, key: str, default: str) -> str:
        raise NotImplementedError
