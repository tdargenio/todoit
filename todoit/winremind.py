"""Hands upcoming reminders to Windows, which shows them even while ToDo It is closed.

Windows keeps scheduled notifications itself, so nothing of ours runs in the background. It works
only in the installed (Store) app, because Windows ties them to the app's identity. Clicking one
opens a ``todoit-app:`` link, declared in the package manifest, which opens that task.
"""
from __future__ import annotations

import hashlib
import logging
import sys
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlencode, urlsplit
from xml.sax.saxutils import escape, quoteattr

from todoit.core import licensing, upcoming

log = logging.getLogger("todoit.winremind")
SCHEME = "todoit-app"
GROUP = "todoit"


def link(item_id: str | None, occ: str | None = None) -> str:
    q = {k: v for k, v in (("id", item_id), ("occ", occ)) if v}
    return f"{SCHEME}:open" + (f"?{urlencode(q)}" if q else "")


def from_link(arg: str) -> dict | None:
    """The task a link points at: {"id", "occ"}, both None for "just open"; None if it isn't ours."""
    u = urlsplit(arg or "")
    if u.scheme != SCHEME:
        return None
    q = parse_qs(u.query)
    return {k: (q.get(k) or [None])[0] for k in ("id", "occ")}


def toast_xml(n: dict) -> str:
    clean = lambda s: "".join(c for c in s if c >= " " or c == "\n")  # XML refuses control characters
    body = f"<text>{escape(clean(n['body']))}</text>" if n["body"] else ""
    return (f'<toast activationType="protocol" launch={quoteattr(link(n["id"], n["occ"]))}>'
            f'<visual><binding template="ToastGeneric"><text>{escape(clean(n["title"]))}</text>{body}</binding></visual></toast>')


def key(n: dict) -> str:
    """Same reminder, same key (Windows allows 16 characters)."""
    return hashlib.sha1((n["at"].isoformat() + toast_xml(n)).encode()).hexdigest()[:15]


class WindowsToasts:
    """The only part that talks to Windows."""

    def __init__(self):
        from winrt.windows.ui.notifications import ToastNotificationManager
        self.n = ToastNotificationManager.create_toast_notifier()

    def blocked(self) -> bool:
        return int(self.n.setting) != 0  # switched off for ToDo It (or for everything) in Windows Settings

    def scheduled(self) -> dict:
        return {t.id: t for t in self.n.get_scheduled_toast_notifications()}

    def add(self, k: str, n: dict) -> None:
        from winrt.windows.data.xml.dom import XmlDocument
        from winrt.windows.ui.notifications import NotificationMirroring, ScheduledToastNotification
        doc = XmlDocument()
        doc.load_xml(toast_xml(n))
        t = ScheduledToastNotification(doc, n["at"].astimezone())
        t.id, t.tag, t.group = k, k, GROUP
        t.notification_mirroring = NotificationMirroring.DISABLED  # task names stay on this PC
        self.n.add_to_schedule(t)

    def remove(self, toast) -> None:
        self.n.remove_from_schedule(toast)


class Reminders:
    def __init__(self, service, toasts=None):
        self.service, self.toasts, self.seen = service, toasts, None
        if toasts is None and sys.platform == "win32" and licensing.is_packaged():
            try:
                self.toasts = WindowsToasts()
            except Exception:
                log.exception("Windows notifications are not available")

    def status(self) -> dict:
        try:
            return {"available": self.toasts is not None, "blocked": bool(self.toasts and self.toasts.blocked())}
        except Exception:
            return {"available": False, "blocked": False}

    def sync(self, active: bool, now: datetime | None = None) -> None:
        """Make what Windows holds match the plan. ``active``: the person is in ToDo It right now, so
        a reminder in the next two minutes will be shown there instead."""
        if self.toasts is None:
            return
        now = now or datetime.now()
        try:
            if active:
                self.seen = now.date()
            want = {key(n): n for n in upcoming.plan(self.service, now, seen_today=self.seen == now.date())
                    if not (active and n["at"] <= now + timedelta(minutes=2))}
            have = self.toasts.scheduled()
            for k in have.keys() - want.keys():
                due = getattr(have[k], "delivery_time", None)
                if due is not None and due <= now.astimezone():
                    continue  # its time has just come: Windows is about to show it
                self.toasts.remove(have[k])
            for k in want.keys() - have.keys():
                if want[k]["at"] > now + timedelta(seconds=5):  # Windows refuses times that have passed
                    self.toasts.add(k, want[k])
        except Exception:
            log.exception("could not update Windows reminders")
