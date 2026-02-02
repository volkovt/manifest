from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple
import fnmatch
import os


def _norm_path(p: str) -> str:
    return (p or "").replace("\\", "/").strip()


def _is_wildcard_leading(p: str) -> bool:
    return p.startswith(("*", "?", "["))


def _is_anchored(p: str) -> bool:
    # estilo gitignore: /foo é ancorado no root do repo
    return p.startswith("/")


def _expand_pattern(raw: str) -> List[str]:
    """
    Expande patterns para casar root e qualquer subpath, sem depender de "**" especial.

    - Se for ancorado (/foo/bar) => remove "/" e NÃO adiciona "**/"
    - Se já começa com "**/" => mantém
    - Se wildcard-leading (*.pyc) => [p, "**/p"]
    - Caso geral => [p, "**/p"]
    """
    p = _norm_path(raw)
    if not p:
        return []

    if _is_anchored(p):
        return [p.lstrip("/")]

    if p.startswith("**/"):
        return [p]

    if _is_wildcard_leading(p):
        return [p, "**/" + p]

    return [p, "**/" + p]


def _candidates_for(rel_path: str) -> List[str]:
    """
    Para diretórios, criamos candidato sintético rel+"/_" para casar patterns ".../**"
    com a pasta em si.
    """
    rel = _norm_path(rel_path).rstrip("/")
    if not rel:
        return [""]
    return [rel, rel + "/_"]


def matches_any_glob(rel_path: str, patterns: Iterable[str]) -> bool:
    rel_candidates = _candidates_for(rel_path)
    for raw in patterns:
        for pat in _expand_pattern(raw):
            for rel in rel_candidates:
                if fnmatch.fnmatch(rel, pat):
                    return True
    return False


def first_matching_glob(rel_path: str, patterns: Iterable[str]) -> str | None:
    rel_candidates = _candidates_for(rel_path)
    for raw in patterns:
        for pat in _expand_pattern(raw):
            for rel in rel_candidates:
                if fnmatch.fnmatch(rel, pat):
                    return _norm_path(raw)
    return None


# ---------------- Gitignore-like rules (precedência + !negation) ----------------

@dataclass(frozen=True)
class MatchRule:
    """
    kind:
      - "exclude" : ignora
      - "include" : re-inclui (negation)
    source:
      - "sqlite" ou "gitignore" (ou outro)
    """
    kind: str  # "exclude" | "include"
    pattern: str
    source: str


def parse_gitignore_lines(lines: Iterable[str]) -> List[MatchRule]:
    """
    Interpreta linhas estilo .gitignore (subset bem útil):
    - suporta comentários (#), linhas vazias
    - suporta negation (!) => include
    - suporta ancoragem com "/" no começo
    - se terminar com "/" => diretório => adiciona "**"
    - ordem importa; last match wins
    """
    out: List[MatchRule] = []

    for ln in lines:
        s = (ln or "").strip()
        if not s or s.startswith("#"):
            continue

        kind = "exclude"
        if s.startswith("!"):
            kind = "include"
            s = s[1:].strip()
            if not s:
                continue

        s = _norm_path(s)

        # diretório
        if s.endswith("/"):
            s = s + "**"

        out.append(MatchRule(kind=kind, pattern=s, source="gitignore"))

    return out


def read_gitignore_rules(root_dir: str) -> List[MatchRule]:
    path = os.path.join(root_dir, ".gitignore")
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    return parse_gitignore_lines(lines)


def match_last_rule(rel_path: str, rules: Iterable[MatchRule]) -> Tuple[Optional[MatchRule], bool]:
    """
    Aplica 'last match wins' e retorna (regra_que_casou_por_ultimo, excluded_bool).

    excluded_bool:
      - True  => excluir
      - False => incluir
    Se nenhuma regra casar => (None, False)
    """
    rel_candidates = _candidates_for(rel_path)
    last: MatchRule | None = None

    for rule in rules:
        if not rule.pattern:
            continue
        for pat in _expand_pattern(rule.pattern):
            for rel in rel_candidates:
                if fnmatch.fnmatch(rel, pat):
                    last = rule

    if last is None:
        return None, False

    return last, (last.kind == "exclude")

def read_gitignore_patterns(root_dir: str) -> List[str]:
    """
    Lê .gitignore e retorna patterns como o usuário escreveria.
    A expansão (root/anywhere) é feita no matcher, não aqui.
    """
    path = os.path.join(root_dir, ".gitignore")
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []

    out: List[str] = []
    for ln in lines:
        s = (ln or "").strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("!"):
            continue

        s = _norm_path(s)
        if s.endswith("/"):
            s = s + "**"

        # mantém como o gitignore escreve (sem expandir aqui)
        out.append(s.lstrip("/"))
    return out


def default_presets() -> List[str]:
    # Presets “amigáveis” (sem expandir aqui).
    return [
        ".git/**",
        "node_modules/**",
        "dist/**",
        "build/**",
        ".venv/**",
        "venv/**",
        "__pycache__/**",
        "*.pyc",
        "*.pyo",
        "*.pyd",
        "*.log",
    ]
