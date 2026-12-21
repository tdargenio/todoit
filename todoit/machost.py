"""The Python side of the Mac app (mac/ToDoIt): the same core, driven by the Swift shell.

The Swift app embeds Python and calls only two functions, from any thread:

    submit(raw)  raw = '{"id": 7, "method": "task.create", "payload": {...}}'
    drain()      -> JSON list of replies {"id": 7, "out": {"ok":..,"data"|"error":..}}
                    and events {"event": {...}} for the page (toasts, "changed", m365 results)

All database work happens on one worker thread (SQLite is single-threaded here); Microsoft 365
network calls run on short-lived threads and hand their results back to that worker, exactly as
the Windows window does with Qt signals. Native things (file pickers, the App Store, opening files)
are done by Swift and never reach this module.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
import traceback
from datetime import datetime
from typing import Any

log = logging.getLogger("todoit.mac")

_inbox: "queue.Queue[tuple]" = queue.Queue()
_out: list = []
_out_lock = threading.Lock()
_thread: threading.Thread | None = None
TICK_S = 60


def _emit(item: dict) -> None:
    with _out_lock:
        _out.append(item)


def push(ev: dict) -> None:
    _emit({"event": ev})


def submit(raw: str) -> None:
    """Queue one call from the page. Never blocks, never raises."""
    start()
    try:
        _inbox.put(("call", json.loads(raw)))
    except Exception as exc:  # malformed: answer it at once
        _emit({"id": None, "out": {"ok": False, "error": f"bad request: {exc}"}})


def drain() -> str:
    """Everything ready for the page since the last drain, as a JSON list."""
    with _out_lock:
        items = _out[:]
        _out.clear()
    return json.dumps(items, default=str)


def start() -> None:
    global _thread
    if _thread is None:
        _thread = threading.Thread(target=_worker, name="todoit-core", daemon=True)
        _thread.start()


def _use_native_browser() -> None:
    """Sign-in pages open through Swift (NSWorkspace): a sandboxed app can't run /usr/bin/open."""
    try:
        import webbrowser

        import _todoit_mac  # type: ignore  # built into the Mac app (mac/ToDoIt/PyBridge.c)

        class _Native(webbrowser.BaseBrowser):
            def open(self, url, new=0, autoraise=True):
                return bool(_todoit_mac.open_url(str(url)))

        webbrowser.register("todoit-native", None, _Native("todoit-native"), preferred=True)
    except Exception:
        pass


class Core:
    """What the Windows MainWindow + Bridge do for the core, without Qt."""

    def __init__(self, service=None, mail=None):
        from todoit import __version__, m365, mailhub, phonehub
        from todoit.core import paths
        from todoit.core.scheduler import Scheduler
        from todoit.core.service import create_service
        self.mailhub = mailhub
        self.service = service or create_service()
        self.scheduler = Scheduler(self.service)
        self.mail = mail or mailhub.MailHub(self.service, m365.make(paths.data_dir()), push, paths.data_dir() / "dropped")
        self.ticking = False
        self.syncing = False
        self.cal_syncing = False
        self.next_tick = 0.0
        self.next_mail = time.monotonic() + 6
        self.phonehub = phonehub
        self.phone = phonehub.PhoneHub(self.service, phonehub.make_account(paths.data_dir()), __version__)
        self.next_phone = time.monotonic() + 8

    # ---- page calls
    def call(self, method: str, args: dict) -> Any:
        if method == "__ready":
            self.ticking = True
            self.next_tick = 0
            return True
        if method == "license.apple":  # Swift reports the App Store subscription
            self.service.settings_set("apple_store", {"addon_active": bool(args.get("active")),
                                                      "checked_at": datetime.now().isoformat(timespec="seconds")})
            return self.service.license_status()
        if method.startswith("m365."):
            return self.m365(method, args)
        if method == "phone.status":
            return self.phone.status()
        if method == "phone.connect":
            return self.phone.connect(self.phone_bg)
        if method == "phone.disconnect":
            return self.phone.disconnect(self.phone_bg)
        if method == "phone.sync":
            return self.phone.start(self.phone_bg)
        return self.service.dispatch(method, args)

    def tick(self) -> None:
        try:
            events = self.scheduler.tick(datetime.now()) or []
        except Exception:
            log.exception("scheduler tick failed")
            return
        for ev in events:
            push(ev)
        if events:
            push({"type": "changed"})

    # ---- Microsoft 365 (network on a thread, database here)
    def bg(self, tag: str, fn, *args, **ctx) -> dict:
        def work():
            _inbox.put(("mail", tag, self.mailhub.run(fn, *args), ctx))
        threading.Thread(target=work, daemon=True, name=f"m365-{tag}").start()
        return {"started": True}

    def phone_bg(self, tag: str, fn, *args, **ctx) -> None:
        def work():
            _inbox.put(("phone", tag, self.phonehub.run(fn, *args), ctx))
        threading.Thread(target=work, daemon=True, name=f"phone-{tag}").start()

    def on_phone(self, tag: str, res: dict, ctx: dict) -> None:
        for e in self.phone.on_result(tag, res, ctx, self.phone_bg):
            push(e)

    def m365(self, method: str, a: dict):
        m = self.mail
        if method == "m365.status":
            return m.status()
        if method == "m365.connect":
            return self.bg("signin", m.net_sign_in, None, False, m.status()["cal_on"])
        if method == "m365.allow_calendar":
            return self.bg("signin", m.net_sign_in, None, False, True, cal=True)
        if method == "m365.calendar_off":
            st = m.calendar_off()
            push({"type": "m365", **st})
            return st
        if method == "m365.calendar_sync":
            return self.calendar(a.get("quiet", True))
        if method == "m365.allow_send":
            return self.bg("signin", m.net_sign_in, None, True)
        if method == "m365.disconnect":
            return self.bg("signout", m.net_sign_out)
        if method == "m365.search":
            return self.bg("search", m.net_search, a.get("q", ""), token=a.get("token", ""))
        if method == "m365.attach":
            return self.bg("fetch", m.net_fetch, a["message"],
                           task={"id": a["id"], "occ": a.get("occ"), "shared": a.get("shared", False)}, message=a["message"])
        if method == "m365.sync":
            return self.sync(a.get("att_id"), a.get("quiet", True))
        if method == "m365.digest_now":
            return self.digest(force=True)
        raise ValueError(f"unknown method {method}")

    def sync(self, att_id=None, quiet=True) -> dict:
        if not self.mail.status()["signed_in"] or (self.syncing and not att_id):
            return {"started": False}
        items = self.mail.to_sync(att_id)
        if not items:
            return {"started": False}
        if not att_id:
            self.syncing = True
        return self.bg("sync", self.mail.net_sync, items, quiet=quiet)

    def calendar(self, quiet=True) -> dict:
        span = None if self.cal_syncing else self.mail.calendar_window()
        if not span:
            return {"started": False}
        self.cal_syncing = True
        return self.bg("calendar", self.mail.net_calendar, *span, quiet=quiet)

    def digest(self, force=False) -> dict:
        from todoit.core import digest
        d = digest.build(self.service) if force and self.mail.status()["signed_in"] else self.mail.digest_due(self.service.now())
        if not d:
            return {"started": False}
        return self.bg("digest", self.mail.net_digest, d, force=force)

    def on_mail(self, tag: str, res: dict, ctx: dict) -> None:
        m, evs = self.mail, []
        try:
            if tag == "signin":
                evs = m.apply_sign_in(res, ctx.get("cal", False))
                if res.get("ok"):
                    self.calendar(quiet=False)
                    self.sync(quiet=False)
            elif tag == "signout":
                evs = m.apply_sign_out()
            elif tag == "calendar":
                self.cal_syncing = False
                evs = m.apply_calendar(res, ctx.get("quiet", True))
            elif tag == "sync":
                self.syncing = False
                evs = m.apply_sync(res, ctx.get("quiet", True))
            elif tag == "search":
                if res.get("signed_out"):
                    m.m.sign_out()
                    evs.append({"type": "m365", **m.status()})
                evs.append({"type": "m365.results", "token": ctx.get("token"), "ok": bool(res.get("ok")),
                            "items": res.get("data") or [], "error": res.get("error")})
            elif tag == "digest":
                evs = m.apply_digest(res, quiet=not ctx.get("force"))
            elif tag == "fetch":
                a, evs = m.apply_attach(res, ctx["task"], ctx["message"])
                if a:
                    self.sync(att_id=a["id"], quiet=True)
        except Exception:
            log.exception("Microsoft 365 result failed")
        for e in evs:
            push(e)

    def timers(self) -> None:
        now = time.monotonic()
        if self.ticking and now >= self.next_tick:
            self.next_tick = now + TICK_S
            self.tick()
        if now >= self.next_phone:
            self.next_phone = now + self.phonehub.SYNC_EVERY_MS / 1000
            try:
                self.phone.start(self.phone_bg)
            except Exception:
                log.exception("phone timer failed")
        if now >= self.next_mail:
            self.next_mail = now + self.mailhub.SYNC_EVERY_MS / 1000
            try:
                self.sync(quiet=True)
                self.calendar()
                self.digest()
            except Exception:
                log.exception("mail timer failed")


def handle(core: Core, msg: dict) -> dict:
    try:
        data = core.call(msg.get("method", ""), msg.get("payload") or {})
        return {"ok": True, "data": json.loads(json.dumps(data, default=str))}
    except Exception as exc:  # never let an exception reach the page
        log.error("api %s failed: %s\n%s", msg.get("method"), exc, traceback.format_exc())
        return {"ok": False, "error": str(exc)}


def _worker() -> None:
    try:
        from todoit.core import paths
        logging.basicConfig(filename=str(paths.data_dir() / "todoit.log"), level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        from todoit import __version__
        log.info("ToDo It %s (Mac) starting (data: %s)", __version__, paths.data_dir())
        _use_native_browser()
        core = Core()
    except Exception as exc:
        err = f"ToDo It couldn't open its data: {exc}"
        log.exception(err)
        while True:  # answer every call with the error, so the page can say so
            item = _inbox.get()
            if item[0] == "call":
                _emit({"id": item[1].get("id"), "out": {"ok": False, "error": err}})
    while True:
        try:
            item = _inbox.get(timeout=1.0)
        except queue.Empty:
            item = None
        if item is not None:
            if item[0] == "call":
                _emit({"id": item[1].get("id"), "out": handle(core, item[1])})
            elif item[0] == "mail":
                core.on_mail(item[1], item[2], item[3])
            elif item[0] == "phone":
                core.on_phone(item[1], item[2], item[3])
        core.timers()
