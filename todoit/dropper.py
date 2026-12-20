"""Catch files and Outlook emails dragged onto the window and hand them to the page.

Drops from File Explorer arrive as file URLs. Emails dragged out of Outlook arrive as
"virtual files" (FileGroupDescriptorW + FileContents) that have no path, so they are
written to a staging folder first; if Outlook does not hand over the bytes, the selected
messages are saved through Outlook itself. The page decides which task they belong to
from where they were dropped.
"""
from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt

from todoit.core import attach, paths

log = logging.getLogger("todoit.drop")

FGD = 'application/x-qt-windows-mime;value="FileGroupDescriptorW"'
FCONTENTS = 'application/x-qt-windows-mime;value="FileContents"'


def staging_dir() -> Path:
    d = paths.data_dir() / "dropped"
    d.mkdir(parents=True, exist_ok=True)
    # tidy anything left from earlier sessions that was never attached (older than a day)
    cutoff = time.time() - 86400
    for f in d.iterdir():
        try:
            if f.is_file() and f.stat().st_mtime < cutoff:
                f.unlink()
        except OSError:
            pass
    return d


def _local_files(md) -> list[str]:
    return [u.toLocalFile() for u in md.urls() if u.isLocalFile() and u.toLocalFile()] if md.hasUrls() else []


def _is_external(md) -> bool:
    return bool(_local_files(md)) or FGD in md.formats()


def _outlook_selection(dest: Path) -> list[str]:
    """Save the messages selected in classic Outlook (the ones being dragged) as .msg."""
    try:
        import win32com.client  # pywin32
        ol = win32com.client.GetActiveObject("Outlook.Application")
        sel = ol.ActiveExplorer().Selection
        out = []
        for i in range(1, min(sel.Count, 20) + 1):
            item = sel.Item(i)
            p = dest / f"{uuid.uuid4().hex[:6]}-{attach.safe_name(getattr(item, 'Subject', '') or 'Email')}.msg"
            item.SaveAs(str(p), 3)  # olMSG
            out.append(str(p))
        return out
    except Exception as exc:
        log.info("outlook selection save failed: %s", exc)
        return []


def extract(md) -> list[str]:
    files = _local_files(md)
    if files:
        return files
    if FGD not in md.formats():
        return []
    dest = staging_dir()
    names = attach.parse_file_group_descriptor(bytes(md.data(FGD)))
    data = bytes(md.data(FCONTENTS)) if FCONTENTS in md.formats() else b""
    if len(names) == 1 and data:
        p = dest / f"{uuid.uuid4().hex[:6]}-{attach.safe_name(names[0], 'Email.msg')}"
        p.write_bytes(data)
        return [str(p)]
    return _outlook_selection(dest)


class DropCatcher(QObject):
    """Event filter for the web view's inner widget."""

    def __init__(self, push, parent=None):
        super().__init__(parent)
        self.push = push
        self.active = False
        self._last = 0.0

    def eventFilter(self, obj, ev):  # noqa: N802 (Qt name)
        t = ev.type()
        if t == QEvent.Type.DragLeave:
            if self.active:
                self.active = False
                self.push({"type": "drag", "state": "leave"})
            return False
        if t not in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop):
            return False
        md = ev.mimeData()
        if not _is_external(md):
            return False  # drags inside the page (cards, steps) stay with the page
        pos = ev.position()
        x, y = round(pos.x()), round(pos.y())
        if t in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            ev.setDropAction(Qt.DropAction.CopyAction)
            ev.accept()
            now = time.monotonic()
            if t == QEvent.Type.DragEnter or now - self._last > 0.05:
                self._last = now
                self.active = True
                self.push({"type": "drag", "state": "over", "x": x, "y": y})
            return True
        ev.setDropAction(Qt.DropAction.CopyAction)
        ev.accept()
        self.active = False
        try:
            files = extract(md)
        except Exception:
            log.exception("drop failed")
            files = []
        self.push({"type": "drop", "files": files, "x": x, "y": y})
        return True
