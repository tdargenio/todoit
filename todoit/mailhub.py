"""Connects Microsoft 365 to the task list.

Every operation has a network half (run on a worker thread, touches only M365) and an apply
half (run on the main thread, touches only the Service/database). The desktop app runs the
halves on different threads; the dev server runs them back to back.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable

from .core import digest, meetings
from .m365 import M365, NeedsPermission, NotSignedIn

log = logging.getLogger("todoit.mailhub")

SYNC_EVERY_MS = 5 * 60_000


class MailHub:
    def __init__(self, service, m365: M365, push: Callable[[dict], None], drop_dir: Path):
        self.service = service
        self.m = m365
        self.push = push
        self.drop_dir = Path(drop_dir)

    # ------------------------------------------------------------ status / sign-in
    def status(self) -> dict:
        g = self.service._get
        return {**self.m.status(), "cal_on": bool(g("cal_on", False)), "cal_at": g("cal_at")}

    def net_sign_in(self, hwnd: int | None, send: bool = False, cal: bool = False) -> dict:
        return self.m.sign_in(hwnd, send, cal)

    def apply_sign_in(self, res: dict, cal: bool = False) -> list[dict]:
        if not res.get("ok"):
            return [{"type": "m365", **self.status()},
                    {"type": "toast", "icon": "ti-alert-triangle", "text": res.get("error") or "Sign-in failed."}]
        st, s = res["data"], self.service
        if s._get("cal_account") not in (None, st.get("account")):  # someone else's meetings don't stay
            s.meetings_clear()
        s.settings_set("cal_account", st.get("account"))
        if cal:
            s.settings_set("cal_on", True)
            s.settings_set("cal_area", "personal" if st.get("personal") else "work")
            return [{"type": "m365", **self.status()},
                    {"type": "toast", "icon": "ti-calendar-event", "text": "Your Outlook meetings are on their way"}]
        return [{"type": "m365", **self.status()},
                {"type": "toast", "icon": "ti-brand-office", "text": f"Connected to Microsoft 365 as {st.get('account') or 'you'}"}]

    def net_sign_out(self) -> dict:
        return self.m.sign_out()

    def apply_sign_out(self) -> list[dict]:
        self.calendar_off()
        self.service.settings_set("cal_account", None)
        return [{"type": "m365", **self.status()},
                {"type": "toast", "icon": "ti-plug-connected-x", "text": "Disconnected from Microsoft 365"},
                {"type": "changed"}]

    # ------------------------------------------------------------ calendar (read-only)
    def calendar_window(self) -> tuple[str, str] | None:
        """What to ask Outlook for, or None when the calendar is off or not connected."""
        st = self.status()
        return self.service.meetings_window() if st["signed_in"] and st["cal_on"] and st["can_cal"] else None

    def net_calendar(self, start: str, end: str) -> list[dict]:
        return self.m.calendar(start, end)

    def apply_calendar(self, res: dict, quiet: bool = True) -> list[dict]:
        if not self.service._get("cal_on", False):  # switched off while Outlook was answering
            return []
        if not res.get("ok"):
            evs: list[dict] = []
            if res.get("signed_out"):
                self.m.sign_out()
            elif res.get("needs_permission"):
                self.m.forget_calendar()
            elif quiet:
                return evs
            return [{"type": "m365", **self.status()}, {"type": "toast", "icon": "ti-calendar-x", "text": res.get("error")
                    if res.get("signed_out") or res.get("needs_permission") else "Couldn't reach Outlook to check your meetings."}]
        def stored():
            return [tuple(r) for r in self.service.conn.execute("SELECT * FROM meetings ORDER BY id")]
        before = stored()
        news = self.service.meetings_sync(res["data"])
        evs = [{"type": "m365", **self.status()}]
        if news or stored() != before:  # nothing new: leave the page as it is
            evs.append({"type": "changed"})
        if len(news) == 1:
            evs.append({"type": "toast", "icon": "ti-calendar-event", "text": meetings.news_text(news[0])})
        elif news:
            evs.append({"type": "toast", "icon": "ti-calendar-event",
                        "text": f"{len(news)} meetings on your tasks changed in Outlook. See the bell for details."})
        return evs

    def calendar_off(self) -> dict:
        self.service.settings_set("cal_on", False)
        self.service.meetings_clear()
        return self.status()

    # ------------------------------------------------------------ thread sync
    def to_sync(self, att_id: str | None = None) -> list[dict]:
        items = self.service.mail_to_sync()
        return [i for i in items if i["att_id"] == att_id] if att_id else items

    def net_sync(self, items: list[dict]) -> list:
        return self.m.sync(items) if items else []

    def apply_sync(self, res: dict, quiet: bool = False) -> list[dict]:
        evs: list[dict] = []
        if not res.get("ok"):
            if res.get("signed_out"):
                self.m.sign_out()
                evs.append({"type": "m365", **self.status()})
                if not quiet:
                    evs.append({"type": "toast", "icon": "ti-plug-connected-x", "text": res.get("error")})
            elif not quiet:
                evs.append({"type": "toast", "icon": "ti-wifi-off", "text": "Couldn't reach Microsoft 365 to check for new emails."})
            return evs
        fresh_total, last = 0, None
        for att_id, conv, msgs in res["data"]:
            try:
                fresh = self.service.mail_set_thread(att_id, conv, msgs)
            except ValueError:  # attachment removed meanwhile
                continue
            if fresh:
                fresh_total += len(fresh)
                last = fresh[-1]
        if fresh_total:
            who = last.get("from") or "someone"
            evs.append({"type": "toast", "icon": "ti-mail",
                        "text": f"New reply from {who}" if fresh_total == 1 else f"{fresh_total} new emails on your tasks"})
        evs.append({"type": "changed"})
        return evs

    # ------------------------------------------------------------ search and attach from the mailbox
    def net_search(self, q: str) -> list[dict]:
        return self.m.search(q)

    def net_fetch(self, message: dict) -> str:
        return str(self.m.download(message["id"], self.drop_dir, message.get("subject") or ""))

    def apply_attach(self, res: dict, task: dict, message: dict) -> tuple[dict | None, list[dict]]:
        if not res.get("ok"):
            return None, [{"type": "toast", "icon": "ti-alert-triangle", "text": res.get("error") or "Couldn't get that email."}]
        a = self.service.attachments_add(id=task["id"], path=res["data"], occ=task.get("occ"),
                                         shared=bool(task.get("shared")))
        a = self.service.mail_link(a["id"], msg_id=message.get("msg_id"), conv_id=message.get("conv_id"))
        return a, [{"type": "toast", "icon": "ti-mail", "text": f"Attached “{message.get('subject') or 'email'}”. New replies will show up here."},
                   {"type": "changed"}]


    # ------------------------------------------------------------ daily digest email
    def digest_due(self, now) -> dict | None:
        """The digest to send now, or None: switched on, connected, not sent today, after 7 am."""
        g = self.service._get
        if not g("digest_email", False) or not self.m.status()["signed_in"]:
            return None
        if g("digest_last") == now.date().isoformat() or now.hour < 7:
            return None
        return digest.build(self.service)

    def net_digest(self, d: dict) -> dict:
        return self.m.send_mail(digest.subject(d), digest.html(d))

    def apply_digest(self, res: dict, quiet: bool = True) -> list[dict]:
        if res.get("ok"):
            self.service.settings_set("digest_last", self.service.today_date().isoformat())
            return [] if quiet else [{"type": "toast", "icon": "ti-mail-check", "text": f"Digest sent to {res['data'].get('to')}"}]
        self.service.settings_set("digest_last", self.service.today_date().isoformat())  # one try a day, never every 5 minutes
        return [{"type": "toast", "icon": "ti-mail-x", "text": res.get("error") or "Couldn't send the digest."}]


def run(fn: Callable, *args: Any) -> dict:
    """Run a network half, turning failures into a result the apply half understands."""
    try:
        return {"ok": True, "data": fn(*args)}
    except NotSignedIn as exc:
        return {"ok": False, "error": str(exc), "signed_out": True}
    except NeedsPermission as exc:
        return {"ok": False, "error": str(exc), "needs_permission": True}
    except Exception as exc:
        log.warning("Microsoft 365 call failed: %s", exc)
        return {"ok": False, "error": str(exc)}
