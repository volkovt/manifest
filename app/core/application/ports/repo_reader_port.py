from __future__ import annotations
from dataclasses import dataclass
from typing import Iterable, Protocol

@dataclass(frozen=True)
class RepoNode:
    rel_path: str
    is_dir: bool
    size_bytes: int = 0

class RepoReaderPort(Protocol):
    def walk_nodes(self, root_dir: str) -> Iterable[RepoNode]:
        raise NotImplementedError
    def read_text(self, abs_path: str) -> str:
        raise NotImplementedError
