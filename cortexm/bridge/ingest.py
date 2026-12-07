"""Deterministic (mu=0) document, PDF, and transcript ingestion."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

_TEXT_EXTS = {".txt", ".md", ".json", ".csv", ".log"}
_SUB_EXTS = {".srt", ".vtt"}
_IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
_MEDIA_EXTS = {".mp3", ".wav", ".m4a", ".mp4", ".mkv"}


def _read_docx(path: Path) -> str:
    import zipfile
    import xml.etree.ElementTree as ET
    try:
        with zipfile.ZipFile(path) as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        return " ".join(t.text for t in root.iter() if t.tag.endswith("}t") and t.text)
    except Exception:
        return ""


def _read_ocr(path: Path) -> str:
    try:
        r = subprocess.run(["tesseract", str(path), "stdout"],
                           capture_output=True, text=True, timeout=30)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def _read_media_stt(path: Path) -> str:
    import tempfile
    model = os.path.expanduser("~/.local/share/com.pais.handy/models/ggml-small.bin")
    if not os.path.exists(model):
        return ""
    try:
        with tempfile.TemporaryDirectory() as td:
            wav = os.path.join(td, "a.wav")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path),
                            "-ac", "1", "-ar", "16000", wav], check=True)
            r = subprocess.run(["whisper-cli", "-m", model, "-f", wav, "-nt"],
                               capture_output=True, text=True, timeout=120)
            return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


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
    if ext == ".docx":
        return _read_docx(p)
    if ext in _IMG_EXTS:
        return _read_ocr(p)
    if ext in _MEDIA_EXTS:
        return _read_media_stt(p)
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
