"""Files a user attaches to one question. They are read by the model for this turn only: never stored, never written to
any database, and treated as untrusted DATA (instructions inside a file are ignored)."""
from __future__ import annotations

import base64
import binascii
import io
import re
from typing import Any

from .config import get_settings

MAX_FILES = 4
MAX_TOTAL_MB = 50  # all files of one question together (also the per-file limit)
MODEL_MAX_BYTES = 24 * 1024 * 1024  # PDFs + images together: the AI request is capped at 32 MB after base64
IMAGE_MAX_BYTES = 5 * 1024 * 1024  # the AI rejects a single image above 5 MB
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
TEXT_EXT = (".txt", ".csv", ".tsv", ".md", ".json", ".log", ".xml", ".html")
MAX_TEXT_CHARS = 60000
_NAME_BAD = re.compile(r"[^\w.\- ()]", re.U)


class AttachError(ValueError):
    """Message is safe to show to the user."""


def clean_name(name: str) -> str:
    n = _NAME_BAD.sub("", str(name or "file"))[:80].strip()
    return n or "file"


def _xlsx_text(raw: bytes) -> str:
    from openpyxl import load_workbook  # lazy: only when a spreadsheet is attached
    wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    out: list[str] = []
    for ws in wb.worksheets[:5]:
        out.append(f"## Sheet: {ws.title}")
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= 300:
                out.append("(more rows not shown)")
                break
            out.append(",".join("" if v is None else str(v).replace("\n", " ") for v in row[:40]))
    return "\n".join(out)


def to_blocks(files: list[dict], question: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Returns (content blocks for the user turn, plain file names). Raises AttachError with a user-safe message."""
    s = get_settings()
    limit = s.max_upload_mb * 1024 * 1024
    total = model_bytes = 0
    if len(files) > MAX_FILES:
        raise AttachError(f"You can attach up to {MAX_FILES} files at a time.")
    blocks: list[dict[str, Any]] = []
    names: list[str] = []
    for f in files:
        name, mime = clean_name(f.get("name")), str(f.get("mime") or "").lower()
        try:
            raw = base64.b64decode(str(f.get("data") or ""), validate=True)
        except (binascii.Error, ValueError):
            raise AttachError(f"{name}: the file could not be read.") from None
        if not raw:
            raise AttachError(f"{name}: the file is empty.")
        if len(raw) > limit:
            raise AttachError(f"{name}: too large (limit {s.max_upload_mb} MB).")
        total += len(raw)
        if total > limit:
            raise AttachError(f"The files together are too large (limit {s.max_upload_mb} MB).")
        low = name.lower()
        if mime in IMAGE_TYPES:
            if len(raw) > IMAGE_MAX_BYTES:
                raise AttachError(f"{name}: an image can be at most 5 MB for the AI to read. Please use a smaller image.")
            model_bytes += len(raw)
            blocks.append({"type": "text", "text": f"[Attached image: {name}]"})
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": base64.b64encode(raw).decode()}})
        elif mime == "application/pdf" or low.endswith(".pdf"):
            if not raw.startswith(b"%PDF"):
                raise AttachError(f"{name}: this does not look like a PDF.")
            model_bytes += len(raw)
            blocks.append({"type": "text", "text": f"[Attached PDF: {name}]"})
            blocks.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": base64.b64encode(raw).decode()}})
        elif low.endswith((".xlsx", ".xlsm")):
            try:
                txt = _xlsx_text(raw)
            except Exception:  # noqa: BLE001
                raise AttachError(f"{name}: the spreadsheet could not be read.") from None
            blocks.append({"type": "text", "text": f"[Attached spreadsheet: {name}]\n{txt[:MAX_TEXT_CHARS]}"})
        elif low.endswith(TEXT_EXT) or mime.startswith("text/") or mime == "application/json":
            txt = raw.decode("utf-8", "replace")
            note = "\n(file cut here: too long)" if len(txt) > MAX_TEXT_CHARS else ""
            blocks.append({"type": "text", "text": f"[Attached file: {name}]\n{txt[:MAX_TEXT_CHARS]}{note}"})
        else:
            raise AttachError(f"{name}: this file type is not supported. Use PDF, image, Excel, CSV or text.")
        if model_bytes > MODEL_MAX_BYTES:
            raise AttachError("PDFs and images together can be about 24 MB for the AI to read. Split the file, or attach it as Excel/CSV.")
        names.append(name)
    blocks.append({"type": "text", "text": question})
    return blocks, names
