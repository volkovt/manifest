from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from app.core.application.ports.repo_reader_port import RepoNode, RepoReaderPort

@dataclass(frozen=True)
class ReaderLimits:
    max_file_bytes: int=3_000_000
    skip_hidden: bool=True

class LocalRepoReader(RepoReaderPort):
    def __init__(self, limits: ReaderLimits|None=None) -> None:
        self._limits=limits or ReaderLimits()

    def walk_nodes(self, root_dir: str) -> Iterable[RepoNode]:
        root=Path(root_dir).resolve()
        for dirpath,dirnames,filenames in os.walk(root):
            if self._limits.skip_hidden:
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                filenames = [f for f in filenames if not f.startswith(".")]
            dpath=Path(dirpath)
            rel_dir=str(dpath.relative_to(root)).replace("\\","/")
            if rel_dir==".":
                rel_dir=""
            if rel_dir:
                yield RepoNode(rel_path=rel_dir+"/", is_dir=True, size_bytes=0)
            for fn in filenames:
                ap=dpath/fn
                rel=str(ap.relative_to(root)).replace("\\","/")
                try:
                    st=ap.stat()
                    yield RepoNode(rel_path=rel, is_dir=False, size_bytes=int(st.st_size))
                except OSError:
                    yield RepoNode(rel_path=rel, is_dir=False, size_bytes=0)

    def read_text(self, abs_path: str) -> str:
        p=Path(abs_path)
        try:
            if p.stat().st_size>self._limits.max_file_bytes:
                return f"[IGNORED] arquivo maior que {self._limits.max_file_bytes} bytes\n"
        except OSError:
            return "[IGNORED] falha ao acessar arquivo\n"
        try:
            data=p.read_bytes()
        except OSError:
            return "[IGNORED] falha ao ler bytes\n"
        if b"\x00" in data[:4096]:
            return "[IGNORED] arquivo binário detectado\n"
        for enc in ("utf-8","utf-8-sig","latin-1"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="replace")
