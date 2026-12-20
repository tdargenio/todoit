"""Notification seam.

The scheduler hands every reminder to a ``Notifier``. Today that is
``InAppNotifier``: it records the notification in the ``notifications`` table
(Notification center) and returns a toast event for the UI. An EmailNotifier or
push notifier can be plugged in later (or chained) without touching the
scheduler. No network code lives here.
"""
from __future__ import annotations

import sqlite3
from typing import Any, Callable, Protocol, runtime_checkable


@runtime_checkable
class Notifier(Protocol):
    def send(self, notification: dict[str, Any]) -> dict | None:
        """Deliver ``{"text","icon","item_id","kind"}``. May return a UI event."""
        ...


class InAppNotifier:
    def __init__(self, conn: sqlite3.Connection, timestamp: Callable[[], str]):
        self.conn = conn
        self.timestamp = timestamp

    def send(self, notification: dict[str, Any]) -> dict:
        text = str(notification.get("text", ""))
        icon = notification.get("icon") or "ti-bell"
        item_id = notification.get("item_id")
        self.conn.execute(
            "INSERT INTO notifications(text, icon, created_at, read, item_id) VALUES(?,?,?,0,?)",
            (text, icon, self.timestamp(), item_id),
        )
        return {"type": "toast", "icon": icon, "text": text, "item_id": item_id}


class MultiNotifier:
    """Fan out to several notifiers; returns the first UI event produced."""

    def __init__(self, *notifiers: Notifier):
        self.notifiers = notifiers

    def send(self, notification: dict[str, Any]) -> dict | None:
        event = None
        for n in self.notifiers:
            try:
                ev = n.send(notification)
            except Exception:
                continue  # one failing channel (e.g. email) must never break the others
            if event is None:
                event = ev
        return event
