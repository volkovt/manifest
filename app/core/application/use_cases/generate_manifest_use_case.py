from __future__ import annotations
import hashlib, os
from dataclasses import dataclass
from typing import Callable, List
from app.core.application.dtos.app_error import AppError
from app.core.application.ports.repo_reader_port import RepoReaderPort
from app.core.domain.services.manifest_builder import ManifestFile, build_manifest_md, estimate_tokens_simple, minify_remove_blank_lines

@dataclass(frozen=True)
class GenerateManifestRequest:
    root_dir: str
    included_rel_paths: List[str]
    output_dir: str
    minify_remove_blank_lines: bool=True

@dataclass(frozen=True)
class GenerateManifestResponse:
    output_path: str
    file_count: int
    total_chars: int
    est_tokens: int
    preview: str

class GenerateManifestUseCase:
    def __init__(self, repo_reader: RepoReaderPort) -> None:
        self._repo=repo_reader

    def execute(self, req: GenerateManifestRequest, *, is_canceled: Callable[[],bool]=lambda: False,
                report: Callable[[int,str],None]=lambda pct,msg: None, preview_chars: int=35000) -> GenerateManifestResponse:
        if not req.root_dir or not os.path.isdir(req.root_dir):
            raise AppError("INVALID_ROOT","Diretório do repositório inválido.")
        if not os.path.isdir(req.output_dir):
            raise AppError("INVALID_OUTPUT","Diretório de saída inválido.")
        if not req.included_rel_paths:
            raise AppError("EMPTY","Nenhum arquivo selecionado para exportar.")
        included=sorted(list(req.included_rel_paths))
        total=max(1,len(included))
        report(0,f"Lendo {total} arquivos…")
        files=[]
        for i,rel in enumerate(included):
            if is_canceled():
                raise AppError("CANCELED","Operação cancelada pelo usuário.")
            abs_path=os.path.join(req.root_dir,rel)
            content=self._repo.read_text(abs_path)
            if req.minify_remove_blank_lines:
                content=minify_remove_blank_lines(content)
            anchor="f-"+hashlib.sha1(rel.encode("utf-8")).hexdigest()[:10]
            files.append(ManifestFile(abs_path=abs_path, rel_path=rel, anchor=anchor, content=content))
            pct=int((i+1)*100/total)
            if (i%10==0) or (i==total-1):
                report(pct,f"Processando… {i+1}/{total}")
        report(98,"Montando manifesto…")
        md=build_manifest_md(files)
        report(99,"Salvando…")
        out_path=os.path.join(req.output_dir,"manifesto.md")
        with open(out_path,"w",encoding="utf-8",newline="\n") as f:
            f.write(md)
        report(100,"Concluído.")
        return GenerateManifestResponse(out_path,len(files),len(md),estimate_tokens_simple(md),md[:preview_chars])
