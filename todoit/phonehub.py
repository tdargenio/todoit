"""Phone sync between this computer and the ToDo It phone app, through the person's own cloud.

Where the files live (no ToDo It servers):
* OneDrive: the app's own folder in the person's OneDrive (Apps/ToDo It), reached with the
  Files.ReadWrite.AppFolder permission, which can't see any other file in their OneDrive.
  Free personal Microsoft accounts work; Microsoft 365 isn't needed.
* A folder (iCloud Drive, or any synced folder): plain files, used for iCloud and for tests.

Like MailHub, each step has a network half (worker thread, touches only the cloud) and an apply
half (main thread, touches only the Service): pull the phone's actions -> apply them and build
the snapshot -> push the snapshot and delete the applied action files.
"""
from __future__ import annotations

import json
import logging
import os
import platform
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .core import phonesync
from .m365 import GRAPH, M365, TIMEOUT, NotSignedIn

log = logging.getLogger("todoit.phone")

SYNC_EVERY_MS = 90_000
PHONE_SCOPES = ["Files.ReadWrite.AppFolder", "User.Read"]
APPROOT = GRAPH + "/me/drive/special/approot"


# ------------------------------------------------------------------ where the files live
class FolderDrive:
    """Plain files in a folder (iCloud Drive, a synced folder, tests)."""

    kind = "folder"

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def label(self) -> str:
        return str(self.folder)

    def read(self, name: str) -> bytes | None:
        p = self.folder / name
        return p.read_bytes() if p.exists() else None

    def write(self, name: str, data: bytes) -> None:
        p = self.folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)

    def list_ops(self) -> list[str]:
        d = self.folder / phonesync.OPS_DIR
        return sorted(f.name for f in d.glob("*.json")) if d.exists() else []

    def delete_op(self, name: str) -> None:
        try:
            (self.folder / phonesync.OPS_DIR / name).unlink()
        except FileNotFoundError:
            pass


class OneDrive:
    """The ToDo It folder in the person's OneDrive, through Microsoft Graph."""

    kind = "onedrive"

    def __init__(self, account: M365):
        self.m = account

    def label(self) -> str:
        return self.m.status().get("account") or "OneDrive"

    def _req(self, method: str, url: str, **kw):
        with self.m._lock:
            tok = self.m._token()
            r = self.m._session_().request(method, url, timeout=TIMEOUT,
                                           headers={"Authorization": "Bearer " + tok, **kw.pop("headers", {})}, **kw)
        if r.status_code == 401:
            raise NotSignedIn("Your Microsoft sign-in for phone sync expired. Connect again in Settings.")
        return r

    def read(self, name: str) -> bytes | None:
        r = self._req("GET", f"{APPROOT}:/{name}:/content")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.content

    def write(self, name: str, data: bytes) -> None:
        r = self._req("PUT", f"{APPROOT}:/{name}:/content", data=data,
                      headers={"Content-Type": "application/json"})
        r.raise_for_status()

    def list_ops(self) -> list[str]:
        r = self._req("GET", f"{APPROOT}:/{phonesync.OPS_DIR}:/children", params={"$select": "name", "$top": "200"})
        if r.status_code == 404:
            return []
        r.raise_for_status()
        return sorted(i["name"] for i in r.json().get("value", []) if str(i.get("name", "")).endswith(".json"))

    def delete_op(self, name: str) -> None:
        r = self._req("DELETE", f"{APPROOT}:/{phonesync.OPS_DIR}/{name}")
        if r.status_code not in (204, 404):
            r.raise_for_status()


def make_account(data_dir: Path) -> M365:
    """Phone sync's own Microsoft sign-in (separate from email: asks only for its own folder)."""
    if os.environ.get("TODOIT_M365_FAKE") == "1":
        from .m365 import FakeM365
        return FakeM365(data_dir, name="phone", scopes=PHONE_SCOPES)
    return M365(data_dir, name="phone", scopes=PHONE_SCOPES)


def run(fn: Callable, *args: Any) -> dict:
    try:
        return {"ok": True, "data": fn(*args)}
    except NotSignedIn as exc:
        return {"ok": False, "error": str(exc), "signed_out": True}
    except Exception as exc:
        log.warning("phone sync failed: %s", exc)
        return {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------ the hub
class PhoneHub:
    def __init__(self, service, account: M365, app_version: str = ""):
        self.service = service
        self.account = account
        self.app_version = app_version
        self.busy = False
        self._last_key: str | None = None

    # ---- settings
    def _cfg(self) -> dict:
        v = self.service.settings_get("phone_sync")
        return dict(v) if isinstance(v, dict) else {}

    def _save(self, **kw) -> dict:
        c = {**self._cfg(), **kw}
        self.service.settings_set("phone_sync", c)
        return c

    def drive(self):
        c = self._cfg()
        if c.get("via") == "folder" and c.get("folder"):
            return FolderDrive(Path(c["folder"]))
        return OneDrive(self.account)

    def status(self) -> dict:
        c = self._cfg()
        acct = self.account.status()
        on = bool(c.get("on")) and (c.get("via") == "folder" or acct.get("signed_in"))
        return {"on": on, "via": c.get("via") or "onedrive", "account": acct.get("account"),
                "folder": c.get("folder"), "last_ok": c.get("last_ok"), "error": c.get("error"),
                "phone_seen": c.get("phone_seen"), "configured": acct.get("configured", True)}

    # ---- connect / disconnect
    def net_sign_in(self, hwnd: int | None) -> dict:
        return self.account.sign_in(hwnd)

    def apply_sign_in(self, res: dict) -> list[dict]:
        if not res.get("ok"):
            return [{"type": "phone", **self.status()},
                    {"type": "toast", "icon": "ti-alert-triangle", "text": res.get("error") or "Sign-in didn't finish."}]
        self._save(on=True, via="onedrive", error=None)
        self._last_key = None
        return [{"type": "phone", **self.status()},
                {"type": "toast", "icon": "ti-device-mobile", "text": "Phone sync is on. Sign in on your phone with the same Microsoft account."}]

    def use_folder(self, folder: str) -> dict:
        p = Path(folder)
        p.mkdir(parents=True, exist_ok=True)
        self._save(on=True, via="folder", folder=str(p), error=None)
        self._last_key = None
        return self.status()

    def net_sign_out(self) -> dict:
        return self.account.sign_out()

    def turn_off(self) -> dict:
        self._save(on=False, error=None)
        return self.status()

    # ---- one round: pull -> apply -> push
    def net_pull(self, drive) -> list[dict]:
        batches = []
        for name in drive.list_ops()[:100]:
            raw = drive.read(f"{phonesync.OPS_DIR}/{name}")
            try:
                body = json.loads(raw.decode("utf-8")) if raw else None
            except ValueError:
                body = None
            batches.append({"name": name, "body": body})
        return batches

    def apply_pull(self, res: dict) -> tuple[list[dict], dict | None]:
        """Main thread. Returns UI events and what to push (None: nothing to do)."""
        evs: list[dict] = []
        if not res.get("ok"):
            self.busy = False
            self._save(error=res.get("error"))
            if res.get("signed_out"):
                self._save(on=False)
            evs.append({"type": "phone", **self.status()})
            return evs, None
        out = phonesync.apply_ops(self.service, res["data"])
        if out["applied"]:
            self._save(phone_seen=datetime.now().isoformat(timespec="seconds"))
            evs.append({"type": "changed"})
            n = out["applied"]
            evs.append({"type": "toast", "icon": "ti-device-mobile",
                        "text": "1 change from your phone" if n == 1 else f"{n} changes from your phone"})
        snap = phonesync.build_snapshot(self.service, platform.node() or None, self.app_version)
        key = phonesync.snapshot_key(snap)
        data = None if key == self._last_key else json.dumps(snap, default=str).encode("utf-8")
        if data is None and not out["finished"]:
            self.busy = False
            self._save(last_ok=datetime.now().isoformat(timespec="seconds"), error=None)
            return evs, None
        return evs, {"snapshot": data, "key": key, "finished": out["finished"]}

    def net_push(self, drive, push: dict) -> bool:
        if push.get("snapshot") is not None:
            hub = {"computer": platform.node(), "app_version": self.app_version,
                   "updated": datetime.now().isoformat(timespec="seconds")}
            drive.write(phonesync.SNAPSHOT, push["snapshot"])
            drive.write(phonesync.HUB, json.dumps(hub).encode("utf-8"))
        for name in push.get("finished") or []:
            drive.delete_op(name)
        return True

    def apply_push(self, res: dict, push: dict) -> list[dict]:
        self.busy = False
        if res.get("ok"):
            if push.get("snapshot") is not None:
                self._last_key = push.get("key")
            self._save(last_ok=datetime.now().isoformat(timespec="seconds"), error=None)
        else:
            self._save(error=res.get("error"))
            if res.get("signed_out"):
                self._save(on=False)
        return [{"type": "phone", **self.status()}]

    def sync_now(self) -> dict:
        """Run a whole round on this thread (dev server, tests)."""
        drive = self.drive()
        evs, push = self.apply_pull(run(self.net_pull, drive))
        if push is not None:
            evs += self.apply_push(run(self.net_push, drive, push), push)
        return {"events": evs, **self.status()}

    # ---- driving it from an app: bg(tag, fn, *args, **ctx) runs fn on a worker thread and later
    # hands (tag, run-result, ctx) back to on_result on the main thread.
    def start(self, bg) -> dict:
        if self.busy or not self.status()["on"]:
            return {"started": False}
        self.busy = True
        drive = self.drive()
        bg("pull", self.net_pull, drive, drive=drive)
        return {"started": True}

    def connect(self, bg, hwnd: int | None = None) -> dict:
        bg("signin", self.net_sign_in, hwnd)
        return {"started": True}

    def disconnect(self, bg) -> dict:
        self.turn_off()
        bg("signout", self.net_sign_out)
        return {"started": True}

    def on_result(self, tag: str, res: dict, ctx: dict, bg) -> list[dict]:
        try:
            if tag == "signin":
                evs = self.apply_sign_in(res)
                if res.get("ok"):
                    self.start(bg)
                return evs
            if tag == "signout":
                return [{"type": "phone", **self.status()},
                        {"type": "toast", "icon": "ti-device-mobile-off", "text": "Phone sync is off"}]
            if tag == "pull":
                evs, push = self.apply_pull(res)
                if push is not None:
                    bg("push", self.net_push, ctx["drive"], push, push=push)
                return evs
            if tag == "push":
                return self.apply_push(res, ctx["push"])
        except Exception:
            log.exception("phone sync step %s failed", tag)
            self.busy = False
        return []
