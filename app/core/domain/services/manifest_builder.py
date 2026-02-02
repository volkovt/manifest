from __future__ import annotations
from dataclasses import dataclass
from typing import Sequence

@dataclass(frozen=True)
class ManifestFile:
    abs_path: str
    rel_path: str
    anchor: str
    content: str

def minify_remove_blank_lines(text: str) -> str:
    out=[]
    for ln in text.splitlines():
        ln2=ln.rstrip()
        if ln2.strip()=="":
            continue
        out.append(ln2)
    return "\n".join(out) + ("\n" if out else "")

def estimate_tokens_simple(text: str) -> int:
    return 0 if not text else max(1,int(len(text)/4))

def build_manifest_md(files: Sequence[ManifestFile]) -> str:
    header="# manifesto\n\n"
    index_title="## Índice\n"
    divider="\n---\n"
    sections=[]
    for f in files:
        sections.append(f"\n## {f.anchor}\n")
        sections.append(f"**Path:** `{f.abs_path}`\n")
        sections.append(f"**Rel:** `{f.rel_path}`\n\n")
        sections.append("```\n")
        sections.append(f.content if f.content.endswith("\n") else f.content+"\n")
        sections.append("```\n")
    body="".join(sections)
    tmp=header+index_title+divider+body
    idx=[]
    for f in files:
        needle=f"\n## {f.anchor}\n"
        pos=tmp.find(needle)
        idx.append(f"- `{f.rel_path}` | `{f.abs_path}` -> [#{f.anchor}](#{f.anchor}) (offset:{pos})\n")
    return header+index_title+"".join(idx)+divider+body
