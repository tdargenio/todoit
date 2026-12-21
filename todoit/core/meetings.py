"""Outlook meetings, shown next to tasks and linked to them. Read-only: the calendar is never changed.

Meetings live in their own table and are replaced on every refresh. A meeting can be linked to the
tracker two ways: as a step of a task ("Riverside close review" on "Quarter-end close: Riverside"),
or as a task of its own. The link follows the meeting: moved in Outlook, moved here.
Phone sync never includes meetings (only the steps and tasks made from them, like any other).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from .db import transaction

AUTO_DAYS = 14          # "always do this" links meetings this far ahead, so a daily one doesn't add 90 steps
DAY_START, DAY_END = 9 * 60, 17 * 60


def _mins(t: str) -> int:
    return int(t[:2]) * 60 + int(t[3:5])


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _days_apart(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


class Meetings:
    """Mixed into Service."""

    # ------------------------------------------------------------ refresh from Outlook
    def meetings_window(self) -> tuple[str, str]:
        """The days kept here: from just before this month to about three months ahead."""
        t = self.today_date()
        return (t.replace(day=1) - timedelta(days=7)).isoformat(), (t + timedelta(days=92)).isoformat()

    def meetings_sync(self, events: list[dict]) -> list[dict]:
        """Replace the stored meetings with ``events``. Returns what happened to linked ones:
        [{"what": "moved" | "gone", "kind", "subject", "task", "id", "date", "time"}]"""
        news: list[dict] = []
        today = self.today_date().isoformat()
        fresh = {e["id"]: e for e in events}
        with transaction(self.conn):
            old = {r["id"]: r for r in self.conn.execute("SELECT * FROM meetings")}
            added = [e for i, e in fresh.items() if i not in old]
            for r in old.values():
                if r["id"] in fresh:
                    continue
                if r["item_id"] or r["hidden"]:  # a moved repeat can come back under a new id
                    near = [e for e in added if r["series_id"] and e.get("series_id") == r["series_id"]
                            and _days_apart(e["date"], r["date"]) <= 6]
                    if near:
                        e = min(near, key=lambda x: _days_apart(x["date"], r["date"]))
                        added.remove(e)
                        self.conn.execute("UPDATE meetings SET id = ? WHERE id = ?", (e["id"], r["id"]))
                        continue
                link = self._meeting_link(r)
                if link and r["date"] >= today and not link["done"]:
                    if link["kind"] == "step":
                        self.step_remove(link["id"], link["step_id"])
                    news.append({"what": "gone", "kind": link["kind"], "subject": r["subject"], "task": link["title"],
                                 "id": link["id"]})
                self.conn.execute("DELETE FROM meetings WHERE id = ?", (r["id"],))
            hide = {k for k, u in self._meeting_rules().items() if u["mode"] == "hide"}
            for e in fresh.values():
                r = self.conn.execute("SELECT * FROM meetings WHERE id = ?", (e["id"],)).fetchone()
                vals = (e.get("series_id"), e["subject"], e["date"], e.get("start"), e.get("end"), e["end_date"],
                        int(e.get("minutes") or 0), 1 if e.get("all_day") else 0, e.get("location"), e.get("organizer"),
                        e.get("online"), e.get("web"), e.get("show_as"), 1 if e.get("tentative") else 0, e["id"])
                if r is None:
                    self.conn.execute(
                        "INSERT INTO meetings(series_id, subject, date, start, end, end_date, minutes, all_day, location, "
                        "organizer, online, web, show_as, tentative, id, hidden) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (*vals, 1 if e.get("series_id") in hide else 0))
                    continue
                self.conn.execute(
                    "UPDATE meetings SET series_id=?, subject=?, date=?, start=?, end=?, end_date=?, minutes=?, all_day=?, "
                    "location=?, organizer=?, online=?, web=?, show_as=?, tentative=? WHERE id=?", vals)
                if (r["date"], r["start"]) == (e["date"], e.get("start")):
                    continue
                link = self._meeting_link(r)
                if not link or link["done"]:
                    continue
                if link["kind"] == "step":
                    self._set_step(link["id"], link["occ"] or "", link["step_id"], None, e["date"])
                else:
                    self.task_update(link["id"], {"date": e["date"], "time": e.get("start"),
                                                  "duration_min": e.get("minutes") or None})
                news.append({"what": "moved", "kind": link["kind"], "subject": e["subject"], "task": link["title"],
                             "id": link["id"], "date": e["date"], "time": e.get("start")})
            self._apply_meeting_rules()
            for n in news:
                self.conn.execute("INSERT INTO notifications(text, icon, created_at, read, item_id) VALUES(?,?,?,0,?)",
                                  (news_text(n), "ti-calendar-x" if n["what"] == "gone" else "ti-calendar-event",
                                   self._ts(), n["id"]))
        self._set("cal_at", self._ts())
        return news

    def _apply_meeting_rules(self, series: str | None = None) -> int:
        """'Always do this' for a repeating meeting: link the coming ones."""
        t = self.today_date()
        n = 0
        for r in self.conn.execute(
                "SELECT m.*, u.mode, u.item_id AS to_id FROM meetings m JOIN meeting_rules u ON u.key = m.series_id "
                "WHERE u.mode IN ('step','task') AND m.link_kind IS NULL AND m.hidden = 0 AND m.date >= ? AND m.date <= ? "
                "ORDER BY m.date", (t.isoformat(), (t + timedelta(days=AUTO_DAYS)).isoformat())).fetchall():
            if series and r["series_id"] != series:
                continue
            if r["mode"] == "task":
                self._link_as_task(r)
            else:
                dst = self.conn.execute("SELECT * FROM items WHERE id = ? AND deleted_at IS NULL", (r["to_id"],)).fetchone()
                if dst is None or (not dst["rule"] and dst["done_at"]):  # finished or deleted: the rule ends with it
                    self.conn.execute("DELETE FROM meeting_rules WHERE key = ?", (r["series_id"],))
                    continue
                self._link_as_step(r, dst)
            n += 1
        return n

    def meetings_clear(self) -> None:
        """Calendar switched off or a different account: forget the meetings. Steps and tasks stay."""
        with transaction(self.conn):
            self.conn.execute("DELETE FROM meetings")
            self.conn.execute("DELETE FROM meeting_rules")
        self._set("cal_at", None)

    # ------------------------------------------------------------ reading
    def _meeting_row(self, id: str):
        r = self.conn.execute("SELECT * FROM meetings WHERE id = ?", (id,)).fetchone()
        if r is None:
            raise ValueError("That meeting isn't on your calendar any more")
        return r

    def _meeting_link(self, r) -> dict | None:
        """The step or task a meeting became, or None (also when that was deleted since)."""
        if not r["item_id"] or r["link_kind"] not in ("step", "task"):
            return None
        row = self.conn.execute("SELECT * FROM items WHERE id = ? AND deleted_at IS NULL", (r["item_id"],)).fetchone()
        out = None
        if row is not None and r["link_kind"] == "task":
            out = {"kind": "task", "id": row["id"], "occ": None, "step_id": None, "title": row["title"],
                   "done": row["done_at"] is not None, "date": row["date"], "category": row["category"]}
        elif row is not None:
            key = r["occ_key"] or ""
            st = next((s for s in self._steps_for(row, key, key or row["date"]) if s["id"] == r["step_id"]), None)
            if st:
                out = {"kind": "step", "id": row["id"], "occ": key or None, "step_id": r["step_id"],
                       "title": row["title"], "done": bool(st["done"]), "date": r["date"], "category": row["category"]}
        if out is None:  # deleted by the person: leave this meeting alone from now on
            self.conn.execute("UPDATE meetings SET link_kind = 'off', item_id = NULL, step_id = NULL WHERE id = ?", (r["id"],))
        return out

    def _meeting(self, r, rules: dict, suggest: bool = False, cands: list | None = None, memo: dict | None = None) -> dict:
        link = self._meeting_link(r)
        rule = rules.get(r["series_id"]) if r["series_id"] else None
        out = {k: r[k] for k in ("id", "subject", "date", "start", "end", "end_date", "minutes", "location", "organizer",
                                 "online", "web", "show_as")}
        out |= {"all_day": bool(r["all_day"]), "tentative": bool(r["tentative"]), "repeats": bool(r["series_id"]),
                "hidden": bool(r["hidden"]), "link": link, "always": rule["mode"] if rule else None, "suggest": None}
        muted = any(rules.get(k, {}).get("mode") == "nosuggest" for k in (r["series_id"], r["id"]) if k)
        if suggest and not link and not muted and r["link_kind"] is None and r["date"] >= self.today_date().isoformat():
            memo = {} if memo is None else memo
            # only work it could still lead up to: not a deadline that comes before the meeting
            open_ = tuple(c[:2] for c in cands or self._meeting_cands() if c[2] is None or c[2] >= r["date"])
            key = (r["subject"], len(open_))
            if key not in memo:
                memo[key] = self.link_match(r["subject"], cands=list(open_))
            m = memo[key]
            if m:
                out["suggest"] = {"id": m["id"], "title": m["title"]}
        return out

    def _meeting_cands(self) -> list[tuple[str, str, str | None]]:
        """Open work as (id, title, last day it's of use), None for repeating or undated work."""
        dates = {r["id"]: None if r["rule"] else r["date"] for r in self.conn.execute("SELECT id, rule, date FROM items")}
        return [(i, t, dates[i]) for i, t in self._link_candidates()]

    def _meeting_rules(self) -> dict:
        return {r["key"]: dict(r) for r in self.conn.execute("SELECT * FROM meeting_rules")}

    def _meetings_by_day(self, start: date, end: date, area: str | None = None, suggest: bool = False) -> dict[str, list[dict]]:
        if not self._get("cal_on", False) or (area and area != (self._get("cal_area") or "work")):
            return {}
        rows = self.conn.execute("SELECT * FROM meetings WHERE hidden = 0 AND date <= ? AND end_date >= ? "
                                 "ORDER BY all_day DESC, start, subject", (end.isoformat(), start.isoformat())).fetchall()
        rules, memo = self._meeting_rules(), {}
        cands = self._meeting_cands() if suggest and rows else None
        out: dict[str, list[dict]] = {}
        for r in rows:
            m = self._meeting(r, rules, suggest, cands, memo)
            d = max(start, date.fromisoformat(r["date"]))
            while d <= end and d.isoformat() <= r["end_date"]:
                out.setdefault(d.isoformat(), []).append(m)
                d += timedelta(days=1)
        return out

    def _busy(self, meetings: list[dict]) -> list[tuple[int, int]]:
        """Merged busy stretches of a day in minutes (free and all-day entries don't count)."""
        spans = sorted((_mins(m["start"]), min(_mins(m["start"]) + m["minutes"], 24 * 60)) for m in meetings
                       if not m["all_day"] and m["start"] and m["minutes"] and m["show_as"] != "free")
        out: list[tuple[int, int]] = []
        for a, b in spans:
            if out and a <= out[-1][1]:
                out[-1] = (out[-1][0], max(out[-1][1], b))
            else:
                out.append((a, b))
        return out

    def _meeting_day(self, d: date, meetings: list[dict]) -> dict | None:
        """'3 meetings, 2 h 30 m, longest free stretch 1:00 to 3:00' for one day."""
        timed = [m for m in meetings if not m["all_day"]]
        if not timed:
            return None
        busy = self._busy(meetings)
        now = self.now()
        at = max(DAY_START, -(-(now.hour * 60 + now.minute) // 15) * 15) if d == now.date() else DAY_START
        best = (0, 0)
        for a, b in [*busy, (DAY_END, DAY_END)]:
            if min(a, DAY_END) - at > best[1] - best[0]:
                best = (at, min(a, DAY_END))
            at = max(at, b)
        free = {"start": _hhmm(best[0]), "end": _hhmm(best[1])} if best[1] - best[0] >= 30 else None
        return {"count": len(timed), "minutes": sum(b - a for a, b in busy), "free": free}

    def meeting_get(self, id: str) -> dict:
        m = self._meeting(self._meeting_row(id), self._meeting_rules(), suggest=True)
        m["candidates"] = [{"id": i, "title": t} for i, t in sorted(self._link_candidates(), key=lambda c: c[1].lower())]
        return m

    def meeting_next_get(self, id: str, occ: str | None = None) -> dict | None:
        """The next meeting linked to a task (for its work card and details)."""
        if not self._get("cal_on", False):
            return None
        now = self.now()
        rules = self._meeting_rules()
        for r in self.conn.execute("SELECT * FROM meetings WHERE item_id = ? AND end_date >= ? ORDER BY date, start",
                                   (id, now.date().isoformat())).fetchall():
            if r["start"] and r["date"] == now.date().isoformat() and _mins(r["start"]) + r["minutes"] <= now.hour * 60 + now.minute:
                continue  # already over
            m = self._meeting(r, rules)
            if m["link"] and (not occ or not m["link"]["occ"] or m["link"]["occ"] == occ):
                return m
        return None

    # ------------------------------------------------------------ linking
    def _set_link(self, r, kind: str, item_id: str, occ_key: str = "", step_id: str | None = None) -> None:
        self.conn.execute("UPDATE meetings SET link_kind = ?, item_id = ?, occ_key = ?, step_id = ? WHERE id = ?",
                          (kind, item_id, occ_key, step_id, r["id"]))

    def _link_as_step(self, r, dst) -> None:
        # on repeating work: the repeat this meeting leads up to (due on or after the meeting)
        occ = self._next_occ(dst, date.fromisoformat(r["date"])) if dst["rule"] else None
        st = self.step_add(dst["id"], r["subject"], occ, plan=r["date"], firm=True)
        self._set_link(r, "step", dst["id"], st["occ"] or "", st["step_id"])

    def _link_as_task(self, r) -> None:
        t = self.task_create(title=r["subject"], date=r["date"], time=r["start"], duration_min=r["minutes"] or None,
                             area=self._get("cal_area") or "work", kind="firm")
        self._set_link(r, "task", t["id"])

    def _rule(self, key: str, mode: str, item_id: str | None = None) -> None:
        self.conn.execute("INSERT INTO meeting_rules(key, mode, item_id) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET "
                          "mode = excluded.mode, item_id = excluded.item_id", (key, mode, item_id))

    def _fresh_link(self, id: str):
        """The meeting, with any link it already had taken off."""
        if self._meeting_link(self._meeting_row(id)):
            self.meeting_unlink(id)
        return self._meeting_row(id)

    def meeting_link(self, id: str, to: str, always: bool = False) -> dict:
        """Make the meeting a step of a task. always: do it for every repeat of the meeting."""
        dst = self._row(to)
        with transaction(self.conn):
            r = self._fresh_link(id)
            self._link_as_step(r, dst)
            if always and r["series_id"]:
                self._rule(r["series_id"], "step", to)
                self._apply_meeting_rules(r["series_id"])
        return self._meeting(self._meeting_row(id), self._meeting_rules())

    def meeting_task(self, id: str, always: bool = False) -> dict:
        """Make the meeting a task of its own on that day."""
        with transaction(self.conn):
            r = self._fresh_link(id)
            self._link_as_task(r)
            if always and r["series_id"]:
                self._rule(r["series_id"], "task")
                self._apply_meeting_rules(r["series_id"])
        return self._meeting(self._meeting_row(id), self._meeting_rules())

    def meeting_unlink(self, id: str) -> dict:
        """Undo a link: the step or task made from this meeting goes, and it stops being added for repeats."""
        with transaction(self.conn):
            r = self._meeting_row(id)
            link = self._meeting_link(r)
            if link and link["kind"] == "step":
                self.step_remove(link["id"], link["step_id"])
            elif link:
                self.task_delete(link["id"])
            self.conn.execute("UPDATE meetings SET link_kind = NULL, item_id = NULL, occ_key = '', step_id = NULL WHERE id = ?", (id,))
            if r["series_id"]:
                self.conn.execute("DELETE FROM meeting_rules WHERE key = ? AND mode IN ('step','task')", (r["series_id"],))
        return self._meeting(self._meeting_row(id), self._meeting_rules())

    def meeting_nosuggest(self, id: str) -> bool:
        """'Not related': stop suggesting a task for this meeting and its repeats."""
        r = self._meeting_row(id)
        self._rule(r["series_id"] or r["id"], "nosuggest")
        return True

    def meeting_hide(self, id: str, always: bool = False, hidden: bool = True) -> bool:
        """Keep a meeting (or every repeat of it) off the pages here. Nothing changes in Outlook."""
        r = self._meeting_row(id)
        with transaction(self.conn):
            if always and r["series_id"]:
                self.conn.execute("UPDATE meetings SET hidden = ? WHERE series_id = ?", (1 if hidden else 0, r["series_id"]))
                if hidden:
                    self._rule(r["series_id"], "hide")
                else:
                    self.conn.execute("DELETE FROM meeting_rules WHERE key = ? AND mode = 'hide'", (r["series_id"],))
            else:
                self.conn.execute("UPDATE meetings SET hidden = ? WHERE id = ?", (1 if hidden else 0, id))
        return True

    def meetings_hidden_get(self) -> int:
        return self.conn.execute("SELECT COUNT(DISTINCT COALESCE(series_id, id)) FROM meetings WHERE hidden = 1").fetchone()[0]

    def meetings_unhide(self) -> bool:
        with transaction(self.conn):
            self.conn.execute("UPDATE meetings SET hidden = 0")
            self.conn.execute("DELETE FROM meeting_rules WHERE mode = 'hide'")
        return True


def news_text(n: dict) -> str:
    if n["what"] == "gone":
        tail = f"its step was taken off “{n['task']}”" if n["kind"] == "step" else "its task is still on your list"
        return f"“{n['subject']}” is no longer on your calendar: {tail}"
    d = date.fromisoformat(n["date"])
    at = ""
    if n.get("time"):
        t = datetime.strptime(n["time"], "%H:%M")
        at = f" at {t.hour % 12 or 12}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"
    return f"“{n['subject']}” moved to {d.strftime('%a')}, {d.strftime('%b')} {d.day}{at}. Updated here too."
