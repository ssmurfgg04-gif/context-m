"""Deterministic (mu=0) document, PDF, and transcript ingestion."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

_TEXT_EXTS = {".txt", ".md", ".json", ".csv", ".log"}
_SUB_EXTS = {".srt", ".vtt"}


def _read_pdf(path: Path) -> str:
    try:
        r = subprocess.run(["pdftotext", str(path), "-"],
                           capture_output=True, text=True, timeout=30)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout
    except Exception:
        pass
    try:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception:
        return ""


def _clean_subtitles(raw: str) -> str:
    lines = []
    for ln in raw.splitlines():
        s = ln.strip()
        if not s or s == "WEBVTT" or s.isdigit() or "-->" in s:
            continue
        lines.append(re.sub(r"<[^>]+>", "", s))
    return " ".join(lines)


def extract_document_text(file_path: str) -> str:
    p = Path(file_path)
    if not p.is_file():
        return ""
    ext = p.suffix.lower()
    if ext in _TEXT_EXTS:
        return p.read_text(encoding="utf-8", errors="ignore")
    if ext in _SUB_EXTS:
        return _clean_subtitles(p.read_text(encoding="utf-8", errors="ignore"))
    if ext == ".pdf":
        return _read_pdf(p)
    return ""


def ingest_path(memory, target_path: str, *, user_id: str = "default",
                chunk_chars: int = 800) -> dict:
    p = Path(target_path)
    if not p.exists():
        return {"error": f"not found: {target_path}", "files": 0, "facts": 0}
    files = [p] if p.is_file() else [
        Path(dp) / fn
        for dp, _, fns in os.walk(p)
        for fn in fns
        if Path(fn).suffix.lower() in (_TEXT_EXTS | _SUB_EXTS | {".pdf"})
    ]
    total_facts = 0
    ingested_files = 0
    for fp in files:
        txt = extract_document_text(str(fp)).strip()
        if not txt:
            continue
        ingested_files += 1
        for i in range(0, len(txt), chunk_chars):
            chunk = txt[i:i + chunk_chars].strip()
            if chunk:
                out = memory.add(f"[{fp.name}] {chunk}", user_id=user_id)
                total_facts += out.get("stats", {}).get("facts_inserted", 0)
    return {"files_ingested": ingested_files, "facts_added": total_facts}
