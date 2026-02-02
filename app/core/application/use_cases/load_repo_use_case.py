from __future__ import annotations
import os
from dataclasses import dataclass
from typing import Callable, List
from app.core.application.dtos.app_error import AppError
from app.core.application.ports.repo_reader_port import RepoNode, RepoReaderPort

@dataclass(frozen=True)
class LoadRepoRequest:
    root_dir: str

@dataclass(frozen=True)
class LoadRepoResponse:
    root_dir: str
    nodes: List[RepoNode]

class LoadRepoUseCase:
    def __init__(self, repo_reader: RepoReaderPort) -> None:
        self._repo=repo_reader

    def execute(self, req: LoadRepoRequest, *, is_canceled: Callable[[],bool]=lambda: False,
                report: Callable[[int,str],None]=lambda pct,msg: None) -> LoadRepoResponse:
        if not req.root_dir or not os.path.isdir(req.root_dir):
            raise AppError("INVALID_ROOT","Diretório do repositório inválido.")
        report(0,"Indexando arquivos…")
        nodes=list(self._repo.walk_nodes(req.root_dir))
        total=max(1,len(nodes))
        for i in range(0,total,100):
            if is_canceled():
                break
            pct=int(min(99,(i+1)*100/total))
            report(pct,f"Indexando… ({min(i+100,total)}/{total})")
        report(100,"Repositório indexado.")
        return LoadRepoResponse(root_dir=req.root_dir, nodes=nodes)
