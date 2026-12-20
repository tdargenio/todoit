"""Attachments: copy a file into the app's own folder and read email details.

Files are copied (not moved) into ``<data dir>/attachments/<item id>/`` so a task
keeps its documents even if the original is moved, renamed or the email is deleted.
Outlook ``.msg`` and standard ``.eml`` emails get their subject, sender and date read
so they can be listed and tracked like emails, not just files.
"""
from __future__ import annotations

import re
import shutil
import struct
import uuid
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from pathlib import Path

EMAIL_EXT = {".msg", ".eml"}
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_name(name: str, fallback: str = "file") -> str:
    name = _BAD.sub("_", (name or "").strip()).strip(" .")
    return (name or fallback)[:150]


def kind_of(path: Path) -> str:
    if path.is_dir():
        return "folder"
    return "email" if path.suffix.lower() in EMAIL_EXT else "file"


def store(src: Path, dest_dir: Path, name: str | None = None) -> Path:
    """Copy ``src`` into ``dest_dir`` under a unique name; return the new path."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = safe_name(name or src.name)
    dest = dest_dir / f"{uuid.uuid4().hex[:8]}-{name}"
    shutil.copy2(src, dest)
    return dest


# ---------------------------------------------------------------- email details
def email_info(path: Path) -> dict:
    """{subject, sender, sent_at (ISO), message_id} for .eml / .msg; empty values when unreadable.
    message_id is the email's Internet Message-ID, which Microsoft 365 uses to find its thread."""
    try:
        if path.suffix.lower() == ".eml":
            return _eml(path)
        if path.suffix.lower() == ".msg":
            return _msg(path)
    except Exception:  # a broken email is still attached, just without details
        pass
    return {"subject": None, "sender": None, "sent_at": None, "message_id": None}


def _eml(path: Path) -> dict:
    with open(path, "rb") as f:
        m = BytesParser(policy=policy.default).parse(f, headersonly=True)
    sent = None
    if m["date"]:
        try:
            sent = parsedate_to_datetime(str(m["date"])).astimezone().replace(tzinfo=None)
        except (TypeError, ValueError):
            sent = None
    return {"subject": str(m["subject"] or "").strip() or None,
            "sender": _sender(str(m["from"] or "")),
            "sent_at": sent.isoformat(timespec="minutes") if sent else None,
            "message_id": str(m["message-id"] or "").strip() or None}


def _sender(raw: str) -> str | None:
    raw = raw.strip()
    m = re.match(r'^\s*"?([^"<]+?)"?\s*<([^>]+)>', raw)
    if m:
        return m.group(1).strip() or m.group(2).strip()
    return raw or None


def _filetime(v: int) -> datetime | None:
    if not v:
        return None
    dt = datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=v // 10)
    return dt.astimezone().replace(tzinfo=None)


def _msg(path: Path) -> dict:
    import olefile  # Outlook .msg is an OLE compound file

    with olefile.OleFileIO(str(path)) as ole:
        def text(tag: str) -> str | None:
            for suffix, enc in (("001F", "utf-16-le"), ("001E", "cp1252")):
                name = f"__substg1.0_{tag}{suffix}"
                if ole.exists(name):
                    return ole.openstream(name).read().decode(enc, "replace").rstrip("\x00").strip() or None
            return None

        sent = None
        if ole.exists("__properties_version1.0"):
            data = ole.openstream("__properties_version1.0").read()
            for off in range(32, len(data) - 15, 16):  # 32-byte header on the top-level message
                ptype, pid = struct.unpack_from("<HH", data, off)
                if ptype == 0x0040 and pid in (0x0039, 0x0E06):  # client submit time, delivery time
                    sent = _filetime(struct.unpack_from("<Q", data, off + 8)[0])
                    if sent:
                        break
        return {"subject": text("0037"), "sender": text("0C1A") or text("0C1F") or text("5D01"),
                "sent_at": sent.isoformat(timespec="minutes") if sent else None,
                "message_id": text("1035")}  # PR_INTERNET_MESSAGE_ID


# ---------------------------------------------------------------- Outlook drag and drop
def parse_file_group_descriptor(data: bytes) -> list[str]:
    """File names from a Windows FileGroupDescriptorW (what Outlook puts on a drag)."""
    if len(data) < 4:
        return []
    count = struct.unpack_from("<I", data, 0)[0]
    names = []
    for i in range(min(count, 64)):
        off = 4 + i * 592 + 72
        raw = data[off:off + 520]
        if len(raw) < 2:
            break
        names.append(raw.decode("utf-16-le", "replace").split("\x00", 1)[0])
    return names
