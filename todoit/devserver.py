"""Development only: serve the UI in a normal browser with the real core behind /api.

    set TODOIT_DATA_DIR=<scratch folder>
    python -m todoit.devserver 8766

The desktop app never uses this; it talks to the core over QWebChannel.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

from todoit.core import paths
from todoit.core.scheduler import Scheduler
from todoit.core.service import create_service

UI = Path(__file__).resolve().parent / "ui"


def make_service():
    return create_service(wipe_legacy=False)


SERVICE = None
PENDING_EVENTS: list = []
HUB = None


def hub():
    """Microsoft 365 in the browser preview: a pretend mailbox (no account, no network)."""
    global HUB
    from todoit import m365
    from todoit.mailhub import MailHub
    if HUB is None:
        HUB = MailHub(SERVICE, m365.FakeM365(paths.data_dir()), PENDING_EVENTS.append, paths.data_dir() / "dropped")
    return HUB


def calendar(h, quiet=True):
    from todoit.mailhub import run
    span = h.calendar_window()
    if span:
        PENDING_EVENTS.extend(h.apply_calendar(run(h.net_calendar, *span), quiet))


def m365_call(method: str, p: dict):
    from todoit.mailhub import run
    h = hub()
    if method == "m365.status":
        return h.status()
    if method == "m365.connect":
        res = run(h.net_sign_in, None, False, h.status()["cal_on"])
        PENDING_EVENTS.extend(h.apply_sign_in(res))
        PENDING_EVENTS.extend(h.apply_sync(run(h.net_sync, h.to_sync()), quiet=True))
        calendar(h)
    elif method == "m365.allow_calendar":
        PENDING_EVENTS.extend(h.apply_sign_in(run(h.net_sign_in, None, False, True), cal=True))
        calendar(h)
    elif method == "m365.calendar_off":
        PENDING_EVENTS.append({"type": "m365", **h.calendar_off()})
    elif method == "m365.calendar_sync":
        calendar(h, p.get("quiet", True))
    elif method == "m365.fake_event":  # test helper: something changes in Outlook (fields=None cancels it)
        ev = next(e for e in h.m.events if e["id"] == p["id"])
        h.m.events.remove(ev) if p.get("fields") is None else ev.update(p["fields"])
        calendar(h)
    elif method == "m365.disconnect":
        h.net_sign_out()
        PENDING_EVENTS.extend(h.apply_sign_out())
    elif method == "m365.search":
        res = run(h.net_search, p.get("q", ""))
        PENDING_EVENTS.append({"type": "m365.results", "token": p.get("token"), "ok": res["ok"],
                               "items": res.get("data") or [], "error": res.get("error")})
    elif method == "m365.attach":
        msg = p["message"]
        a, evs = h.apply_attach(run(h.net_fetch, msg), {"id": p["id"], "occ": p.get("occ"), "shared": p.get("shared")}, msg)
        PENDING_EVENTS.extend(evs)
        if a:
            PENDING_EVENTS.extend(h.apply_sync(run(h.net_sync, h.to_sync(a["id"])), quiet=True))
    elif method == "m365.sync":
        if h.status()["signed_in"]:
            PENDING_EVENTS.extend(h.apply_sync(run(h.net_sync, h.to_sync(p.get("att_id"))), quiet=p.get("quiet", True)))
    elif method == "m365.allow_send":
        PENDING_EVENTS.extend(h.apply_sign_in(run(h.net_sign_in, None, True)))
    elif method == "m365.digest_now":
        from todoit.core import digest
        if h.status()["signed_in"]:
            PENDING_EVENTS.extend(h.apply_digest(run(h.net_digest, digest.build(SERVICE)), quiet=False))
    elif method == "m365.fake_reply":  # test helper: someone replies in a thread
        h.m.reply(p.get("conv", "c1"), p.get("who", "Dana Ruiz"), p.get("text", "Following up on this."))
    return {"started": True}


PHONE = None


def phone():
    """Phone sync in the preview: a folder plays the cloud, and /phone-cloud/ serves it to the
    phone app's web preview (mobile/, "Try with this computer")."""
    global PHONE
    from todoit import phonehub
    if PHONE is None:
        PHONE = phonehub.PhoneHub(SERVICE, phonehub.make_account(paths.data_dir()), "dev")
    return PHONE


def phone_dir() -> Path:
    return paths.data_dir() / "phone-cloud"


def phone_call(method: str, p: dict):
    h = phone()
    if method == "phone.status":
        return h.status()
    if method == "phone.connect":
        h.use_folder(str(phone_dir()))
    elif method == "phone.disconnect":
        h.turn_off()
        PENDING_EVENTS.append({"type": "phone", **h.status()})
        return {"started": True}
    if h.status()["on"]:
        out = h.sync_now()
        PENDING_EVENTS.extend(out.pop("events"))
    PENDING_EVENTS.append({"type": "phone", **h.status()})
    return {"started": True}


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        if self.path.startswith("/phone-cloud/"):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, PUT, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def _phone_file(self) -> Path | None:
        rel = self.path.split("?")[0][len("/phone-cloud/"):]
        if not rel or ".." in rel or "\\" in rel:
            return None
        return phone_dir() / rel

    def do_GET(self):
        if not self.path.startswith("/phone-cloud/"):
            return super().do_GET()
        f = self._phone_file()
        if f is not None and self.path.rstrip("/").endswith("/ops"):
            raw = json.dumps(sorted(x.name for x in f.glob("*.json")) if f.exists() else []).encode()
        elif f is not None and f.is_file():
            raw = f.read_bytes()
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_PUT(self):
        f = self._phone_file() if self.path.startswith("/phone-cloud/") else None
        if f is None:
            self.send_response(404)
            self.end_headers()
            return
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        self.send_response(204)
        self.end_headers()

    def do_POST(self):
        global SERVICE
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if True:  # single-threaded server: one sqlite connection, one thread
            if SERVICE is None:
                SERVICE = make_service()
            try:
                if body["method"] == "__tick":
                    PENDING_EVENTS.extend(Scheduler(SERVICE).tick(datetime.now()) or [])
                    if phone().status()["on"]:   # the preview syncs with the phone preview on every tick
                        PENDING_EVENTS.extend(phone().sync_now()["events"])
                    data = PENDING_EVENTS[:]
                    PENDING_EVENTS.clear()
                elif body["method"] == "app.pick_save":
                    data = str(paths.data_dir() / ((body.get("payload") or {}).get("name") or "export.xlsx"))
                elif body["method"] == "license.purchase":
                    PENDING_EVENTS.append({"type": "toast", "icon": "ti-crown", "text": "Purchases work in the Microsoft Store version of ToDo It."})
                    data = {"status": "not_packaged"}
                elif body["method"] in ("app.pick_file", "app.pick_folder", "app.open_path"):
                    data = None  # no native dialogs in the browser preview
                elif body["method"].startswith("m365."):
                    data = m365_call(body["method"], body.get("payload") or {})
                elif body["method"].startswith("phone."):
                    data = phone_call(body["method"], body.get("payload") or {})
                elif body["method"].startswith(("window.", "app.")):
                    data = {"version": "dev", "data_dir": str(paths.data_dir()), "dev": True}
                else:
                    data = SERVICE.dispatch(body["method"], body.get("payload") or {})
                out = {"ok": True, "data": data}
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
        raw = json.dumps(out, default=str).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8766
    HTTPServer(("127.0.0.1", port), partial(Handler, directory=str(UI))).serve_forever()
