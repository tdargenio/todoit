"""The single object the web UI talks to (exposed over QWebChannel as `api`)."""
from __future__ import annotations

import json
import logging
import traceback
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal, Slot

log = logging.getLogger("todoit.bridge")

# Methods handled here rather than in Service (they touch the window/OS).
WINDOW_METHODS = {"window.titlebar", "app.info", "app.open_data_folder",
                  "app.pick_save", "app.pick_file", "app.pick_folder", "app.pick_files", "app.pick", "app.reveal", "app.open_path",
                  "license.purchase",
                  "m365.status", "m365.connect", "m365.disconnect", "m365.search", "m365.attach", "m365.sync",
                  "m365.allow_send", "m365.digest_now",
                  "m365.allow_calendar", "m365.calendar_off", "m365.calendar_sync",
                  "phone.status", "phone.connect", "phone.disconnect", "phone.sync",
                  "window.pop"}


class Bridge(QObject):
    event = Signal(str)  # JSON pushed to the UI: toast / changed / license

    def __init__(self, service, scheduler, window_hooks=None, parent=None):
        super().__init__(parent)
        self.service = service
        self.scheduler = scheduler
        self.hooks = window_hooks or {}
        self.on_tick = None  # told every minute, after the scheduler ran
        self.on_edit = None  # told after a change made in the main window (pop-out windows follow it)
        self._timer = QTimer(self)
        self._timer.setInterval(60_000)  # short, repeating; never a multi-day timer
        self._timer.timeout.connect(self.tick)

    # ---- called by JS ----------------------------------------------------
    @Slot(str, str, result=str)
    def call(self, method: str, payload: str) -> str:
        raw = self.run(method, payload)
        if self.on_edit:
            self.on_edit(method, raw)
        return raw

    def run(self, method: str, payload: str) -> str:
        try:
            args = json.loads(payload) if payload else {}
            if method in WINDOW_METHODS:
                data = self._window_method(method, args)
            else:
                data = self.service.dispatch(method, args)
            return json.dumps({"ok": True, "data": data}, default=str)
        except Exception as exc:  # never let an exception reach Qt
            log.error("api %s failed: %s\n%s", method, exc, traceback.format_exc())
            return json.dumps({"ok": False, "error": str(exc)})

    @Slot()
    def ready(self):
        """JS calls this once the page is wired up: run the scheduler now, then every minute."""
        self.tick()
        self._timer.start()

    # ---- scheduler ---------------------------------------------------------
    @Slot()
    def tick(self):
        try:
            events = self.scheduler.tick(datetime.now()) or []
        except Exception:
            log.exception("scheduler tick failed")
            return
        if self.on_tick:
            self.on_tick()
        changed = False
        for ev in events:
            self.event.emit(json.dumps(ev, default=str))
            changed = True
        if changed:
            self.event.emit(json.dumps({"type": "changed"}))

    def push(self, ev: dict):
        """Send an event to the UI (main thread only)."""
        self.event.emit(json.dumps(ev, default=str))

    # ---- window-level helpers ----------------------------------------------
    def _window_method(self, method, args):
        hook = self.hooks.get(method)
        if hook is None:
            raise ValueError(f"unknown method {method}")
        return hook(**args)
