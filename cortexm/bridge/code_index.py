"""Deterministic (mu=0) AST-aware code-graph indexer.

Extracts classes, functions, methods, and imports from Python files using
stdlib `ast` (and regex fallback for JS/TS/Go/Rust) into Context-M facts
(`defines_symbol`, `imports`) without any LLM calls.
"""
from __future__ import annotations

import ast
import os
import re
from pathlib import Path

_EXT_LANG = {
    ".py": "python",
    ".js": "js",
    ".ts": "ts",
    ".tsx": "ts",
    ".jsx": "js",
    ".go": "go",
    ".rs": "rust",
}

_GENERIC_DEF = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?(?:function|class|def|func|struct|impl|interface|type)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)


def extract_code_facts(file_path: str) -> list[tuple[str, str, str]]:
    """Return list of (subject, relation, value) triples for a source file."""
    p = Path(file_path)
    if not p.is_file():
        return []
    lang = _EXT_LANG.get(p.suffix.lower())
    if not lang:
        return []
    try:
        src = p.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []

    subj = p.name
    triples: list[tuple[str, str, str]] = []
    if lang == "python":
        try:
            tree = ast.parse(src, filename=str(p))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    triples.append((subj, "defines_symbol", f"fn {node.name} (L{node.lineno})"))
                elif isinstance(node, ast.ClassDef):
                    triples.append((subj, "defines_symbol", f"class {node.name} (L{node.lineno})"))
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        triples.append((subj, "imports", alias.name))
                elif isinstance(node, ast.ImportFrom) and node.module:
                    triples.append((subj, "imports", node.module))
                elif isinstance(node, ast.Call):
                    fn = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                    if fn:
                        triples.append((subj, "calls", fn))
            return triples
        except SyntaxError:
            pass

    for m in _GENERIC_DEF.finditer(src):
        triples.append((subj, "defines_symbol", m.group(1)))
    return triples


def index_directory(memory, root_dir: str, *, user_id: str = "code",
                    max_files: int = 200) -> dict:
    """Index source files under root_dir into Context-M."""
    root = Path(root_dir)
    if not root.exists():
        return {"error": f"path not found: {root_dir}", "files": 0, "facts": 0}
    files_indexed = 0
    facts_added = 0
    skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for fn in filenames:
            if files_indexed >= max_files:
                break
            fp = os.path.join(dirpath, fn)
            triples = extract_code_facts(fp)
            if not triples:
                continue
            files_indexed += 1
            summary = f"{os.path.relpath(fp, root)}: " + ", ".join(
                f"{r} {v}" for _, r, v in triples[:12]
            )
            out = memory.add(summary, user_id=user_id)
            facts_added += out.get("stats", {}).get("facts_inserted", 0)
        if files_indexed >= max_files:
            break
    return {"root": str(root), "files_indexed": files_indexed, "facts_added": facts_added}
