"""Microsoft 365: sign in with Microsoft and follow the email threads attached to tasks.

Read-only (Mail.Read + User.Read): nothing is ever sent, moved or changed in the mailbox.
The sign-in is kept on this PC, encrypted for the signed-in Windows user (DPAPI).
Every network call here blocks: the app runs them on a worker thread (see MailHub).

Setup: put the Application (client) ID of the app's Microsoft Entra registration in CLIENT_ID
(or the TODOIT_M365_CLIENT_ID environment variable while developing). See docs/M365_SETUP.md.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("todoit.m365")

CLIENT_ID = os.environ.get("TODOIT_M365_CLIENT_ID") or "9daecf3d-628a-43e2-8263-28cc6b887e49"  # Entra app "ToDo It" (public client id, not a secret)
AUTHORITY = "https://login.microsoftonline.com/common"  # work, school and personal Microsoft accounts
SCOPES = ["Mail.Read", "User.Read"]
SEND_SCOPES = ["Mail.Send"]   # only asked for when the daily digest email is switched on
GRAPH = "https://graph.microsoft.com/v1.0"
FIELDS = ("id,subject,from,receivedDateTime,sentDateTime,bodyPreview,webLink,conversationId,"
          "internetMessageId,isDraft")
TIMEOUT = 20


class NotSignedIn(Exception):
    """The sign-in is missing or has expired: the person needs to connect again."""


class NeedsPermission(Exception):
    """Signed in, but not yet allowed to send email (the digest needs one more consent)."""


def client_id() -> str:
    return os.environ.get("TODOIT_M365_CLIENT_ID", "").strip() or CLIENT_ID


# ---------------------------------------------------------------- local, encrypted sign-in cache
def _mac():
    try:
        import _todoit_mac  # type: ignore  # the Mac app's Keychain (mac/ToDoIt/PyBridge.c)
        return _todoit_mac
    except ImportError:
        return None


KEYCHAIN_MARK = b"todoit-keychain:v1"


def _protect(data: bytes, key: str = "m365") -> bytes:
    mac = _mac()
    if mac is not None:  # Mac: the token cache lives in the login Keychain; the file only points there
        mac.keychain_set(key, data)
        return KEYCHAIN_MARK
    try:
        import win32crypt  # type: ignore
        return win32crypt.CryptProtectData(data, "ToDo It", None, None, None, 0)
    except ImportError:  # not Windows (tests on other systems): plain
        return data


def _unprotect(data: bytes, key: str = "m365") -> bytes:
    if data == KEYCHAIN_MARK:
        mac = _mac()
        got = mac.keychain_get(key) if mac is not None else None
        if not got:
            raise ValueError("sign-in not in the Keychain")
        return bytes(got)
    try:
        import win32crypt  # type: ignore
        return win32crypt.CryptUnprotectData(data, None, None, None, 0)[1]
    except ImportError:
        return data


def _q(s: str) -> str:
    return str(s).replace("'", "''")


def _local(ts: str | None) -> str | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().replace(tzinfo=None) \
            .isoformat(timespec="minutes")
    except ValueError:
        return None


def to_msg(m: dict, me: str | None = None) -> dict:
    """A Graph message as ToDo It keeps it."""
    frm = (m.get("from") or {}).get("emailAddress") or {}
    addr = (frm.get("address") or "").lower()
    return {"id": m.get("id"), "subject": m.get("subject") or "(no subject)",
            "from": frm.get("name") or frm.get("address"), "at": _local(m.get("receivedDateTime") or m.get("sentDateTime")),
            "preview": (m.get("bodyPreview") or "").strip()[:240], "link": m.get("webLink"),
            "sent": bool(me and addr == me.lower()),
            "conv_id": m.get("conversationId"), "msg_id": m.get("internetMessageId")}


class M365:
    """Talks to Microsoft Graph for one person. Thread-safe for one worker at a time."""

    def __init__(self, data_dir: Path, cid: str | None = None, session: Any = None,
                 app_factory: Callable[..., Any] | None = None, name: str = "m365",
                 scopes: list[str] | None = None):
        self.data_dir = Path(data_dir)
        self.name = name                     # "m365" = email; "phone" = phone sync (its own sign-in)
        self.scopes = list(scopes or SCOPES)
        self.cache_path = self.data_dir / f"{name}.bin"
        self.info_path = self.data_dir / f"{name}.json"  # who is signed in, readable without the network
        self.cid = client_id() if cid is None else cid
        self._session = session
        self._factory = app_factory
        self._app = None
        self._cache = None
        self._me: str | None = None
        self._lock = threading.RLock()

    # ---- state that needs no network (safe on the UI thread)
    def configured(self) -> bool:
        return bool(self.cid)

    def _info(self) -> dict:
        if self.info_path.exists():
            try:
                return json.loads(self.info_path.read_text(encoding="utf-8"))
            except ValueError:
                pass
        return {}

    def status(self) -> dict:
        info = self._info()
        signed = bool(info.get("account")) and self.cache_path.exists()
        return {"configured": self.configured(), "signed_in": signed and self.configured(),
                "account": info.get("account") if signed else None, "name": info.get("name") if signed else None,
                "can_send": bool(signed and info.get("can_send"))}

    # ---- sign-in
    def _session_(self):
        if self._session is None:
            import requests
            self._session = requests.Session()
        return self._session

    def _get_app(self, broker: bool = True):
        if self._app is not None:
            return self._app
        if self._factory is not None:
            self._app = self._factory()
            return self._app
        import msal
        self._cache = msal.SerializableTokenCache()
        if self.cache_path.exists():
            try:
                self._cache.deserialize(_unprotect(self.cache_path.read_bytes(), self.name).decode("utf-8"))
            except Exception:
                log.warning("Microsoft 365 sign-in cache unreadable; starting fresh")
        self._app = msal.PublicClientApplication(self.cid, authority=AUTHORITY, token_cache=self._cache,
                                                 enable_broker_on_windows=broker)
        return self._app

    def _save(self) -> None:
        if self._cache is not None and self._cache.has_state_changed:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_bytes(_protect(self._cache.serialize().encode("utf-8"), self.name))
            self._cache.has_state_changed = False

    def sign_in(self, hwnd: int | None = None, send: bool = False) -> dict:
        """Opens Microsoft's sign-in (the Windows account picker where available, else the browser).
        send=True also asks to send email as you (for the daily digest)."""
        scopes = self.scopes + (SEND_SCOPES if send else [])
        if not self.configured():
            raise RuntimeError("Microsoft 365 isn't set up in this version of ToDo It.")
        with self._lock:
            def cancelled(res):
                return res.get("error") in ("access_denied", "authentication_canceled") or \
                    "cancel" in str(res.get("error_description", "")).lower()

            app = self._get_app()
            try:
                r = app.acquire_token_interactive(scopes, parent_window_handle=hwnd, prompt="select_account")
            except Exception as exc:
                r = {"error": "broker_failed", "error_description": str(exc)}
            if "access_token" not in r and not cancelled(r):
                # the Windows account picker isn't available or failed: sign in in the web browser instead
                log.warning("Windows sign-in failed (%s); using the browser", r.get("error_description") or r.get("error"))
                self._app = None
                app = self._get_app(broker=False)
                r = app.acquire_token_interactive(scopes, prompt="select_account")
            if "access_token" not in r:
                if cancelled(r):
                    raise RuntimeError("Sign-in was cancelled.")
                msg = re.sub(r"^\(pii\)\.?\s*", "", str(r.get("error_description") or r.get("error") or ""))
                raise RuntimeError(f"Microsoft sign-in didn't finish. {msg[:200]}".strip())
            self._save()
            claims = r.get("id_token_claims") or {}
            account = claims.get("preferred_username") or claims.get("email") or ""
            self.data_dir.mkdir(parents=True, exist_ok=True)
            prev = self._info()
            self.info_path.write_text(json.dumps({"account": account, "name": claims.get("name"),
                                                  "can_send": bool(send or (prev.get("can_send") and prev.get("account") == account))}),
                                      encoding="utf-8")
            self._me = None
            return self.status()

    def sign_out(self) -> dict:
        with self._lock:
            try:
                if self.cache_path.exists() and self.configured():
                    app = self._get_app()
                    for a in app.get_accounts():
                        app.remove_account(a)
            except Exception:
                log.warning("couldn't clear the Microsoft account from the sign-in cache", exc_info=True)
            mac = _mac()
            if mac is not None:
                try:
                    mac.keychain_set(self.name, b"")  # empty removes it from the Keychain
                except Exception:
                    pass
            for p in (self.cache_path, self.info_path):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
            self._app = None
            self._cache = None
            self._me = None
            return self.status()

    def _token(self, scopes: list[str] | None = None) -> str:
        if not self.status()["signed_in"]:
            raise NotSignedIn("Not connected to Microsoft 365.")
        app = self._get_app()
        accounts = app.get_accounts()
        r = app.acquire_token_silent(scopes or self.scopes, account=accounts[0]) if accounts else None
        if not r or "access_token" not in r:
            if scopes == SEND_SCOPES and accounts:
                raise NeedsPermission("Allow ToDo It to send the digest email: Settings → Notifications → Allow.")
            raise NotSignedIn("Your Microsoft 365 sign-in expired. Connect again in Settings.")
        self._save()
        return r["access_token"]

    # ---- Graph
    def _get(self, path: str, params: dict | None = None, raw: bool = False):
        with self._lock:
            tok = self._token()
            r = self._session_().get(GRAPH + path, params=params, timeout=TIMEOUT,
                                     headers={"Authorization": "Bearer " + tok, "Prefer": 'outlook.body-content-type="text"'})
            if r.status_code == 401:
                raise NotSignedIn("Your Microsoft 365 sign-in expired. Connect again in Settings.")
            if r.status_code >= 400:
                try:
                    msg = r.json().get("error", {}).get("message")
                except ValueError:
                    msg = None
                raise RuntimeError(msg or f"Microsoft 365 returned {r.status_code}")
            return r.content if raw else r.json()

    def send_mail(self, subject: str, html: str) -> dict:
        """Email yourself (the daily digest). Not kept in Sent Items."""
        to = self.me() or self.status().get("account")
        if not to:
            raise RuntimeError("No email address for this Microsoft account.")
        with self._lock:
            tok = self._token(SEND_SCOPES)
            r = self._session_().post(GRAPH + "/me/sendMail", timeout=TIMEOUT, headers={"Authorization": "Bearer " + tok},
                                      json={"message": {"subject": subject, "body": {"contentType": "HTML", "content": html},
                                                        "toRecipients": [{"emailAddress": {"address": to}}]},
                                            "saveToSentItems": False})
            if r.status_code == 403:
                raise NeedsPermission("Microsoft 365 didn't allow sending. Your IT may need to approve it.")
            if r.status_code >= 400:
                raise RuntimeError(f"Microsoft 365 couldn't send the digest ({r.status_code}).")
        return {"to": to}

    def me(self) -> str | None:
        if self._me is None:
            d = self._get("/me", {"$select": "mail,userPrincipalName"})
            self._me = d.get("mail") or d.get("userPrincipalName") or ""
        return self._me or None

    def find(self, internet_message_id: str) -> dict | None:
        """The mailbox's copy of an attached email, by its Message-ID (any folder)."""
        d = self._get("/me/messages", {"$filter": f"internetMessageId eq '{_q(internet_message_id)}'",
                                       "$select": "id,conversationId", "$top": "1"})
        v = d.get("value") or []
        return v[0] if v else None

    def thread(self, conv_id: str) -> list[dict]:
        """Every message in a conversation, oldest first (inbox, sent and any other folder)."""
        d = self._get("/me/messages", {"$filter": f"conversationId eq '{_q(conv_id)}'", "$select": FIELDS, "$top": "100"})
        me = self.me()
        out = [to_msg(m, me) for m in d.get("value") or [] if not m.get("isDraft")]
        return sorted(out, key=lambda m: m["at"] or "")

    def search(self, q: str = "", top: int = 20) -> list[dict]:
        """Find emails to attach. Empty q = the newest in the inbox."""
        q = re.sub(r'["\\]', " ", q or "").strip()
        if q:
            d = self._get("/me/messages", {"$search": f'"{q}"', "$select": FIELDS, "$top": str(top)})
        else:
            d = self._get("/me/mailFolders/inbox/messages", {"$select": FIELDS, "$top": str(top),
                                                             "$orderby": "receivedDateTime desc"})
        me = self.me()
        return [to_msg(m, me) for m in d.get("value") or [] if not m.get("isDraft")]

    def download(self, message_id: str, dest_dir: Path, subject: str = "") -> Path:
        """Save a message as an .eml file (opens in Outlook) so it's kept with the task."""
        data = self._get(f"/me/messages/{message_id}/$value", raw=True)
        dest_dir.mkdir(parents=True, exist_ok=True)
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", subject or "Email").strip()[:80] or "Email"
        p = dest_dir / f"{name}.eml"
        i = 1
        while p.exists():
            i += 1
            p = dest_dir / f"{name} ({i}).eml"
        p.write_bytes(data)
        return p

    def sync(self, items: list[dict]) -> list[tuple[str, str, list[dict]]]:
        """[(att_id, conv_id, messages)] for attached emails found in this mailbox."""
        out = []
        known: dict[str, list[dict]] = {}
        for it in items:
            try:
                conv = it.get("conv_id")
                if not conv and it.get("msg_id"):
                    hit = self.find(it["msg_id"])
                    conv = hit.get("conversationId") if hit else None
                if not conv:
                    continue  # not in this mailbox (someone else's email, or deleted)
                if conv not in known:
                    known[conv] = self.thread(conv)
                out.append((it["att_id"], conv, known[conv]))
            except NotSignedIn:
                raise
            except Exception:
                log.warning("couldn't refresh an email thread", exc_info=True)
        return out


class FakeM365(M365):
    """Development and tests: a pretend mailbox, no network, no Microsoft account."""

    def __init__(self, data_dir: Path, name: str = "m365", scopes: list[str] | None = None):
        super().__init__(data_dir, cid="fake", name=name, scopes=scopes)
        self.mail: list[dict] = [
            {"id": "m1", "subject": "Q4 numbers", "from": "Dana Ruiz", "at": "2026-12-14T09:12", "conv_id": "c1",
             "msg_id": "<q4@corp.test>", "preview": "Attached are the Q4 numbers for review.", "link": "https://outlook.office.com/mail/m1"},
            {"id": "m2", "subject": "RE: Q4 numbers", "from": "Sam Lee", "at": "2026-12-15T16:40", "conv_id": "c1",
             "msg_id": "<q4-re@corp.test>", "preview": "Looks good, one question on line 12.", "link": "https://outlook.office.com/mail/m2"},
            {"id": "m3", "subject": "Vendor renewal paperwork", "from": "Accounts Payable", "at": "2026-12-16T11:05",
             "conv_id": "c2", "msg_id": "<vendor@corp.test>", "preview": "Please send the signed renewal by Friday.",
             "link": "https://outlook.office.com/mail/m3"},
        ]

    def status(self) -> dict:
        s = super().status()
        s["configured"] = True
        return s

    def sign_in(self, hwnd=None, send=False) -> dict:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_bytes(b"fake")
        can = bool(send or self._info().get("can_send"))
        self.info_path.write_text(json.dumps({"account": "you@corp.test", "name": "You", "can_send": can}), encoding="utf-8")
        return self.status()

    def send_mail(self, subject, html) -> dict:
        self._need()
        if not self.status()["can_send"]:
            raise NeedsPermission("Allow ToDo It to send the digest email: Settings → Notifications → Allow.")
        self.sent = getattr(self, "sent", []) + [{"subject": subject, "html": html}]
        return {"to": "you@corp.test"}

    def sign_out(self) -> dict:
        for p in (self.cache_path, self.info_path):
            p.unlink(missing_ok=True)
        return self.status()

    def _need(self):
        if not self.status()["signed_in"]:
            raise NotSignedIn("Not connected to Microsoft 365.")

    def find(self, internet_message_id):
        self._need()
        return next(({"id": m["id"], "conversationId": m["conv_id"]} for m in self.mail
                     if m["msg_id"] == internet_message_id), None)

    def thread(self, conv_id):
        self._need()
        return sorted([dict(m) for m in self.mail if m["conv_id"] == conv_id], key=lambda m: m["at"])

    def search(self, q="", top=20):
        self._need()
        ql = (q or "").lower()
        hits = [dict(m) for m in self.mail if not ql or ql in (m["subject"] + m["from"] + m["preview"]).lower()]
        return sorted(hits, key=lambda m: m["at"], reverse=True)[:top]

    def download(self, message_id, dest_dir, subject=""):
        self._need()
        m = next(x for x in self.mail if x["id"] == message_id)
        dest_dir.mkdir(parents=True, exist_ok=True)
        p = dest_dir / f"{m['id']}.eml"
        p.write_text(f"Message-ID: {m['msg_id']}\nSubject: {m['subject']}\nFrom: {m['from']} <x@corp.test>\n"
                     f"Date: Mon, 14 Dec 2026 09:12:00 +0000\n\n{m['preview']}\n", encoding="utf-8")
        return p

    def reply(self, conv_id: str, who: str = "Dana Ruiz", text: str = "Following up on this.") -> None:
        n = len(self.mail) + 1
        base = next(m for m in self.mail if m["conv_id"] == conv_id)
        self.mail.append({"id": f"m{n}", "subject": "RE: " + base["subject"].removeprefix("RE: "), "from": who,
                          "at": datetime.now().isoformat(timespec="minutes"), "conv_id": conv_id,
                          "msg_id": f"<r{n}@corp.test>", "preview": text, "link": f"https://outlook.office.com/mail/m{n}"})


def make(data_dir: Path) -> M365:
    if os.environ.get("TODOIT_M365_FAKE") == "1":
        return FakeM365(data_dir)
    return M365(data_dir)
