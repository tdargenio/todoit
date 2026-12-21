"""Service: every operation the UI calls. See docs/ARCHITECTURE.md (API table).

All returned values are JSON-serializable (dates are ISO strings).
"""
from __future__ import annotations

import inspect
import json
import re
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Callable

from pathlib import Path

from . import attach, db, learn, licensing, linker, nlp, paths, recurrence
from .db import transaction
from .meetings import Meetings

_UNSET: Any = object()

DAY_LABELS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


SOMEDAY = re.compile(r"\b(some ?day|eventually|sometime|no rush|whenever|at some point)\b", re.I)


def lead_of(row) -> int | None:
    """Start-work days for an item: the one chosen, or for repeats left blank a sensible default."""
    if row["lead_days"] is not None:
        return row["lead_days"]
    return recurrence.default_lead(row["rule"]) if row["rule"] else None


def week_start(d: date) -> date:
    """Weeks run Sunday to Saturday (like the original app)."""
    return d - timedelta(days=(d.weekday() + 1) % 7)
DEFAULT_HABIT_ICON = "ti-circle-check"
DEFAULT_PAPER = "lined"
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")

# dispatch name -> method name
METHODS: dict[str, str] = {
    "today": "today",
    "week": "week",
    "month": "month",
    "day": "day",
    "parse": "parse",
    "search": "search",
    "task.get": "task_get",
    "task.create": "task_create",
    "task.update": "task_update",
    "task.complete": "task_complete",
    "task.move": "task_move",
    "task.skip": "task_skip",
    "task.delete": "task_delete",
    "inbox.list": "inbox_list",
    "inbox.add": "inbox_add",
    "inbox.accept": "inbox_accept",
    "inbox.split": "inbox_split",
    "capture": "capture",
    "task.step": "task_step",
    "tracker.week": "tracker_week",
    "task.reschedule": "task_reschedule",
    "step.add": "step_add",
    "step.edit": "step_edit",
    "step.remove": "step_remove",
    "link.match": "link_match",
    "task.make_step": "task_make_step",
    "task.unmake_step": "task_unmake_step",
    "inbox.nolink": "inbox_nolink",
    "step.promote": "step_promote",
    "task.end_series": "task_end_series",
    "steps.agenda": "steps_agenda",
    "comments.update": "comments_update",
    "attachments.list": "attachments_list",
    "attachments.add": "attachments_add",
    "attachments.fill": "attachments_fill",
    "attachments.update": "attachments_update",
    "attachments.delete": "attachments_delete",
    "attachments.path": "attachments_path",
    "attachments.all": "attachments_all",
    "habits.list": "habits_list",
    "habits.toggle": "habits_toggle",
    "habits.create": "habits_create",
    "habits.delete": "habits_delete",
    "notes.list": "notes_list",
    "notes.pages": "notes_pages",
    "notes.save_page": "notes_save_page",
    "notes.delete_page": "notes_delete_page",
    "notes.save_notebook": "notes_save_notebook",
    "stickies.save": "stickies_save",
    "stickies.delete": "stickies_delete",
    "insights": "insights",
    "suggestions": "suggestions",
    "settings.get": "settings_get",
    "settings.set": "settings_set",
    "license.status": "license_status",
    "plan.set": "plan_set",
    "attachments.seen": "attachments_seen",
    "plan.worked": "plan_worked",
    "plan.auto": "plan_auto",
    "license.redeem": "license_redeem",
    "data.clear_samples": "data_clear_samples",
    "tracker.list": "tracker_list",
    "tracker.set_status": "tracker_set_status",
    "tracker.history": "tracker_history",
    "comments.list": "comments_list",
    "comments.add": "comments_add",
    "comments.delete": "comments_delete",
    "notifications.list": "notifications_list",
    "notifications.read_all": "notifications_read_all",
    "recap.daily": "recap_daily",
    "export.excel": "export_excel",
    "account.status": "account_status",
    "meeting.get": "meeting_get",
    "meeting.next.get": "meeting_next_get",
    "meeting.link": "meeting_link",
    "meeting.task": "meeting_task",
    "meeting.unlink": "meeting_unlink",
    "meeting.nosuggest": "meeting_nosuggest",
    "meeting.hide": "meeting_hide",
    "meetings.hidden.get": "meetings_hidden_get",
    "meetings.unhide": "meetings_unhide",
}


ATT_STATUSES = ("none", "needed", "received", "review", "sent", "final")
ATT_KINDS = ("file", "email", "folder", "link", "placeholder")


def _att_status(s: Any) -> str:
    s = str(s or "none").lower()
    if s not in ATT_STATUSES:
        raise ValueError(f"Unknown document status: {s!r}")
    return s


def _exists(p: str) -> bool:
    """Existence check that never hangs the list on an unreachable network share."""
    if p.startswith(("\\\\", "//")):
        return True
    try:
        return Path(p).exists()
    except OSError:
        return False


def _uid() -> str:
    return uuid.uuid4().hex


def _kind(k: Any) -> str:
    k = str(k or "flexible").lower()
    k = KIND_ALIASES.get(k, k)
    if k not in KINDS:
        raise ValueError(f"Unknown type: {k!r}")
    return k


def _iso(d: date | str | None) -> str | None:
    if d is None or d == "":
        return None
    if isinstance(d, datetime):
        return d.date().isoformat()
    if isinstance(d, date):
        return d.isoformat()
    try:
        return date.fromisoformat(str(d)[:10]).isoformat()
    except ValueError:
        raise ValueError(f"Invalid date: {d!r}")


def _time(t: str | None) -> str | None:
    if t is None or t == "":
        return None
    m = _TIME_RE.match(str(t).strip())
    if not m:
        raise ValueError(f"Invalid time: {t!r} (expected HH:MM)")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def _steps_def(steps: Any) -> list[dict]:
    """Step definitions shared by every repeat: [{"id","text","lead"}].

    "lead" is how many days before the due date the step is planned (None = no plan).
    Check-offs and per-repeat planned dates live in step_status, never here.
    """
    if steps is None:
        return []
    if isinstance(steps, str):
        try:
            steps = json.loads(steps)
        except ValueError:
            steps = [ln for ln in steps.split("\n") if ln.strip()]
    out, seen = [], set()
    for i, s in enumerate(steps or []):
        if isinstance(s, str):
            s = {"text": s}
        if not isinstance(s, dict):
            continue
        text = str(s.get("text") or s.get("name") or "").strip()
        if not text:
            continue
        sid = str(s.get("id") or "") or uuid.uuid4().hex[:10]
        if sid in seen:
            sid = uuid.uuid4().hex[:10]
        seen.add(sid)
        lead = s.get("lead")
        lead = None if lead in (None, "") else max(0, min(365, int(lead)))
        step = {"id": sid, "text": text, "lead": lead}
        if s.get("firm"):
            step["firm"] = True  # a hard date; otherwise "anytime before the due date"
        out.append(step)
    return out


def _stored_steps(raw: str | None) -> list[dict]:
    """Steps as stored; older rows have no ids or leads (index ids keep them stable)."""
    out = []
    for i, s in enumerate(json.loads(raw or "[]")):
        if isinstance(s, str):
            s = {"text": s}
        if isinstance(s, dict):
            out.append({"id": s.get("id") or f"s{i}", "text": s.get("text") or s.get("name") or "",
                        "lead": s.get("lead"), "firm": bool(s.get("firm")), "_legacy_done": bool(s.get("done"))})
    return out


def _thread_msg(m: dict) -> dict:
    return {"id": str(m.get("id") or ""), "subject": str(m.get("subject") or ""),
            "from": str(m.get("from") or "") or None, "at": m.get("at") or None,
            "preview": str(m.get("preview") or "")[:240], "link": m.get("link") or None,
            "sent": bool(m.get("sent"))}


def _thread_info(r: Any) -> dict:
    keys = r.keys()
    raw = r["thread"] if "thread" in keys else None
    thread = json.loads(raw) if raw else []
    seen = (r["thread_seen"] if "thread_seen" in keys else 0) or 0
    return {"msg_id": r["msg_id"] if "msg_id" in keys else None,
            "conv_id": r["conv_id"] if "conv_id" in keys else None,
            "thread": thread, "thread_new": max(0, len(thread) - seen) if raw else 0,
            "synced_at": r["synced_at"] if "synced_at" in keys else None}


def _norm_lines(lines: Any) -> list[dict]:
    if lines is None:
        return []
    if isinstance(lines, str):
        try:
            lines = json.loads(lines)
        except ValueError:
            lines = [{"text": ln, "done": False} for ln in lines.split("\n")]
    out = []
    for ln in lines:
        if isinstance(ln, str):
            out.append({"text": ln, "done": False})
        elif isinstance(ln, dict):
            out.append({"text": str(ln.get("text", "")), "done": bool(ln.get("done", False))})
    return out


STATUSES = ("not_started", "in_progress", "waiting", "done")
STATUS_ORDER = {"past_due": 0, "in_progress": 1, "waiting": 2, "not_started": 3, "done": 4}
AREAS = ("work", "personal")
TRACKER_FILTERS = ("all", "due_soon", "past_due", "recurring", "one_time", "done", "firm", "flexible",
                   "filings", "priority", "week")
# Deadline type. "firm": the due date is a real deadline (stays put, shows past due).
# "flexible": a target; an unfinished one-off rolls forward to today. Old names still accepted.
KINDS = ("flexible", "firm")
KIND_ALIASES = {"task": "flexible", "filing": "firm", "soft": "flexible", "hard": "firm"}
TRACKER_SORTS = ("due", "title", "status", "start")
DUE_SOON_DAYS = 14
HISTORY_LOOKBACK_DAYS = 366


def _area(area: str | None) -> str | None:
    """None/'all'/'' -> None (no filter); 'work'/'personal' pass; anything else errors."""
    if area in (None, "", "all"):
        return None
    a = str(area).strip().lower()
    if a not in AREAS:
        raise ValueError(f"Unknown area: {area!r} (use work, personal or all)")
    return a


def _area_sql(area: str | None) -> tuple[str, list]:
    a = _area(area)
    return (" AND area = ?", [a]) if a else ("", [])


def _status(status: str) -> str:
    s = str(status or "").strip().lower().replace(" ", "_").replace("-", "_")
    if s not in STATUSES:
        raise ValueError(f"Unknown status: {status!r} (use {', '.join(STATUSES)})")
    return s


def _lead(v: Any) -> int | None:
    if v is None or v == "":
        return None
    n = int(v)
    if n < 0 or n > 366:
        raise ValueError("lead_days must be 0..366")
    return n


def _as_list(v: Any) -> list:
    if v is None or v == "":
        return []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return [v]
    if not isinstance(v, list):
        raise ValueError("Expected a list")
    return v


def _people(v: Any) -> list[dict]:
    out = []
    for p in _as_list(v):
        if isinstance(p, str):
            p = {"role": "", "name": p}
        if not isinstance(p, dict):
            raise ValueError("people entries must be {role, name}")
        name = str(p.get("name") or "").strip()
        role = str(p.get("role") or "").strip()
        if name or role:
            out.append({"role": role, "name": name})
    return out


def _links(v: Any) -> list[dict]:
    out = []
    for ln in _as_list(v):
        if isinstance(ln, str):
            ln = {"label": "", "target": ln}
        if not isinstance(ln, dict):
            raise ValueError("links entries must be {label, target}")
        target = str(ln.get("target") or "").strip()
        if not target:
            continue
        label = str(ln.get("label") or "").strip() or re.split(r"[\\/]", target.rstrip("\\/"))[-1] or target
        out.append({"label": label, "target": target})
    return out


def _tags(v: Any) -> list[str]:
    out: list[str] = []
    for t in _as_list(v):
        t = str(t).strip()
        if t and t.lower() not in [x.lower() for x in out]:
            out.append(t)
    return out


def _reminders(v: Any) -> list[int]:
    vals = set()
    for x in _as_list(v):
        n = int(x)
        if n < 0 or n > 366:
            raise ValueError("reminder offsets must be 0..366 days")
        vals.add(n)
    return sorted(vals, reverse=True)


class Service(Meetings):
    def __init__(self, conn: sqlite3.Connection, clock: Callable[[], datetime] | None = None,
                 files_dir: Path | None = None):
        self.conn = conn
        self.clock = clock or datetime.now
        self._files_dir = files_dir

    @property
    def files_dir(self) -> Path:
        return Path(self._files_dir) if self._files_dir else paths.data_dir() / "attachments"

    # ------------------------------------------------------------ plumbing
    def dispatch(self, method: str, payload: dict | None = None) -> Any:
        name = METHODS.get(method)
        if name is None:
            raise ValueError(f"Unknown method: {method}")
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            raise ValueError("Payload must be an object")
        fn = getattr(self, name)
        params = inspect.signature(fn).parameters
        kwargs = {k: v for k, v in payload.items() if k in params}
        missing = [
            p.name for p in params.values()
            if p.default is inspect.Parameter.empty and p.name not in kwargs
            and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
        ]
        if missing:
            raise ValueError(f"{method}: missing {', '.join(missing)}")
        return fn(**kwargs)

    def now(self) -> datetime:
        return self.clock().replace(microsecond=0)

    def today_date(self) -> date:
        return self.clock().date()

    def _ts(self) -> str:
        return self.now().isoformat(timespec="seconds")

    def _get(self, key: str, default: Any = None) -> Any:
        return db.get_setting(self.conn, key, default)

    def _set(self, key: str, value: Any) -> Any:
        return db.set_setting(self.conn, key, value)

    def _log(self, action: str, row: sqlite3.Row | dict, planned_date: str | None = None,
             planned_time: str | None = _UNSET) -> None:
        now = self.now()
        self.conn.execute(
            "INSERT INTO activity(item_id, action, ts, date, hour, weekday, category, planned_time) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (row["id"], action, now.isoformat(timespec="seconds"), planned_date, now.hour,
             now.weekday(), row["category"], row["time"] if planned_time is _UNSET else planned_time),
        )

    def _row(self, id: str) -> sqlite3.Row:
        row = self.conn.execute(
            "SELECT * FROM items WHERE id = ? AND deleted_at IS NULL", (id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Task not found: {id}")
        return row

    # ------------------------------------------------------------ occurrences
    def _occ(self, row: sqlite3.Row, occ_date: str | None = None, done: bool | None = None,
             ov: sqlite3.Row | dict | None = None, today: date | None = None,
             status: str | None = None, smap: dict | None = None) -> dict:
        today = today or self.today_date()
        rule = json.loads(row["rule"]) if row["rule"] else None
        if rule is not None:
            occ = occ_date
            day = (ov["new_date"] if ov and ov["new_date"] else occ)
            time = (ov["new_time"] if ov and ov["new_time"] else row["time"])
            is_done = bool(done)
            st = "done" if is_done else (status if status and status != "done" else "not_started")
        else:
            occ = None
            day = row["date"]
            time = row["time"]
            is_done = row["done_at"] is not None
            st = "done" if is_done else (row["status"] if row["status"] != "done" else "not_started")
        lead = lead_of(row)
        start_work = None
        if day and lead is not None:
            start_work = (date.fromisoformat(day) - timedelta(days=lead)).isoformat()
        steps = self._steps_for(row, occ or "", day, smap)
        return {
            "id": row["id"],
            "occ": occ,
            "title": row["title"],
            "category": row["category"],
            "area": row["area"],
            "time": time,
            "date": day,
            "done": is_done,
            "status": st,
            "recurring": rule is not None,
            "rule": rule,
            "rule_text": recurrence.describe(rule) if rule else None,
            "steps": steps,
            "steps_done": sum(1 for s in steps if s["done"]),
            "notes": row["notes"],
            "kind": row["kind"],
            "priority": row["priority"],
            "overdue": (not is_done) and day is not None and day < today.isoformat(),
            "lead_days": lead,
            "lead_auto": row["lead_days"] is None and lead is not None,
            "start_work": start_work,
            "people": json.loads(row["people"] or "[]"),
            "links": json.loads(row["links"] or "[]"),
            "tags": json.loads(row["tags"] or "[]"),
            "reminders": json.loads(row["reminders"] or "[]"),
            "remind": bool(row["remind"]),
        }

    # ------------------------------------------------------------ steps
    def _step_map(self, item_id: str | None = None) -> dict:
        """{item_id: {(occ_key, step_id): (done, plan_date)}}"""
        q = "SELECT * FROM step_status" + (" WHERE item_id = ?" if item_id else "")
        out: dict = {}
        for r in self.conn.execute(q, (item_id,) if item_id else ()):
            out.setdefault(r["item_id"], {})[(r["occ_key"], r["step_id"])] = (bool(r["done"]), r["plan_date"])
        q = "SELECT * FROM extra_steps" + (" WHERE item_id = ?" if item_id else "") + " ORDER BY created_at, rowid"
        for r in self.conn.execute(q, (item_id,) if item_id else ()):
            out.setdefault(r["item_id"], {}).setdefault(("+", r["occ_key"]), []).append(r)
        return out

    def _steps_for(self, row: sqlite3.Row, occ_key: str, due: str | None, smap: dict | None = None) -> list[dict]:
        defs = _stored_steps(row["steps"])
        if smap is None:
            smap = self._step_map(row["id"])
        st = smap.get(row["id"], {})
        extras = st.get(("+", occ_key), [])
        if not defs and not extras:
            return []
        due_d = date.fromisoformat(due) if due else None
        out = []
        for i, d in enumerate(defs):
            done, plan = st.get((occ_key, d["id"]), (None, None))
            if done is None:  # never touched: older one-time items kept their checkmark in the definition
                done = d["_legacy_done"] and not row["rule"]
            auto = (due_d - timedelta(days=d["lead"])).isoformat() if due_d and d["lead"] is not None else None
            out.append({"id": d["id"], "text": d["text"], "lead": d["lead"], "firm": d["firm"], "done": bool(done),
                        "plan": plan or auto, "plan_custom": bool(plan), "n": i + 1, "of": 0})
        for x in extras:  # only this time
            done, plan = st.get((occ_key, x["id"]), (False, None))
            out.append({"id": x["id"], "text": x["text"], "lead": None, "firm": bool(x["firm"]), "done": bool(done),
                        "plan": plan, "plan_custom": bool(plan), "n": len(out) + 1, "of": 0, "extra": True})
        for s in out:
            s["of"] = len(out)
        return out

    def _occ_key(self, row: sqlite3.Row, occ: str | None) -> str:
        if not row["rule"]:
            return ""
        occ = _iso(occ) or self._tracker_row(row, self._maps(), {}, {}, self.today_date())["occ"]
        return self._check_occ(row, occ)

    def _set_step(self, item_id: str, occ_key: str, step_id: str, done: bool | None = None,
                  plan: Any = "__keep__") -> None:
        cur = self.conn.execute("SELECT done, plan_date FROM step_status WHERE item_id = ? AND occ_key = ? "
                                "AND step_id = ?", (item_id, occ_key, step_id)).fetchone()
        new_done = (bool(cur["done"]) if cur else False) if done is None else bool(done)
        new_plan = (cur["plan_date"] if cur else None) if plan == "__keep__" else _iso(plan)
        self.conn.execute("INSERT INTO step_status(item_id, occ_key, step_id, done, plan_date) VALUES(?,?,?,?,?) "
                          "ON CONFLICT(item_id, occ_key, step_id) DO UPDATE SET done = excluded.done, "
                          "plan_date = excluded.plan_date", (item_id, occ_key, step_id, 1 if new_done else 0, new_plan))

    def task_step(self, id: str, step_id: str, occ: str | None = None, done: bool | None = None,
                  plan: Any = "__keep__") -> dict:
        """Check off or plan one step of one occurrence. plan=None resets to the step's default."""
        row = self._row(id)
        if step_id not in {d["id"] for d in _stored_steps(row["steps"])} and not self.conn.execute(
                "SELECT 1 FROM extra_steps WHERE id = ? AND item_id = ?", (step_id, id)).fetchone():
            raise ValueError("Unknown step")
        key = self._occ_key(row, occ)
        with transaction(self.conn):
            self._set_step(id, key, step_id, done, plan)
            self.conn.execute("UPDATE items SET updated_at = ? WHERE id = ?", (self._ts(), id))
        return self._occ_for(id, key or None)

    # -------- steps for just one occurrence, and notes that turn into steps
    def step_add(self, id: str, text: str, occ: str | None = None, plan: Any = None, firm: bool = False,
                 src_id: str | None = None) -> dict:
        """Add a step. On a repeating task it belongs to one occurrence only ("this month also ...");
        on a one-time task it simply joins the task's steps."""
        text = (text or "").strip()
        if not text:
            raise ValueError("Step text is required")
        row = self._row(id)
        key = self._occ_key(row, occ)
        with transaction(self.conn):
            if row["rule"]:
                sid = "x" + uuid.uuid4().hex[:11]
                self.conn.execute("INSERT INTO extra_steps(id, item_id, occ_key, text, firm, src_id, created_at) "
                                  "VALUES(?,?,?,?,?,?,?)", (sid, id, key, text, 1 if firm else 0, src_id, self._ts()))
            else:
                defs = [{k: v for k, v in d.items() if not k.startswith("_")} for d in _stored_steps(row["steps"])]
                sid = uuid.uuid4().hex[:10]
                defs.append({"id": sid, "text": text, "lead": None, **({"firm": True} if firm else {})})
                self.conn.execute("UPDATE items SET steps = ? WHERE id = ?", (json.dumps(defs), id))
            if plan:
                self._set_step(id, key, sid, None, plan)
            self.conn.execute("UPDATE items SET updated_at = ? WHERE id = ?", (self._ts(), id))
        return {"id": id, "occ": key or None, "step_id": sid, "text": text, "extra": bool(row["rule"])}

    def step_edit(self, id: str, step_id: str, text: str | None = None, firm: bool | None = None) -> dict:
        """Rename or firm up a step that belongs to one occurrence."""
        x = self.conn.execute("SELECT * FROM extra_steps WHERE id = ? AND item_id = ?", (step_id, id)).fetchone()
        if not x:
            raise ValueError("Unknown step")
        with transaction(self.conn):
            if text is not None and text.strip():
                self.conn.execute("UPDATE extra_steps SET text = ? WHERE id = ?", (text.strip(), step_id))
            if firm is not None:
                self.conn.execute("UPDATE extra_steps SET firm = ? WHERE id = ?", (1 if firm else 0, step_id))
        return self._occ_for(id, x["occ_key"] or None)

    def step_promote(self, id: str, step_id: str) -> dict:
        """A this-time-only step becomes a standard step of every repeat, in date order:
        its planned day turns into "N days before the due date"."""
        row = self._row(id)
        x = self.conn.execute("SELECT * FROM extra_steps WHERE id = ? AND item_id = ?", (step_id, id)).fetchone()
        if not x:
            raise ValueError("Unknown step")
        key = x["occ_key"]
        cur = self.conn.execute("SELECT done, plan_date FROM step_status WHERE item_id = ? AND occ_key = ? AND step_id = ?",
                                (id, key, step_id)).fetchone()
        plan = cur["plan_date"] if cur else None
        ov = self.conn.execute("SELECT new_date FROM overrides WHERE item_id = ? AND occ_date = ?", (id, key)).fetchone()
        due = (ov["new_date"] if ov and ov["new_date"] else key) or row["date"]
        lead = None
        if plan and due and plan <= due:
            lead = (date.fromisoformat(due) - date.fromisoformat(plan)).days
        defs = [{k: v for k, v in d.items() if not k.startswith("_")} for d in _stored_steps(row["steps"])]
        new = {"id": step_id, "text": x["text"], "lead": lead, **({"firm": True} if x["firm"] else {})}
        at = len(defs)
        if lead is not None:  # earlier work first: before the first step that comes closer to the due date
            at = next((i for i, d in enumerate(defs) if d.get("lead") is not None and d["lead"] < lead), len(defs))
        defs.insert(at, new)
        with transaction(self.conn):
            self.conn.execute("UPDATE items SET steps = ?, updated_at = ? WHERE id = ?", (json.dumps(defs), self._ts(), id))
            self.conn.execute("DELETE FROM extra_steps WHERE id = ?", (step_id,))
            if cur:  # same day as the rule now gives it: no custom date for this one
                self.conn.execute("UPDATE step_status SET plan_date = NULL WHERE item_id = ? AND occ_key = ? AND step_id = ?",
                                  (id, key, step_id))
        return {**self._occ_for(id, key or None), "promoted": {"step_id": step_id, "lead": lead, "position": at + 1}}

    def step_remove(self, id: str, step_id: str) -> bool:
        row = self._row(id)
        with transaction(self.conn):
            n = self.conn.execute("DELETE FROM extra_steps WHERE id = ? AND item_id = ?", (step_id, id)).rowcount
            if not n:
                defs = [{k: v for k, v in d.items() if not k.startswith("_")} for d in _stored_steps(row["steps"])]
                keep = [d for d in defs if d["id"] != step_id]
                if len(keep) == len(defs):
                    return False
                self.conn.execute("UPDATE items SET steps = ? WHERE id = ?", (json.dumps(keep), id))
            self.conn.execute("DELETE FROM step_status WHERE item_id = ? AND step_id = ?", (id, step_id))
            self.conn.execute("UPDATE items SET updated_at = ? WHERE id = ?", (self._ts(), id))
        return True

    def _link_candidates(self, exclude: str | None = None) -> list[tuple[str, str]]:
        """Everything on the tracker a note could belong to: repeating work and unfinished one-time work."""
        return [(r["id"], r["title"]) for r in self.conn.execute(
            "SELECT id, title FROM items WHERE deleted_at IS NULL AND in_inbox = 0 "
            "AND (rule IS NOT NULL OR done_at IS NULL) AND id != ?", (exclude or "",))]

    def link_match(self, text: str = "", exclude: str | None = None, cands: list | None = None) -> dict | None:
        """Does this note belong to a task already on the tracker? verdict: auto | ask | same."""
        ranked = linker.match(text or "", cands if cands is not None else self._link_candidates(exclude))
        v = linker.verdict(ranked)
        if not v:
            return None
        best = ranked[0]
        step = linker.step_text(text, best["title"])
        if set(linker.words(text)) <= set(linker.words(best["title"])) or not linker.words(step):
            v = "same"  # the note just names the task
        return {"verdict": v, "id": best["id"], "title": best["title"], "score": best["score"], "step": step,
                "others": [{"id": m["id"], "title": m["title"]} for m in ranked[1:3] if m["score"] >= linker.SUGGEST]}

    def task_make_step(self, id: str, to: str, occ: str | None = None, text: str | None = None) -> dict:
        """Turn a quick note (an inbox or one-time item) into a step of another task.
        The note is set aside, not erased, so it can be undone."""
        src, dst = self._row(id), self._row(to)
        if src["rule"]:
            raise ValueError("A repeating task can't become a step")
        if id == to:
            raise ValueError("Pick a different task")
        step = (text or "").strip() or linker.step_text(src["title"], dst["title"])
        res = self.step_add(to, step, occ, plan=src["date"] if src["in_inbox"] or src["date"] else None,
                            src_id=id)
        with transaction(self.conn):
            self.conn.execute("UPDATE items SET deleted_at = ?, updated_at = ? WHERE id = ?", (self._ts(), self._ts(), id))
        return {**res, "task": dst["title"], "src_id": id}

    def task_unmake_step(self, id: str, step_id: str, src_id: str) -> dict:
        """Undo task.make_step: the step goes, the note comes back where it was."""
        self.step_remove(id, step_id)
        with transaction(self.conn):
            self.conn.execute("UPDATE items SET deleted_at = NULL, updated_at = ? WHERE id = ?", (self._ts(), src_id))
        return {"id": src_id}

    def inbox_nolink(self, id: str) -> bool:
        """'Keep it separate': stop suggesting a task for this note."""
        no = list(self._get("link_no", []) or [])
        if id not in no:
            self.settings_set("link_no", (no + [id])[-500:])
        return True

    def steps_agenda(self, start: str | None = None, end: str | None = None, area: str | None = None,
                     carry: bool = False) -> dict[str, list[dict]]:
        """Planned steps per day in [start, end] for work that isn't finished yet.
        carry=True also puts unfinished steps planned before ``start`` on ``start``."""
        today = self.today_date()
        s = recurrence.to_date(_iso(start)) if start else today
        e = recurrence.to_date(_iso(end)) if end else s
        extra, params = _area_sql(_area(area))
        rows = [r for r in self.conn.execute(
            "SELECT * FROM items WHERE deleted_at IS NULL AND in_inbox = 0 AND (steps != '[]' "
            "OR id IN (SELECT item_id FROM extra_steps))" + extra, params)]
        if not rows:
            return {}
        smap, maps = self._step_map(), self._maps()
        out: dict[str, list[dict]] = {}
        for row in rows:
            defs = _stored_steps(row["steps"])
            max_lead = max([d["lead"] or 0 for d in defs] + [0])
            if row["rule"]:
                lo = s - timedelta(days=120 if carry else 0)
                occs = [(o, actual) for o, actual, _ov, dn, _st in
                        self._series(row, lo, e + timedelta(days=max_lead + 120), maps) if not dn]
            else:
                if row["done_at"] or not row["date"]:
                    continue
                occs = [(None, row["date"])]
            for occ, due in occs:
                for st in self._steps_for(row, occ or "", due, smap):
                    if not st["plan"] or st["done"]:
                        continue
                    day = st["plan"]
                    if day < s.isoformat():
                        if not carry:
                            continue
                        day = s.isoformat()
                    if day > e.isoformat():
                        continue
                    out.setdefault(day, []).append({
                        "id": row["id"], "occ": occ, "step_id": st["id"], "text": st["text"], "n": st["n"],
                        "of": st["of"], "plan": st["plan"], "due": due, "title": row["title"],
                        "category": row["category"], "area": row["area"], "kind": row["kind"],
                        "firm": st["firm"], "late": st["plan"] < today.isoformat()})
        for v in out.values():
            v.sort(key=lambda x: (x["due"] or "", x["title"].lower(), x["n"]))
        return out

    def task_end_series(self, id: str, occ: str | None = None) -> dict:
        """Stop repeating: ``occ`` and everything after it are removed; history stays."""
        row = self._row(id)
        if not row["rule"]:
            raise ValueError("Only repeating tasks have a series to end")
        occ = self._check_occ(row, occ)
        if occ <= row["date"]:
            self.task_delete(id)
            return {"deleted": True}
        r = recurrence.normalize(row["rule"])
        r["until"] = (date.fromisoformat(occ) - timedelta(days=1)).isoformat()
        with transaction(self.conn):
            self.conn.execute("UPDATE items SET rule = ?, updated_at = ? WHERE id = ?",
                              (json.dumps(recurrence.normalize(r, row["date"])), self._ts(), id))
        return {"deleted": False, "until": r["until"]}

    def _next_occ(self, row: sqlite3.Row, on_or_after: date | None = None) -> str | None:
        if not row["rule"] or not row["date"]:
            return None
        start = on_or_after or self.today_date()
        nxt = recurrence.next_occurrence(row["rule"], row["date"], start)
        if nxt is None:  # series has ended: use its last occurrence
            past = recurrence.occurrences(row["rule"], row["date"], row["date"], start)
            nxt = past[-1] if past else recurrence.to_date(row["date"])
        return nxt.isoformat()

    def _occ_status(self, id: str, occ: str) -> str | None:
        r = self.conn.execute("SELECT status FROM occ_status WHERE item_id = ? AND occ_date = ?",
                              (id, occ)).fetchone()
        return r[0] if r else None

    def _occ_for(self, id: str, occ: str | None = None) -> dict:
        row = self._row(id)
        if not row["rule"]:
            return self._occ(row)
        occ = _iso(occ) or self._next_occ(row)
        if occ is None:
            return self._occ(row, None)
        done = self.conn.execute(
            "SELECT 1 FROM completions WHERE item_id = ? AND occ_date = ?", (id, occ)
        ).fetchone() is not None
        ov = self.conn.execute(
            "SELECT * FROM overrides WHERE item_id = ? AND occ_date = ?", (id, occ)
        ).fetchone()
        return self._occ(row, occ, done, ov, status=self._occ_status(id, occ))

    def _check_occ(self, row: sqlite3.Row, occ: str | None) -> str:
        occ = _iso(occ) or self._next_occ(row)
        if occ is None or not recurrence.is_occurrence(row["rule"], row["date"], occ):
            raise ValueError(f"{occ} is not an occurrence of this task")
        return occ

    def _maps(self) -> tuple[dict, set, dict]:
        """Overrides, completions and per-occurrence statuses for live recurring items."""
        ovs: dict[str, dict[str, sqlite3.Row]] = {}
        for o in self.conn.execute(
            "SELECT o.* FROM overrides o JOIN items i ON i.id = o.item_id "
            "WHERE i.deleted_at IS NULL AND i.rule IS NOT NULL"
        ):
            ovs.setdefault(o["item_id"], {})[o["occ_date"]] = o
        comps = {(c[0], c[1]) for c in self.conn.execute(
            "SELECT c.item_id, c.occ_date FROM completions c JOIN items i ON i.id = c.item_id "
            "WHERE i.deleted_at IS NULL AND i.rule IS NOT NULL")}
        sts = {(c[0], c[1]): c[2] for c in self.conn.execute(
            "SELECT s.item_id, s.occ_date, s.status FROM occ_status s JOIN items i ON i.id = s.item_id "
            "WHERE i.deleted_at IS NULL AND i.rule IS NOT NULL")}
        return ovs, comps, sts

    def _series(self, row: sqlite3.Row, start: date, end: date, maps: tuple) -> list[tuple]:
        """[(occ, actual_date, override, done, status)] of a recurring item whose
        displayed date falls in [start, end]. Skipped occurrences are excluded."""
        ovs, comps, sts = maps
        s, e = start.isoformat(), end.isoformat()
        item_ovs = ovs.get(row["id"], {})
        out = []
        raw = [d.isoformat() for d in recurrence.occurrences(row["rule"], row["date"], start, end)]
        raw_set = set(raw)
        for occ in raw:
            ov = item_ovs.get(occ)
            if ov is not None and ov["skipped"]:
                continue
            actual = ov["new_date"] if ov is not None and ov["new_date"] else occ
            if s <= actual <= e:
                out.append((occ, actual, ov, (row["id"], occ) in comps, sts.get((row["id"], occ))))
        # occurrences moved INTO the range from outside it
        for occ, ov in item_ovs.items():
            if occ in raw_set or ov["skipped"] or not ov["new_date"]:
                continue
            if s <= ov["new_date"] <= e and recurrence.is_occurrence(row["rule"], row["date"], occ):
                out.append((occ, ov["new_date"], ov, (row["id"], occ) in comps, sts.get((row["id"], occ))))
        return out

    def _range(self, start: date, end: date, area: str | None = None,
               ids: list[str] | None = None) -> dict[str, list[dict]]:
        """Visible occurrences per ISO day in [start, end], each day sorted."""
        today = self.today_date()
        s, e = start.isoformat(), end.isoformat()
        out: dict[str, list[dict]] = {}
        sort_keys: dict[int, tuple] = {}
        extra, params = _area_sql(area)
        if ids is not None:
            if not ids:
                return {}
            extra += f" AND id IN ({','.join('?' * len(ids))})"
            params += list(ids)

        smap = self._step_map()

        def add(o: dict, row: sqlite3.Row) -> None:
            out.setdefault(o["date"], []).append(o)
            sort_keys[id(o)] = (o["time"] is None, o["time"] or "", -(row["priority"] or 0),
                                row["sort"], row["created_at"], o["title"].lower())

        for row in self.conn.execute(
            "SELECT * FROM items WHERE deleted_at IS NULL AND in_inbox = 0 AND rule IS NULL "
            "AND date BETWEEN ? AND ?" + extra, (s, e, *params)
        ):
            add(self._occ(row, today=today, smap=smap), row)

        rec_rows = self.conn.execute(
            "SELECT * FROM items WHERE deleted_at IS NULL AND in_inbox = 0 AND rule IS NOT NULL "
            "AND date IS NOT NULL" + extra, params
        ).fetchall()
        if rec_rows:
            maps = self._maps()
            for row in rec_rows:
                for occ, _actual, ov, done, st in self._series(row, start, end, maps):
                    add(self._occ(row, occ, done, ov, today, st, smap=smap), row)
        for items in out.values():
            items.sort(key=lambda o: sort_keys[id(o)])
        return out

    def _load(self, start: date, days: int) -> dict[date, int]:
        rng = self._range(start, start + timedelta(days=days - 1))
        return {start + timedelta(days=i):
                sum(1 for o in rng.get((start + timedelta(days=i)).isoformat(), []) if not o["done"])
                for i in range(days)}

    # ------------------------------------------------------------ views
    def _greeting(self) -> str:
        h = self.clock().hour
        if 5 <= h < 12:
            return "Good morning"
        if 12 <= h < 17:
            return "Good afternoon"
        return "Good evening"

    def _pace_text(self, day: date, done: int, left: int) -> str:
        counts = learn.daily_counts(self.conn)
        if not counts:
            seed = set((self._get("seed_ids", {}) or {}).get("items", []))
            own = [r["id"] for r in self.conn.execute(
                "SELECT id FROM items WHERE deleted_at IS NULL")]
            if not [i for i in own if i not in seed]:
                return "A fresh start. Capture your first thing below."
            if left > 0:
                return "Nothing checked off yet. Start with the smallest thing on the list."
            return "A clear day. Capture anything on your mind below."
        if left == 0 and done > 0:
            return ("That's the whole list. Nice work." if done == 1
                    else f"All {done} done. That's the whole list.")
        first = min(counts)
        span = min(28, (day - first).days)
        if span < 3:
            if done:
                return f"{done} done so far. Keep it rolling."
            return "You're just getting started. One thing at a time."
        window = [day - timedelta(days=i) for i in range(1, span + 1)]
        avg = sum(counts.get(d, 0) for d in window) / span
        if avg < 0.5:
            if done:
                return f"{done} done today. That's real progress."
            return "One small win gets the day moving."
        usual = max(1, round(avg))
        if done > 0 and done >= avg:
            return f"{done} done today, at or above your usual {usual} a day."
        if done > 0:
            return f"{done} done so far. You usually finish about {usual} a day."
        return f"You usually finish about {usual} a day. One small win gets it going."

    def today(self, date: str | None = None, area: str | None = None) -> dict:
        area = _area(area)
        d = recurrence.to_date(_iso(date)) if date else self.today_date()
        items = self._range(d, d, area).get(d.isoformat(), [])
        done = sum(1 for o in items if o["done"])
        left = len(items) - done
        meets = self._meetings_by_day(d, d, area, suggest=True).get(d.isoformat(), [])
        return {
            "date": d.isoformat(),
            "greeting": self._greeting(),
            "items": items,
            "left": left,
            "done": done,
            "pct": round(100 * done / len(items)) if items else 0,
            "pace_text": self._pace_text(d, done, left),
            "steps": self.steps_agenda(d.isoformat(), d.isoformat(), area,
                                       carry=d == self.today_date()).get(d.isoformat(), []),
            "spans": self._spans(d, d, area).get(d.isoformat(), []),
            "meetings": meets,
            "meeting_day": self._meeting_day(d, meets),
            **self._today_work(d, area),
        }

    def _spans(self, start: date, end: date, area: str | None = None) -> dict[str, list[dict]]:
        """Repeats set as one task across days ("every week, Tue-Thu"): a card on each day before the due day."""
        out: dict[str, list[dict]] = {}
        rng = self._range(start, end + timedelta(days=6), area)
        for due_s, its in rng.items():
            for o in its:
                r = o.get("rule") or {}
                if r.get("span_from") is None or not o["lead_days"]:
                    continue
                due = date.fromisoformat(due_s)
                d = max(start, due - timedelta(days=o["lead_days"]))
                while d < due and d <= end:
                    out.setdefault(d.isoformat(), []).append(
                        {"id": o["id"], "occ": o["occ"], "title": o["title"], "due": due_s, "done": o["done"],
                         "category": o["category"], "first": d == due - timedelta(days=o["lead_days"])})
                    d += timedelta(days=1)
        return out

    # ------------------------------------------------------------ work planning
    # A task (or one repeat of it) can be planned on a work day that is separate from its due date.
    # Anything whose start-work window is open and isn't planned waits in the "Up next" tray.
    # A planned day that passes without the work being marked worked or finished rolls back
    # into the tray ("rolled over"), so nothing silently slips.
    def _plans(self) -> dict:
        return {(r["item_id"], r["occ_key"]): r for r in self.conn.execute("SELECT * FROM work_plan")}

    def _wcard(self, row: sqlite3.Row, occ: str | None, due: str | None, today: date, smap: dict,
               plan: Any = None, done: bool = False) -> dict:
        steps = self._steps_for(row, occ or "", due, smap)
        nd = date.fromisoformat(due) if due else None
        lead = lead_of(row)
        nxt = next((s for s in steps if not s["done"]), None)
        return {"id": row["id"], "occ": occ, "title": row["title"], "area": row["area"],
                "category": row["category"], "kind": row["kind"], "priority": row["priority"],
                "recurring": bool(row["rule"]), "due": due,
                "start_work": (nd - timedelta(days=lead)).isoformat() if nd and lead is not None else None,
                "days_left": (nd - today).days if nd else None, "overdue": bool(nd and nd < today and not done),
                "steps_done": sum(1 for s in steps if s["done"]), "steps_total": len(steps),
                "next_step": nxt["text"] if nxt else None,
                "work_date": plan["work_date"] if plan is not None else None,
                "worked": bool(plan is not None and plan["worked_at"]),
                "rolled": int(plan["rolled"]) if plan is not None else 0,
                "rolled_from": None, "done": done}

    def _open_occ(self, row: sqlite3.Row, mon: date, sun: date, today: date, maps: tuple):
        """The repeat of a recurring item to work on in [mon, sun]: (occ, due) or None."""
        lead = lead_of(row)
        if not lead or not row["date"]:  # no lead time: it just sits on its due day
            return None
        lo = min(mon, today) - timedelta(days=62)
        series = self._series(row, lo, sun + timedelta(days=lead), maps)
        last_done = max((x[1] for x in series if x[3]), default="")
        if mon <= today <= sun:
            late = [x for x in series if not x[3] and last_done < x[1] < today.isoformat()]
            if late:
                x = max(late, key=lambda x: x[1])
                return x[0], x[1]
        cand = [x for x in series if not x[3] and x[1] >= max(mon, today).isoformat()
                and (date.fromisoformat(x[1]) - timedelta(days=lead)) <= sun]
        if cand:
            x = min(cand, key=lambda x: x[1])
            return x[0], x[1]
        return None

    def _work_week(self, mon: date, sun: date, area: str | None = None) -> tuple[dict, list]:
        today = self.today_date()
        ms, ss, ts = mon.isoformat(), sun.isoformat(), today.isoformat()
        extra, params = _area_sql(area)
        rows = {r["id"]: r for r in self.conn.execute(
            "SELECT * FROM items WHERE deleted_at IS NULL AND in_inbox = 0" + extra, params)}
        plans, smap, maps = self._plans(), self._step_map(), self._maps()
        comps = maps[1]
        work: dict[str, list] = {}

        def missed(p) -> bool:  # planned on a day that's gone, never marked worked
            return p["work_date"] < ts and not p["worked_at"]

        for (iid, key), p in plans.items():
            row = rows.get(iid)
            if row is None or not p["work_date"] or not (ms <= p["work_date"] <= ss):
                continue
            if row["rule"]:
                done = (iid, key) in comps
                ov = maps[0].get(iid, {}).get(key)
                due = ov["new_date"] if ov is not None and ov["new_date"] else key
            else:
                done, due = row["done_at"] is not None, row["date"]
            if missed(p) and not done:
                continue  # it rolls into the tray instead
            work.setdefault(p["work_date"], []).append(
                self._wcard(row, key or None, due, today, smap, p, done))
        ready: list[dict] = []
        if ss >= ts:
            for row in rows.values():
                if row["rule"] and json.loads(row["rule"]).get("span_from") is not None:
                    continue  # "one task across days" already shows on each of its days
                if row["rule"]:
                    hit = self._open_occ(row, mon, sun, today, maps)
                    if hit is None:
                        continue
                    occ, due = hit
                    key = occ
                else:
                    if row["done_at"]:
                        continue
                    due, occ, key = row["date"], None, ""
                    if due:
                        if not row["lead_days"]:
                            continue  # no work window: it just sits on its due day
                        start = (date.fromisoformat(due) - timedelta(days=row["lead_days"])).isoformat()
                        if start > ss or (due < ms and not (ms <= ts <= ss)):
                            continue
                p = plans.get((row["id"], key))
                card = self._wcard(row, occ, due, today, smap, p)
                if p is not None and p["work_date"]:
                    if missed(p):
                        card["rolled_from"] = p["work_date"]
                    elif p["work_date"] >= ms:
                        continue  # planned on a day of this week or a later one
                ready.append(card)
        far = "9999-12-31"
        ready.sort(key=lambda c: (not c["overdue"], c["rolled_from"] is None, c["due"] or far,
                                  -(c["priority"] or 0), c["title"].lower()))
        for v in work.values():
            v.sort(key=lambda c: (c["done"] or c["worked"], c["due"] or far, c["title"].lower()))
        return work, ready

    def _today_work(self, d: date, area: str | None) -> dict:
        mon = week_start(d)
        work, ready = self._work_week(mon, mon + timedelta(days=6), area)
        today = self.today_date()
        extra, params = _area_sql(area)
        late = []
        if d == today:  # firm one-offs don't roll, so they're listed here until done
            smap = self._step_map()
            late = [self._wcard(r, None, r["date"], today, smap) for r in self.conn.execute(
                "SELECT * FROM items WHERE deleted_at IS NULL AND in_inbox = 0 AND rule IS NULL AND done_at IS NULL "
                "AND kind = 'firm' AND date < ?" + extra + " ORDER BY date", (today.isoformat(), *params))]
        return {"work": work.get(d.isoformat(), []),
                "rolled": [c for c in ready if c["rolled_from"]] if d == today else [],
                "past_due": late}

    def plan_set(self, id: str, occ: str | None = None, day: str | None = None) -> dict:
        """Plan the work for a task (or one repeat) on ``day``; day=None puts it back in the tray."""
        row = self._row(id)
        key = self._occ_key(row, occ)
        d = _iso(day)
        ts = self.today_date().isoformat()
        with transaction(self.conn):
            cur = self.conn.execute("SELECT * FROM work_plan WHERE item_id = ? AND occ_key = ?",
                                    (id, key)).fetchone()
            if d is None:
                self.conn.execute("DELETE FROM work_plan WHERE item_id = ? AND occ_key = ?", (id, key))
            else:
                rolled = (cur["rolled"] if cur else 0) + (
                    1 if cur and cur["work_date"] and cur["work_date"] < ts and not cur["worked_at"] else 0)
                self.conn.execute(
                    "INSERT INTO work_plan(item_id, occ_key, work_date, worked_at, rolled) VALUES(?,?,?,NULL,?) "
                    "ON CONFLICT(item_id, occ_key) DO UPDATE SET work_date = excluded.work_date, "
                    "worked_at = NULL, rolled = excluded.rolled", (id, key, d, rolled))
            self.conn.execute("UPDATE items SET updated_at = ? WHERE id = ?", (self._ts(), id))
        return {"id": id, "occ": key or None, "work_date": d}

    def plan_worked(self, id: str, occ: str | None = None, worked: bool = True) -> dict:
        """Mark the planned work session done (the task itself stays open)."""
        row = self._row(id)
        key = self._occ_key(row, occ)
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO work_plan(item_id, occ_key, work_date, worked_at) VALUES(?,?,?,?) "
                "ON CONFLICT(item_id, occ_key) DO UPDATE SET worked_at = excluded.worked_at, "
                "work_date = COALESCE(work_plan.work_date, excluded.work_date)",
                (id, key, self.today_date().isoformat(), self._ts() if worked else None))
        return {"id": id, "occ": key or None, "worked": bool(worked)}

    def plan_auto(self, start: str | None = None, area: str | None = None) -> dict:
        """Spread everything waiting in the tray over the week's remaining workdays: most urgent
        first, never after a due date, onto the lightest day."""
        area = _area(area)
        today = self.today_date()
        s = recurrence.to_date(_iso(start)) if start else today
        mon = week_start(s)
        sun = mon + timedelta(days=6)
        work, ready = self._work_week(mon, sun, area)
        first = max(mon, today)
        days = [first + timedelta(days=i) for i in range((sun - first).days + 1)]
        wdays = [d for d in days if d.weekday() < 5] or days
        if not wdays:
            return {"planned": 0}
        rng = self._range(mon, sun, area)
        meets = self._meetings_by_day(mon, sun)  # both areas: a busy day is a busy day
        load = {d: len(work.get(d.isoformat(), [])) + len(rng.get(d.isoformat(), []))
                + sum(b - a for a, b in self._busy(meets.get(d.isoformat(), []))) / 90 for d in wdays}
        n = 0
        for c in ready:
            ok = [d for d in wdays if not c["due"] or d.isoformat() <= c["due"]] or [wdays[0]]
            pick = min(ok, key=lambda d: (load[d], d))
            self.plan_set(c["id"], c["occ"], pick.isoformat())
            load[pick] += 1
            n += 1
        return {"planned": n}

    def _pending(self, area: str | None = None) -> list[dict]:
        today = self.today_date()
        extra, params = _area_sql(area)
        return [self._occ(r, today=today) for r in self.conn.execute(
            "SELECT * FROM items WHERE deleted_at IS NULL AND in_inbox = 0 AND rule IS NULL "
            "AND date IS NULL AND done_at IS NULL" + extra + " ORDER BY priority DESC, sort, created_at",
            params)]

    def week(self, start: str | None = None, area: str | None = None) -> dict:
        area = _area(area)
        s = recurrence.to_date(_iso(start)) if start else self.today_date()
        monday = week_start(s)
        rng = self._range(monday, monday + timedelta(days=6), area)
        today = self.today_date()
        sag = self.steps_agenda(max(monday, today).isoformat() if monday <= today <= monday + timedelta(days=6)
                                else monday.isoformat(), (monday + timedelta(days=6)).isoformat(), area,
                                carry=monday <= today <= monday + timedelta(days=6))
        days = []
        for i in range(7):
            d = monday + timedelta(days=i)
            days.append({"date": d.isoformat(), "label": DAY_LABELS[d.weekday()], "num": d.day,
                         "is_today": d == today, "items": rng.get(d.isoformat(), []),
                         "steps": sag.get(d.isoformat(), [])})
        work, ready = self._work_week(monday, monday + timedelta(days=6), area)
        spans = self._spans(monday, monday + timedelta(days=6), area)
        meets = self._meetings_by_day(monday, monday + timedelta(days=6), area, suggest=True)
        for d in days:
            d["work"] = work.get(d["date"], [])
            d["spans"] = spans.get(d["date"], [])
            d["meetings"] = meets.get(d["date"], [])
        return {"start": monday.isoformat(), "days": days, "ready": ready,
                "pending": self._pending(area)}

    def month(self, year: int | None = None, month: int | None = None, area: str | None = None) -> dict:
        area = _area(area)
        today = self.today_date()
        year = int(year or today.year)
        month = int(month or today.month)
        if not 1 <= month <= 12:
            raise ValueError("month must be 1..12")
        first = date(year, month, 1)
        last = recurrence._clamp_day(year, month, 31)
        grid_start = first - timedelta(days=(first.weekday() + 1) % 7)   # Sunday-first
        grid_end = last + timedelta(days=(5 - last.weekday()) % 7)       # through Saturday
        if ((grid_end - grid_start).days + 1) // 7 < 5:
            grid_end += timedelta(days=7)
        rng = self._range(grid_start, grid_end, area)
        meets = self._meetings_by_day(grid_start, grid_end, area)
        weeks, d = [], grid_start
        while d <= grid_end:
            row = []
            for _ in range(7):
                row.append({"date": d.isoformat(), "num": d.day, "in_month": d.month == month,
                            "is_today": d == today, "items": rng.get(d.isoformat(), []),
                            "meetings": meets.get(d.isoformat(), [])})
                d += timedelta(days=1)
            weeks.append(row)
        return {"year": year, "month": month, "weeks": weeks}

    def day(self, date: str | None = None, area: str | None = None) -> dict:
        area = _area(area)
        d = recurrence.to_date(_iso(date)) if date else self.today_date()
        return {"date": d.isoformat(), "items": self._range(d, d, area).get(d.isoformat(), []),
                "meetings": self._meetings_by_day(d, d, area, suggest=True).get(d.isoformat(), [])}

    def parse(self, text: str = "") -> dict:
        return nlp.parse(text, self.now(), self.conn)

    def search(self, q: str = "", area: str | None = None) -> dict:
        area = _area(area)
        q = (q or "").strip().lower()
        if not q:
            return {"tasks": [], "pages": []}
        today = self.today_date()
        extra, params = _area_sql(area)
        tasks = []
        for row in self.conn.execute(
            "SELECT * FROM items WHERE deleted_at IS NULL "
            "AND (instr(lower(title), ?) > 0 OR instr(lower(notes), ?) > 0)" + extra +
            " ORDER BY (done_at IS NOT NULL), updated_at DESC LIMIT 20", (q, q, *params)
        ):
            if row["rule"]:
                o = self._occ(row, None, False, None, today)
                o["date"] = self._next_occ(row, today)
                o["overdue"] = False
                tasks.append(o)
            else:
                tasks.append(self._occ(row, today=today))
        pages = []
        for row in self.conn.execute("SELECT id, notebook_id, title, lines FROM pages "
                                     "ORDER BY updated_at DESC"):
            hit = q in (row["title"] or "").lower() or any(
                q in str(ln.get("text", "")).lower() for ln in _norm_lines(row["lines"]))
            if hit:
                pages.append({"id": row["id"], "notebook_id": row["notebook_id"], "title": row["title"]})
                if len(pages) >= 10:
                    break
        return {"tasks": tasks, "pages": pages}

    # ------------------------------------------------------------ tasks
    def _insert_item(self, *, title: str, date: str | None, time: str | None, rule: Any,
                     category: str | None, notes: str = "", steps: Any = None, priority: int = 0,
                     remind: bool = False, duration_min: int | None = None, in_inbox: bool = False,
                     lead_days: Any = None, people: Any = None, links: Any = None, tags: Any = None,
                     reminders: Any = None, status: str | None = None, area: str | None = None,
                     kind: str | None = None, log: bool = True) -> str:
        title = (title or "").strip()
        if not title:
            raise ValueError("Title is required")
        date_s = _iso(date)
        time_s = _time(time)
        rule_s = None
        if rule:
            if not date_s:
                r0 = recurrence.normalize(rule)
                today = self.today_date()
                if r0["freq"] in ("weekly", "monthly") and not (r0["byweekday"] or r0["bymonthday"]):
                    date_s = today.isoformat()
                else:
                    nxt = recurrence.next_occurrence(r0, today, today)
                    date_s = (nxt or today).isoformat()
            rule_s = json.dumps(recurrence.normalize(rule, date_s))
        category = category or learn.categorize(title, self.conn)
        steps_l = steps if isinstance(steps, list) else json.loads(steps) if steps else []
        st = _status(status or "not_started")
        if st == "done":
            st = "not_started"  # completion goes through task.complete so history is recorded
        ts = self._ts()
        iid = _uid()
        max_sort = self.conn.execute("SELECT COALESCE(MAX(sort), 0) FROM items").fetchone()[0]
        self.conn.execute(
            "INSERT INTO items(id, title, notes, category, priority, date, time, duration_min, rule, "
            "in_inbox, steps, sort, remind, created_at, updated_at, lead_days, people, links, tags, "
            "reminders, status, area) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (iid, title, notes or "", category, int(priority or 0), date_s, time_s, duration_min,
             rule_s, 1 if in_inbox else 0, json.dumps(_steps_def(steps_l)), max_sort + 1,
             1 if remind else 0, ts, ts, _lead(lead_days), json.dumps(_people(people)),
             json.dumps(_links(links)), json.dumps(_tags(tags)), json.dumps(_reminders(reminders)),
             st if not rule_s else "not_started", _area(area) or "personal"),
        )
        self.conn.execute("UPDATE items SET kind = ? WHERE id = ?",
                          (_kind(kind) if kind else ("firm" if _lead(lead_days) is not None else "flexible"), iid))
        if log:
            self._log("create", self._raw(iid), date_s)
        if status == "done":
            self._apply_status(self._raw(iid), None, "done")
        return iid

    def _raw(self, id: str) -> sqlite3.Row:
        return self.conn.execute("SELECT * FROM items WHERE id = ?", (id,)).fetchone()

    def task_get(self, id: str, occ: str | None = None) -> dict:
        row = self._row(id)
        if row["rule"] and occ:
            self._check_occ(row, occ)
        return self._occ_for(id, occ)

    def task_create(self, text: str | None = None, title: str | None = None, date: Any = _UNSET,
                    time: str | None = None, rule: Any = None, category: str | None = None,
                    notes: str = "", steps: Any = None, priority: int | None = None,
                    remind: bool | None = None, duration_min: int | None = None,
                    lead_days: int | None = None, people: Any = None, links: Any = None,
                    tags: Any = None, reminders: Any = None, status: str | None = None,
                    area: str | None = None, kind: str | None = None) -> dict:
        """With ``text``: parsed. A missing date lands on today; an explicit
        ``date: null`` puts the task in Pending."""
        if text is not None and not title:
            p = nlp.parse(text, self.now(), self.conn)
            title = p["title"]
            if date is _UNSET and p["date"]:
                date = p["date"]
            time = time or p["time"]
            rule = rule or p["rule"]
            category = category or p["category"]
            priority = p["priority"] if priority is None else priority
            remind = p["remind"] if remind is None else remind
            area = area or p["area"]
        if date is _UNSET:
            date = None if rule else self.today_date().isoformat()
        with transaction(self.conn):
            iid = self._insert_item(title=title or "", date=date, time=time, rule=rule,
                                    category=category, notes=notes, steps=steps,
                                    priority=priority or 0, remind=bool(remind),
                                    duration_min=duration_min, lead_days=lead_days, people=people,
                                    links=links, tags=tags, reminders=reminders, status=status,
                                    area=area, kind=kind)
        return self._occ_for(iid)

    _UPDATABLE = {"title", "notes", "category", "priority", "date", "time", "duration_min", "rule",
                  "steps", "remind", "sort", "lead_days", "people", "links", "tags", "reminders",
                  "status", "area", "kind"}

    def task_update(self, id: str, fields: dict | None = None, occ: str | None = None) -> dict:
        """Update fields. ``status`` of a repeating task applies to ``occ`` (default:
        the occurrence the tracker shows: oldest overdue, else next)."""
        fields = dict(fields or {})
        unknown = set(fields) - self._UPDATABLE
        if unknown:
            raise ValueError(f"Cannot update: {', '.join(sorted(unknown))}")
        row = self._row(id)
        sets: dict[str, Any] = {}
        if "title" in fields:
            t = (fields["title"] or "").strip()
            if not t:
                raise ValueError("Title is required")
            sets["title"] = t
        if "notes" in fields:
            sets["notes"] = fields["notes"] or ""
        if "category" in fields:
            sets["category"] = fields["category"] or learn.DEFAULT_CATEGORY
        if "priority" in fields:
            sets["priority"] = int(fields["priority"] or 0)
        if "time" in fields:
            sets["time"] = _time(fields["time"])
        if "duration_min" in fields:
            sets["duration_min"] = None if fields["duration_min"] in (None, "") else int(fields["duration_min"])
        step_states = []
        if "steps" in fields:
            raw_steps = [x for x in (fields["steps"] or []) if isinstance(x, (dict, str))]
            raw_steps = [x for x in raw_steps
                         if str((x.get("text") or x.get("name")) if isinstance(x, dict) else x or "").strip()]
            defs = _steps_def(raw_steps)
            sets["steps"] = json.dumps(defs)
            for d, raw in zip(defs, raw_steps):  # check-offs / plan dates sent along apply to this repeat
                if isinstance(raw, dict) and ("done" in raw or "plan" in raw):
                    step_states.append((d["id"], raw.get("done"), raw.get("plan", "__keep__")))
        if "kind" in fields:
            sets["kind"] = _kind(fields["kind"])
        if "remind" in fields:
            sets["remind"] = 1 if fields["remind"] else 0
        if "sort" in fields:
            sets["sort"] = float(fields["sort"])
        if "lead_days" in fields:
            sets["lead_days"] = _lead(fields["lead_days"])
        if "people" in fields:
            sets["people"] = json.dumps(_people(fields["people"]))
        if "links" in fields:
            sets["links"] = json.dumps(_links(fields["links"]))
        if "tags" in fields:
            sets["tags"] = json.dumps(_tags(fields["tags"]))
        if "reminders" in fields:
            sets["reminders"] = json.dumps(_reminders(fields["reminders"]))
        if "area" in fields:
            sets["area"] = _area(fields["area"]) or "personal"
        status = _status(fields["status"]) if "status" in fields else None
        new_date = _iso(fields["date"]) if "date" in fields else row["date"]
        if "date" in fields:
            sets["date"] = new_date
            sets["rolled"] = 0
            sets["orig_date"] = None
        if "rule" in fields:
            rule = fields["rule"]
            if rule:
                if not new_date:
                    new_date = self.today_date().isoformat()
                    sets["date"] = new_date
                sets["rule"] = json.dumps(recurrence.normalize(rule, new_date))
                sets["done_at"] = None
                sets["status"] = "not_started"
            else:
                sets["rule"] = None
        elif "date" in fields and row["rule"]:
            if not new_date:
                raise ValueError("A repeating task needs a start date")
            # Moving the start of "every Wednesday" to a Friday makes it "every Friday".
            r = recurrence.normalize(row["rule"])
            if r["freq"] == "weekly" and len(r["byweekday"]) == 1:
                r["byweekday"] = []
            if r["freq"] == "monthly" and len(r["bymonthday"]) == 1:
                r["bymonthday"] = []
            sets["rule"] = json.dumps(recurrence.normalize(r, new_date))
        with transaction(self.conn):
            if sets:
                sets["updated_at"] = self._ts()
                cols = ", ".join(f"{k} = ?" for k in sets)
                self.conn.execute(f"UPDATE items SET {cols} WHERE id = ?", (*sets.values(), id))
                if "date" in fields and new_date != row["date"] and not row["rule"]:
                    self._log("move", self._raw(id), new_date)
            if step_states:
                cur = self._raw(id)
                key = self._occ_key(cur, occ)
                for sid, dn, plan in step_states:
                    self._set_step(id, key, sid, dn, plan if plan != "" else None)
            if status is not None:
                cur = self._raw(id)
                if cur["rule"]:
                    occ = _iso(occ) or self._tracker_row(cur, self._maps(), {}, {},
                                                          self.today_date())["occ"]
                    occ = self._apply_status(cur, occ, status)
                else:
                    self._apply_status(cur, None, status)
        return self._occ_for(id, occ)

    def _apply_status(self, row: sqlite3.Row, occ: str | None, status: str) -> str | None:
        """Set a workflow status. "done" completes; leaving "done" un-completes.
        Returns the occurrence used (recurring) or None."""
        status = _status(status)
        id = row["id"]
        if status == "done":
            self.task_complete(id, occ, True)
            return self._check_occ(row, occ) if row["rule"] else None
        ts = self._ts()
        if not row["rule"]:
            if row["done_at"] is not None:
                self.conn.execute("UPDATE items SET done_at = NULL WHERE id = ?", (id,))
                self._log("uncomplete", row, row["date"])
            self.conn.execute("UPDATE items SET status = ?, updated_at = ? WHERE id = ?", (status, ts, id))
            return None
        occ = self._check_occ(row, occ)
        if self.conn.execute("SELECT 1 FROM completions WHERE item_id = ? AND occ_date = ?",
                             (id, occ)).fetchone():
            self.conn.execute("DELETE FROM completions WHERE item_id = ? AND occ_date = ?", (id, occ))
            self._log("uncomplete", row, occ)
        self.conn.execute(
            "INSERT INTO occ_status(item_id, occ_date, status, updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(item_id, occ_date) DO UPDATE SET status = excluded.status, "
            "updated_at = excluded.updated_at", (id, occ, status, ts))
        self.conn.execute("UPDATE items SET updated_at = ? WHERE id = ?", (ts, id))
        return occ

    def task_complete(self, id: str, occ: str | None = None, done: bool = True) -> dict:
        row = self._row(id)
        done = bool(done)
        ts = self._ts()
        with transaction(self.conn):
            if not row["rule"]:
                if (row["done_at"] is not None) != done:
                    new_status = "done" if done else ("not_started" if row["status"] == "done" else row["status"])
                    self.conn.execute(
                        "UPDATE items SET done_at = ?, status = ?, updated_at = ? WHERE id = ?",
                        (ts if done else None, new_status, ts, id))
                    self._log("complete" if done else "uncomplete", row, row["date"])
                return self._occ_for(id)
            occ = self._check_occ(row, occ)
            exists = self.conn.execute(
                "SELECT 1 FROM completions WHERE item_id = ? AND occ_date = ?", (id, occ)
            ).fetchone() is not None
            if exists != done:
                if done:
                    self.conn.execute("INSERT INTO completions(item_id, occ_date, done_at) VALUES(?,?,?)",
                                      (id, occ, ts))
                    self.conn.execute(
                        "INSERT INTO occ_status(item_id, occ_date, status, updated_at) VALUES(?,?,'done',?) "
                        "ON CONFLICT(item_id, occ_date) DO UPDATE SET status = 'done', "
                        "updated_at = excluded.updated_at", (id, occ, ts))
                else:
                    self.conn.execute("DELETE FROM completions WHERE item_id = ? AND occ_date = ?", (id, occ))
                    self.conn.execute("DELETE FROM occ_status WHERE item_id = ? AND occ_date = ?", (id, occ))
                ov = self.conn.execute("SELECT * FROM overrides WHERE item_id = ? AND occ_date = ?",
                                       (id, occ)).fetchone()
                planned = ov["new_date"] if ov and ov["new_date"] else occ
                self._log("complete" if done else "uncomplete", row, planned)
        return self._occ_for(id, occ)

    def task_move(self, id: str, occ: str | None = None, to: str | None = None) -> dict:
        row = self._row(id)
        to_s = _iso(to)
        with transaction(self.conn):
            if not row["rule"]:
                self.conn.execute(
                    "UPDATE items SET date = ?, rolled = 0, orig_date = NULL, in_inbox = 0, updated_at = ? "
                    "WHERE id = ?", (to_s, self._ts(), id))
                self._log("move", row, to_s)
                return self._occ_for(id)
            occ = self._check_occ(row, occ)
            ov = self.conn.execute("SELECT * FROM overrides WHERE item_id = ? AND occ_date = ?",
                                   (id, occ)).fetchone()
            if to_s is None:
                # One occurrence to Pending: skip it in the series and spin off a one-off.
                self._upsert_override(id, occ, new_date=None,
                                      new_time=ov["new_time"] if ov else None, skipped=1)
                iid = self._insert_item(
                    title=row["title"], date=None, time=(ov["new_time"] if ov and ov["new_time"] else row["time"]),
                    rule=None, category=row["category"], notes=row["notes"], steps=json.loads(row["steps"]),
                    priority=row["priority"], remind=bool(row["remind"]), duration_min=row["duration_min"],
                    lead_days=row["lead_days"], people=json.loads(row["people"]),
                    links=json.loads(row["links"]), tags=json.loads(row["tags"]),
                    reminders=json.loads(row["reminders"]), area=row["area"], log=False)
                self._log("move", row, None)
                return self._occ_for(iid)
            new_time = ov["new_time"] if ov else None
            if to_s == occ and not new_time:
                self.conn.execute("DELETE FROM overrides WHERE item_id = ? AND occ_date = ?", (id, occ))
            else:
                self._upsert_override(id, occ, new_date=None if to_s == occ else to_s,
                                      new_time=new_time, skipped=0)
            self._log("move", row, to_s)
        return self._occ_for(id, occ)

    def _upsert_override(self, id: str, occ: str, new_date: str | None, new_time: str | None,
                         skipped: int) -> None:
        self.conn.execute(
            "INSERT INTO overrides(item_id, occ_date, new_date, new_time, skipped) VALUES(?,?,?,?,?) "
            "ON CONFLICT(item_id, occ_date) DO UPDATE SET new_date = excluded.new_date, "
            "new_time = excluded.new_time, skipped = excluded.skipped",
            (id, occ, new_date, new_time, skipped))

    def task_skip(self, id: str, occ: str | None = None) -> bool:
        row = self._row(id)
        if not row["rule"]:
            raise ValueError("Only repeating tasks can skip an occurrence")
        occ = self._check_occ(row, occ)
        with transaction(self.conn):
            self._upsert_override(id, occ, None, None, 1)
            self._log("move", row, None)
        return True

    def task_delete(self, id: str) -> bool:
        row = self._row(id)
        with transaction(self.conn):
            self.conn.execute("UPDATE items SET deleted_at = ?, updated_at = ? WHERE id = ?",
                              (self._ts(), self._ts(), id))
            self._log("delete", row, row["date"])
        return True

    # ------------------------------------------------------------ tracker (master list)
    def _tracker_row(self, row: sqlite3.Row, maps: tuple, recs_by_item: dict,
                     comment_counts: dict, today: date, smap: dict | None = None,
                     week: tuple[date, date] | None = None) -> dict:
        if row["rule"]:
            anchor = date.fromisoformat(row["date"])
            lo = max(anchor, today - timedelta(days=HISTORY_LOOKBACK_DAYS))
            series = self._series(row, lo, today + timedelta(days=800), maps)
            open_ = [x for x in series if not x[3]]
            # A missed occurrence stops being outstanding once a later one was completed
            # (you did the newer one; the old one is history, not debt). For frequent rules
            # (daily/weekly) only the most recent miss counts. A missed filing with nothing
            # done since stays past due until it is done.
            last_done_day = max((x[1] for x in series if x[3]), default="")
            overdue = [x for x in open_ if last_done_day < x[1] < today.isoformat()]
            if overdue and (json.loads(row["rule"]) or {}).get("freq") in ("daily", "weekly"):
                overdue = [max(overdue, key=lambda x: x[1])]
            upcoming = [x for x in open_ if x[1] >= today.isoformat()]
            pick = (min(overdue, key=lambda x: x[1]) if overdue
                    else min(upcoming, key=lambda x: x[1]) if upcoming else None)
            if week is not None:  # the repeat being worked on in that week (start work .. due overlaps it)
                lead_w = lead_of(row) or 0
                inwk = [x for x in series if x[1] >= week[0].isoformat()
                        and (date.fromisoformat(x[1]) - timedelta(days=lead_w)).isoformat() <= week[1].isoformat()]
                if inwk:
                    pick = min(inwk, key=lambda x: x[1])
            if pick is not None:
                occ, next_due = pick[0], pick[1]
                status = "done" if pick[3] else (pick[4] if pick[4] and pick[4] != "done" else "not_started")
            else:
                occ, next_due = None, None
                status = "done" if any(x[3] for x in series) else "not_started"
        else:
            occ, next_due = None, row["date"]
            status = "done" if row["done_at"] else (row["status"] if row["status"] != "done" else "not_started")
        if status != "done" and next_due and next_due < today.isoformat():
            status = "past_due"
        recs = recs_by_item.get(row["id"], [])
        last_done = max((c.done_at for c in recs), default=None)
        dated = [c for c in recs if c.on_time is not None]
        on_time_pct = (round(100 * sum(1 for c in dated if c.on_time) / len(dated))
                       if len(recs) >= 2 and dated else None)
        lead = lead_of(row)
        nd = date.fromisoformat(next_due) if next_due else None
        rule = json.loads(row["rule"]) if row["rule"] else None
        steps = self._steps_for(row, occ or "", next_due, smap)
        return {
            "id": row["id"],
            "title": row["title"],
            "category": row["category"],
            "area": row["area"],
            "kind": row["kind"],
            "notes": row["notes"],
            "weekend": bool(nd and nd.weekday() >= 5),
            "frequency": recurrence.describe(rule) if rule else "One time",
            "recurring": rule is not None,
            "next_due": next_due,
            "occ": occ,
            "start_work": (nd - timedelta(days=lead)).isoformat() if nd and lead is not None else None,
            "status": status,
            "people": json.loads(row["people"] or "[]"),
            "priority": row["priority"],
            "last_done": last_done.isoformat(timespec="seconds") if last_done else None,
            "on_time_pct": on_time_pct,
            "comments": comment_counts.get(row["id"], 0),
            "steps": steps,
            "steps_done": sum(1 for s in steps if s["done"]),
            "next_step": next((s for s in steps if not s["done"]), None),
            "days_until": (nd - today).days if nd else None,
            "tags": json.loads(row["tags"] or "[]"),
            "links": json.loads(row["links"] or "[]"),
        }

    def _tracker_context(self, area: str | None = None, item_id: str | None = None):
        recs_by_item: dict[str, list] = {}
        for c in learn.completion_records(self.conn, item_id=item_id, area=area):
            recs_by_item.setdefault(c.item_id, []).append(c)
        counts = {r[0]: r[1] for r in self.conn.execute(
            "SELECT item_id, COUNT(*) FROM comments GROUP BY item_id")}
        return self._maps(), recs_by_item, counts

    def _tracker_row_for(self, id: str) -> dict:
        row = self._row(id)
        maps, recs, counts = self._tracker_context(item_id=id)
        return self._add_att_counts([self._tracker_row(row, maps, recs, counts, self.today_date())])[0]

    def _add_att_counts(self, rows: list[dict]) -> list[dict]:
        """docs = documents for the shown repeat (+ ones kept for every repeat); needed = still waiting on."""
        agg: dict[tuple, list[int]] = {}
        for r in self.conn.execute("SELECT item_id, occ_key, SUM(status = 'needed'), COUNT(*) FROM attachments "
                                   "GROUP BY item_id, occ_key"):
            agg[(r[0], r[1])] = [r[2] or 0, r[3]]
        new: dict[tuple, int] = {}
        for r in self.conn.execute("SELECT item_id, occ_key, thread, thread_seen FROM attachments WHERE thread IS NOT NULL"):
            n = _thread_info(r)["thread_new"]
            if n:
                new[(r[0], r[1])] = new.get((r[0], r[1]), 0) + n
        for t in rows:
            keys = {(t["id"], "")} | ({(t["id"], t["occ"])} if t["recurring"] and t["occ"] else set())
            t["docs"] = sum(agg.get(k, [0, 0])[1] for k in keys)
            t["docs_needed"] = sum(agg.get(k, [0, 0])[0] for k in keys)
            t["mail_new"] = sum(new.get(k, 0) for k in keys)
        return rows

    def tracker_list(self, filter: str = "all", category: str | None = None, q: str | None = None,
                     sort: str | None = None, area: str | None = None, week: str | None = None) -> list[dict]:
        flt = (filter or "all").lower()
        if flt not in TRACKER_FILTERS:
            raise ValueError(f"Unknown filter: {filter!r}")
        srt = (sort or "due").lower()
        if srt not in TRACKER_SORTS:
            raise ValueError(f"Unknown sort: {sort!r}")
        area = _area(area)
        today = self.today_date()
        extra, params = _area_sql(area)
        if category:
            extra += " AND category = ?"
            params.append(category)
        maps, recs, counts = self._tracker_context(area)
        smap = self._step_map()
        wk = None
        if flt == "week":
            w0 = recurrence.to_date(_iso(week)) if week else today
            w0 = week_start(w0)
            wk = (w0, w0 + timedelta(days=6))
        needle = (q or "").strip().lower()
        rows = []
        for r in self.conn.execute(
                "SELECT * FROM items WHERE deleted_at IS NULL AND in_inbox = 0" + extra, params):
            if needle:
                hay = " ".join([r["title"], r["notes"] or "", " ".join(json.loads(r["tags"] or "[]")),
                                " ".join(p.get("name", "") + " " + p.get("role", "")
                                         for p in json.loads(r["people"] or "[]"))]).lower()
                if needle not in hay:
                    continue
            t = self._tracker_row(r, maps, recs, counts, today, smap, wk)
            du = t["days_until"]
            keep = {
                "all": True,
                "due_soon": t["status"] not in ("done", "past_due") and du is not None
                            and 0 <= du <= DUE_SOON_DAYS,
                "past_due": t["status"] == "past_due",
                "recurring": t["recurring"],
                "one_time": not t["recurring"],
                "done": t["status"] == "done",
                "firm": t["kind"] == "firm",
                "filings": t["kind"] == "firm",
                "flexible": t["kind"] == "flexible",
                "priority": bool(t["priority"]),
                "week": wk is not None and t["next_due"] is not None and (
                    (t["status"] == "past_due" and wk[0] <= today <= wk[1]) or (
                        t["next_due"] >= wk[0].isoformat()
                        and (t["start_work"] or t["next_due"]) <= wk[1].isoformat())),
            }[flt]
            if keep:
                rows.append(t)
        self._add_att_counts(rows)
        far = "9999-12-31"
        if srt == "title":
            rows.sort(key=lambda t: (t["title"].lower(), t["next_due"] or far))
        elif srt == "status":
            rows.sort(key=lambda t: (STATUS_ORDER.get(t["status"], 9), t["next_due"] or far, t["title"].lower()))
        elif srt == "start":
            rows.sort(key=lambda t: (t["start_work"] is None, t["start_work"] or t["next_due"] or far,
                                     t["title"].lower()))
        else:  # due: past due first, then open by due date, undated, finished last (newest first)
            open_rows = [t for t in rows if t["status"] != "done"]
            done_rows = [t for t in rows if t["status"] == "done"]
            open_rows.sort(key=lambda t: (not t["priority"], t["status"] != "past_due", t["next_due"] is None,
                                          t["next_due"] or far, -(t["priority"] or 0), t["title"].lower()))
            done_rows.sort(key=lambda t: (t["last_done"] or "", t["next_due"] or ""), reverse=True)
            rows = open_rows + done_rows
        return rows

    # -------- the weekly list: everything to work on, due, overdue or finished in one week
    def tracker_week(self, start: str | None = None, area: str | None = None, q: str | None = None,
                     category: str | None = None) -> dict:
        """One row per occurrence whose start-work..due window touches the week, plus past-due work
        carried into every later week (at the top) and work finished that week (the record).
        Daily and every-weekday repeats are one row with a dot per day."""
        area = _area(area)
        today = self.today_date()
        ws = week_start(recurrence.to_date(_iso(start)) if start else today)
        we = ws + timedelta(days=6)
        s_, e_, t_ = ws.isoformat(), we.isoformat(), today.isoformat()
        extra, params = _area_sql(area)
        if category:
            extra += " AND category = ?"
            params.append(category)
        maps, recs, counts = self._tracker_context(area)
        smap = self._step_map()
        done_at = {(r[0], r[1]): r[2] for r in self.conn.execute("SELECT item_id, occ_date, done_at FROM completions")}
        needle = (q or "").strip().lower()
        rows, daily = [], []
        for r in self.conn.execute("SELECT * FROM items WHERE deleted_at IS NULL AND in_inbox = 0" + extra, params):
            if needle:
                hay = " ".join([r["title"], r["notes"] or "", " ".join(json.loads(r["tags"] or "[]")),
                                " ".join(p.get("name", "") + " " + p.get("role", "")
                                         for p in json.loads(r["people"] or "[]"))]).lower()
                if needle not in hay:
                    continue
            lead = lead_of(r) or 0
            if r["rule"]:
                rule = recurrence.normalize(r["rule"])
                if rule["freq"] == "daily" or (rule["freq"] == "weekly" and rule.get("interval", 1) == 1
                                               and len(rule.get("byweekday") or []) >= 5):
                    ser = self._series(r, ws, we, maps)
                    if ser:
                        daily.append(self._daily_row(r, ser, ws, today, counts))
                    continue
                lo = ws - timedelta(days=HISTORY_LOOKBACK_DAYS)  # extensions can move one before the anchor
                ser = self._series(r, lo, we + timedelta(days=lead + 1), maps)
                last_done = max((x[1] for x in ser if x[3]), default="")
                # finished occurrences that no longer fit the repeat (it was rescheduled since) stay in the record
                seen = {x[0] for x in ser}
                for (iid, occ), dat in done_at.items():
                    if iid == r["id"] and occ not in seen and dat[:10] >= s_ and dat[:10] <= e_:
                        ov = maps[0].get(r["id"], {}).get(occ)
                        ser.append((occ, ov["new_date"] if ov is not None and ov["new_date"] else occ, ov, True, "done"))
                for occ, actual, ov, done, st in ser:
                    da = done_at.get((r["id"], occ)) if done else None
                    if self._in_week(actual, lead, done, da, s_, e_, t_, last_done):
                        rows.append(self._week_row(r, occ, actual, ov, done, st, da, today, ws, we, smap, recs, counts))
            else:
                if not r["date"]:
                    continue
                da = r["done_at"]
                if self._in_week(r["date"], lead, da is not None, da, s_, e_, t_, ""):
                    rows.append(self._week_row(r, None, r["date"], None, da is not None, r["status"], da, today,
                                               ws, we, smap, recs, counts))
        # one copy of a repeat per week: the one due (or finished, or late) this week; otherwise the next one to work on
        by_item: dict[str, list[dict]] = {}
        for x in rows:
            by_item.setdefault(x["id"], []).append(x)
        keep = []
        for its in by_item.values():
            if len(its) > 1 and its[0]["recurring"]:
                anchored = [x for x in its if x["section"] != "working"]
                working = sorted((x for x in its if x["section"] == "working"), key=lambda x: x["due"])
                its = anchored or working[:1]
            keep += its
        rows = keep
        self._add_att_counts(rows)
        far = "9999-12-31"
        open_ = sorted([x for x in rows if x["status"] != "done"],
                       key=lambda x: (x["status"] != "past_due", not x["priority"], x["due"] or far, x["title"].lower()))
        done = sorted([x for x in rows if x["status"] == "done"], key=lambda x: x["done_at"] or "", reverse=True)
        quick = [x for x in open_ + done if x["section"] == "quick"]   # open first, then crossed off
        open_ = [x for x in open_ if x["section"] != "quick"]
        done = [x for x in done if x["section"] != "quick"]
        daily.sort(key=lambda x: (not x["priority"], x["title"].lower()))
        sec = lambda k: sum(1 for x in rows if x["section"] == k)
        return {"start": s_, "end": e_, "today": t_, "current": ws <= today <= we,
                "rows": open_ + quick + done, "daily": daily,
                "counts": {"past_due": sec("past_due"), "due": sec("due"), "working": sec("working"),
                           "done": sec("done") + sum(1 for x in quick if x["status"] == "done"),
                           "quick": sec("quick"), "daily": len(daily)}}

    @staticmethod
    def _in_week(due: str, lead: int, done: bool, done_at: str | None, s_: str, e_: str, t_: str,
                 last_done: str) -> bool:
        start_w = (date.fromisoformat(due) - timedelta(days=lead)).isoformat()
        if due >= s_ and start_w <= e_:
            return True  # its work window touches this week
        if not done and due < s_ and s_ <= t_ and due > last_done:
            return True  # past due: carried into every week until it's done
        return bool(done and due < s_ and done_at and s_ <= done_at[:10] <= e_)  # finished late, this week

    def _week_row(self, r, occ, due, ov, done, st, done_at, today, ws, we, smap, recs, counts) -> dict:
        lead = lead_of(r)
        d = date.fromisoformat(due)
        status = "done" if done else (st if st and st != "done" else "not_started")
        if not done and due < today.isoformat():
            status = "past_due"
        steps = self._steps_for(r, occ or "", due, smap)
        rule = json.loads(r["rule"]) if r["rule"] else None
        dd = date.fromisoformat(done_at[:10]) if done_at else None
        recs_i = recs.get(r["id"], [])
        dated = [c for c in recs_i if c.on_time is not None]
        quick = (rule is None and not steps and not json.loads(r["people"] or "[]") and lead is None
                 and r["kind"] != "firm" and not r["priority"])
        section = ("past_due" if status == "past_due" else "quick" if quick
                   else "done" if done else "due" if d <= we else "working")
        return {
            "id": r["id"], "occ": occ, "title": r["title"], "category": r["category"], "area": r["area"],
            "kind": r["kind"], "notes": r["notes"], "priority": r["priority"],
            "recurring": rule is not None, "frequency": recurrence.describe(rule) if rule else "One time",
            "due": due, "next_due": due,
            "extended_from": occ if ov is not None and ov["new_date"] and ov["new_date"] != occ else None,
            "rolled_from": r["orig_date"] if not rule and r["orig_date"] and r["orig_date"] != due else None,
            "start_work": (d - timedelta(days=lead)).isoformat() if lead is not None else None,
            "status": status, "section": section, "quick": quick,
            "done_at": done_at, "days_late": (dd - d).days if dd and dd > d else 0,
            "late_by": (today - d).days if status == "past_due" else 0,
            "days_until": (d - today).days, "weekend": d.weekday() >= 5,
            "steps": steps, "steps_done": sum(1 for s in steps if s["done"]),
            "next_step": next((s for s in steps if not s["done"]), None),
            "people": json.loads(r["people"] or "[]"), "comments": counts.get(r["id"], 0),
            "tags": json.loads(r["tags"] or "[]"), "links": json.loads(r["links"] or "[]"),
            "on_time_pct": (round(100 * sum(1 for c in dated if c.on_time) / len(dated))
                            if len(recs_i) >= 2 and dated else None),
        }

    def _daily_row(self, r, ser, ws, today, counts) -> dict:
        by_day = {x[1]: x for x in ser}
        dots = []
        for i in range(7):
            d = (ws + timedelta(days=i)).isoformat()
            x = by_day.get(d)
            state = (None if x is None else "done" if x[3] else "missed" if d < today.isoformat()
                     else "today" if d == today.isoformat() else "todo")
            dots.append({"date": d, "occ": x[0] if x else None, "state": state})
        have = [x for x in dots if x["state"]]
        rule = json.loads(r["rule"])
        return {"id": r["id"], "title": r["title"], "category": r["category"], "area": r["area"],
                "priority": r["priority"], "kind": r["kind"], "frequency": recurrence.describe(rule),
                "people": json.loads(r["people"] or "[]"), "comments": counts.get(r["id"], 0),
                "dots": dots, "done_n": sum(1 for x in have if x["state"] == "done"), "total": len(have),
                "missed_n": sum(1 for x in have if x["state"] == "missed")}

    def task_reschedule(self, id: str, occ: str | None = None, to: str | None = None, scope: str = "one") -> dict:
        """Change a due date. scope "one": an extension for this occurrence only (the repeat keeps its days).
        scope "future": this and every later occurrence move to the new day; finished ones stay in the record."""
        row = self._row(id)
        to_s = _iso(to)
        if not to_s:
            raise ValueError("Pick a date")
        if not row["rule"] or scope == "one":
            return self.task_move(id, occ, to_s)
        occ = self._check_occ(row, occ)
        r = recurrence.normalize(row["rule"])
        new_d, old_d = date.fromisoformat(to_s), date.fromisoformat(occ)
        if r["freq"] == "weekly" and r.get("byweekday"):
            days = [d for d in r["byweekday"] if d != old_d.weekday()] + [new_d.weekday()]
            r["byweekday"] = sorted(set(days))
        elif r["freq"] == "monthly" and r.get("bymonthday"):
            days = [d for d in r["bymonthday"] if d != old_d.day] + [new_d.day]
            r["bymonthday"] = sorted(set(days))
        with transaction(self.conn):
            self.conn.execute("DELETE FROM overrides WHERE item_id = ? AND occ_date >= ? AND skipped = 0", (id, occ))
            self.conn.execute("UPDATE items SET date = ?, rule = ?, updated_at = ? WHERE id = ?",
                              (to_s, json.dumps(recurrence.normalize(r, to_s)), self._ts(), id))
            self._log("move", row, to_s)
        return self._occ_for(id, to_s)

    def tracker_set_status(self, id: str, status: str, occ: str | None = None) -> dict:
        status = _status(status)
        row = self._row(id)
        with transaction(self.conn):
            if row["rule"]:
                occ = _iso(occ) or self._tracker_row_for(id)["occ"]
                if occ is None:
                    raise ValueError("This repeating task has no open occurrence")
            self._apply_status(row, occ, status)
        return self._tracker_row_for(id)

    def tracker_history(self, id: str) -> list[dict]:
        self._row(id)
        out = []
        for c in sorted(learn.completion_records(self.conn, item_id=id),
                        key=lambda c: (c.done_at, c.occ or ""), reverse=True):
            late = max(0, (c.done_at.date() - c.planned).days) if c.planned else 0
            out.append({"occ": c.occ, "done_at": c.done_at.isoformat(timespec="seconds"),
                        "on_time": c.on_time is not False, "days_late": late})
        return out

    # ------------------------------------------------------------ comments
    @staticmethod
    def _comment(r: sqlite3.Row) -> dict:
        return {"id": r["id"], "text": r["text"], "created_at": r["created_at"], "occ": r["occ_date"],
                "edited_at": r["edited_at"]}

    def comments_list(self, id: str) -> list[dict]:
        return [self._comment(r) for r in self.conn.execute(
            "SELECT * FROM comments WHERE item_id = ? ORDER BY created_at, rowid", (id,))]

    def comments_add(self, id: str, text: str, occ: str | None = None) -> dict:
        row = self._row(id)
        text = (text or "").strip()
        if not text:
            raise ValueError("Comment text is required")
        occ = _iso(occ)
        if occ and row["rule"]:
            self._check_occ(row, occ)
        cid = _uid()
        with transaction(self.conn):
            self.conn.execute("INSERT INTO comments(id, item_id, occ_date, text, created_at) VALUES(?,?,?,?,?)",
                              (cid, id, occ, text, self._ts()))
            self.conn.execute("UPDATE items SET updated_at = ? WHERE id = ?", (self._ts(), id))
        return self._comment(self.conn.execute("SELECT * FROM comments WHERE id = ?", (cid,)).fetchone())

    def comments_update(self, comment_id: str, text: str) -> dict:
        text = (text or "").strip()
        if not text:
            raise ValueError("Comment text is required")
        with transaction(self.conn):
            n = self.conn.execute("UPDATE comments SET text = ?, edited_at = ? WHERE id = ?",
                                  (text, self._ts(), comment_id)).rowcount
        if not n:
            raise ValueError("Comment not found")
        return self._comment(self.conn.execute("SELECT * FROM comments WHERE id = ?", (comment_id,)).fetchone())

    def comments_delete(self, comment_id: str) -> bool:
        with transaction(self.conn):
            self.conn.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
        return True

    # ------------------------------------------------------------ attachments (documents & emails)
    def _att(self, r: sqlite3.Row, row: sqlite3.Row | None = None) -> dict:
        path = r["stored_path"] or r["source_path"]
        return {"id": r["id"], "item_id": r["item_id"], "occ": r["occ_key"] or None,
                "shared": r["occ_key"] == "", "kind": r["kind"], "name": r["name"],
                "path": path, "copied": bool(r["stored_path"]),
                "missing": bool(path) and r["kind"] not in ("link", "folder") and not _exists(path),
                "size": r["size"], "subject": r["subject"], "sender": r["sender"], "sent_at": r["sent_at"],
                "status": r["status"], "note": r["note"], "added_at": r["added_at"], "updated_at": r["updated_at"],
                **_thread_info(r)}

    def _att_row(self, att_id: str) -> sqlite3.Row:
        r = self.conn.execute("SELECT * FROM attachments WHERE id = ?", (att_id,)).fetchone()
        if r is None:
            raise ValueError("Attachment not found")
        return r

    def _att_key(self, row: sqlite3.Row, occ: Any, shared: bool) -> str:
        return "" if shared or not row["rule"] else self._occ_key(row, occ)

    def attachments_list(self, id: str, occ: str | None = None) -> list[dict]:
        """Documents for this repeat plus the ones kept for every repeat. Needed ones first."""
        row = self._row(id)
        keys = ["", self._att_key(row, occ, False)]
        rs = self.conn.execute(
            "SELECT * FROM attachments WHERE item_id = ? AND occ_key IN (?, ?) "
            "ORDER BY status != 'needed', added_at, rowid", (id, *keys)).fetchall()
        return [self._att(r) for r in rs]

    def _ingest(self, item_id: str, src: Path, copy: bool) -> dict:
        kind = attach.kind_of(src)
        info = attach.email_info(src) if kind == "email" else {"subject": None, "sender": None, "sent_at": None,
                                                                "message_id": None}
        stored = None
        if kind != "folder" and copy:
            stored = str(attach.store(src, self.files_dir / item_id))
        size = src.stat().st_size if kind != "folder" else None
        name = info["subject"] if kind == "email" and info["subject"] else src.name
        return {"kind": kind, "stored": stored, "size": size, "name": name, **info}

    def attachments_add(self, id: str, path: str | None = None, url: str | None = None,
                        name: str | None = None, occ: str | None = None, shared: bool = False,
                        status: str | None = None, note: str = "", copy: bool = True) -> dict:
        """Attach a file, email (.msg/.eml), folder or web link, or, with only a name,
        a placeholder for a document you are waiting on (status "needed")."""
        row = self._row(id)
        key = self._att_key(row, occ, shared)
        now = self._ts()
        aid = _uid()
        if path:
            src = Path(str(path).strip().strip('"'))
            if not copy and not src.exists():
                # a link to a network folder or drive that isn't reachable right now: keep the link
                g = {"kind": "file" if src.suffix else "folder", "stored": None, "size": None,
                     "name": src.name or str(src), "subject": None, "sender": None, "sent_at": None,
                     "message_id": None}
            elif not src.exists():
                raise ValueError(f"Can't find {src}. If it's on a network drive, check you're connected.")
            else:
                g = self._ingest(id, src, copy)
            vals = (g["kind"], (name or "").strip() or g["name"], g["stored"], str(src), g["size"],
                    g["subject"], g["sender"], g["sent_at"],
                    _att_status(status or ("received" if g["kind"] in ("file", "email") else "none")))
        elif url:
            u = str(url).strip()
            if not re.match(r"^(https?://|mailto:)", u, re.I):
                u = "https://" + u
            vals = ("link", (name or "").strip() or u, None, u, None, None, None, None, _att_status(status))
        else:
            nm = (name or "").strip()
            if not nm:
                raise ValueError("Give a file, a link or a name")
            vals = ("placeholder", nm, None, None, None, None, None, None, _att_status(status or "needed"))
        msg_id = g.get("message_id") if path else None
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO attachments(id, item_id, occ_key, kind, name, stored_path, source_path, size, subject, "
                "sender, sent_at, status, note, added_at, msg_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (aid, id, key, *vals, (note or "").strip(), now, msg_id))
            self.conn.execute("UPDATE items SET updated_at = ? WHERE id = ?", (now, id))
        return self._att(self._att_row(aid))

    def attachments_fill(self, att_id: str, path: str, copy: bool = True) -> dict:
        """Put the actual file on a placeholder (or replace an attachment's file)."""
        r = self._att_row(att_id)
        src = Path(str(path).strip().strip('"'))
        if not src.exists():
            raise ValueError(f"File not found: {src}")
        g = self._ingest(r["item_id"], src, copy)
        self._drop_copy(r)
        status = "received" if r["status"] in ("needed", "none") else r["status"]
        name = r["name"] if r["kind"] == "placeholder" else g["name"]
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE attachments SET kind = ?, name = ?, stored_path = ?, source_path = ?, size = ?, subject = ?, "
                "sender = ?, sent_at = ?, status = ?, updated_at = ?, msg_id = ?, conv_id = NULL, thread = NULL, "
                "thread_seen = 0 WHERE id = ?",
                (g["kind"], name, g["stored"], str(src), g["size"], g["subject"], g["sender"], g["sent_at"],
                 status, self._ts(), g.get("message_id"), att_id))
        return self._att(self._att_row(att_id))

    def attachments_update(self, att_id: str, status: str | None = None, note: str | None = None,
                           name: str | None = None, shared: bool | None = None, occ: str | None = None) -> dict:
        r = self._att_row(att_id)
        sets: dict[str, Any] = {}
        if status is not None:
            sets["status"] = _att_status(status)
        if note is not None:
            sets["note"] = str(note).strip()
        if name is not None and str(name).strip():
            sets["name"] = str(name).strip()
        if shared is not None:
            sets["occ_key"] = self._att_key(self._row(r["item_id"]), occ, bool(shared))
        if sets:
            sets["updated_at"] = self._ts()
            with transaction(self.conn):
                self.conn.execute(f"UPDATE attachments SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?",
                                  (*sets.values(), att_id))
        return self._att(self._att_row(att_id))

    def _drop_copy(self, r: sqlite3.Row) -> None:
        """Delete our own stored copy (never the user's original)."""
        if r["stored_path"]:
            p = Path(r["stored_path"])
            try:
                if self.files_dir.resolve() in p.resolve().parents:
                    p.unlink(missing_ok=True)
            except OSError:
                pass

    def attachments_delete(self, att_id: str) -> bool:
        r = self._att_row(att_id)
        self._drop_copy(r)
        with transaction(self.conn):
            self.conn.execute("DELETE FROM attachments WHERE id = ?", (att_id,))
        return True

    def attachments_path(self, att_id: str) -> str | None:
        r = self._att_row(att_id)
        return r["stored_path"] or r["source_path"]

    def attachments_all(self, status: str | None = None, q: str | None = None, area: str | None = None,
                        kind: str | None = None) -> list[dict]:
        """Every document across the tracker, for the Documents view."""
        area = _area(area)
        extra, params = _area_sql(area)
        extra = extra.replace("area", "i.area")
        sql = ("SELECT a.*, i.title AS item_title, i.area AS item_area, i.kind AS item_kind, i.rule AS item_rule "
               "FROM attachments a JOIN items i ON i.id = a.item_id WHERE i.deleted_at IS NULL" + extra)
        if status:
            sql += " AND a.status = ?"
            params.append(_att_status(status))
        if kind:
            sql += " AND a.kind = ?" if kind != "file" else " AND a.kind IN ('file', 'placeholder')"
            if kind != "file":
                params.append(kind)
        out = []
        needle = (q or "").strip().lower()
        for r in self.conn.execute(sql + " ORDER BY a.status != 'needed', a.added_at DESC", params):
            d = self._att(r)
            d.update(task=r["item_title"], area=r["item_area"], task_kind=r["item_kind"], recurring=bool(r["item_rule"]))
            if needle and needle not in " ".join(str(x or "") for x in (d["name"], d["subject"], d["sender"],
                                                                        d["note"], d["task"])).lower():
                continue
            out.append(d)
        return out

    # ------------------------------------------------------------ email threads (Microsoft 365)
    def mail_to_sync(self) -> list[dict]:
        """Attached emails that can follow their thread: [{att_id, item_id, msg_id, conv_id}]."""
        return [{"att_id": r["id"], "item_id": r["item_id"], "msg_id": r["msg_id"], "conv_id": r["conv_id"]}
                for r in self.conn.execute(
                    "SELECT a.* FROM attachments a JOIN items i ON i.id = a.item_id WHERE i.deleted_at IS NULL "
                    "AND a.kind = 'email' AND (a.msg_id IS NOT NULL OR a.conv_id IS NOT NULL) ORDER BY a.added_at")]

    def mail_set_thread(self, att_id: str, conv_id: str | None, messages: list[dict]) -> list[dict]:
        """Store the latest copy of an email's thread. Returns messages that arrived since the last
        sync (none on the first sync: what was there when you attached it isn't news)."""
        r = self._att_row(att_id)
        msgs = sorted([_thread_msg(m) for m in messages or [] if m], key=lambda m: m["at"] or "")
        old = json.loads(r["thread"]) if r["thread"] else None
        first = old is None
        seen_ids = {m["id"] for m in old or []}
        fresh = [] if first else [m for m in msgs if m["id"] not in seen_ids]
        seen = len(msgs) if first else min(r["thread_seen"] or 0, len(msgs))
        with transaction(self.conn):
            self.conn.execute("UPDATE attachments SET conv_id = COALESCE(?, conv_id), thread = ?, thread_seen = ?, "
                              "synced_at = ? WHERE id = ?",
                              (conv_id, json.dumps(msgs), seen, self._ts(), att_id))
            if fresh:
                row = self._row(r["item_id"])
                who = fresh[-1]["from"] or "someone"
                text = (f"New reply from {who} on “{row['title']}”" if len(fresh) == 1
                        else f"{len(fresh)} new emails on “{row['title']}”")
                self.conn.execute("INSERT INTO notifications(text, icon, created_at, read, item_id) VALUES(?,?,?,0,?)",
                                  (text, "ti-mail", self._ts(), r["item_id"]))
        return fresh

    def mail_link(self, att_id: str, msg_id: str | None = None, conv_id: str | None = None) -> dict:
        """Tie an attachment to its email in Microsoft 365 (used when attaching straight from the mailbox)."""
        with transaction(self.conn):
            self.conn.execute("UPDATE attachments SET msg_id = COALESCE(?, msg_id), conv_id = COALESCE(?, conv_id) "
                              "WHERE id = ?", (msg_id, conv_id, att_id))
        return self._att(self._att_row(att_id))

    def attachments_seen(self, att_id: str) -> dict:
        """You've looked at the thread: nothing is new any more."""
        r = self._att_row(att_id)
        n = len(json.loads(r["thread"])) if r["thread"] else 0
        with transaction(self.conn):
            self.conn.execute("UPDATE attachments SET thread_seen = ? WHERE id = ?", (n, att_id))
        return self._att(self._att_row(att_id))

    # ------------------------------------------------------------ notifications
    def notifications_list(self) -> list[dict]:
        return [{"id": r["id"], "text": r["text"], "icon": r["icon"], "created_at": r["created_at"],
                 "read": bool(r["read"]), "item_id": r["item_id"]}
                for r in self.conn.execute("SELECT * FROM notifications ORDER BY id DESC LIMIT 100")]

    def notifications_read_all(self) -> int:
        with transaction(self.conn):
            return self.conn.execute("UPDATE notifications SET read = 1 WHERE read = 0").rowcount

    # ------------------------------------------------------------ daily recap
    def recap_daily(self, date: str | None = None, area: str | None = None) -> dict:
        area = _area(area)
        today = self.today_date()
        d = recurrence.to_date(_iso(date)) if date else today - timedelta(days=1)
        ds = d.isoformat()
        done = [c.title for c in sorted(learn.completion_records(self.conn, area=area),
                                        key=lambda c: c.done_at) if c.done_at.date() == d]
        missed: list[str] = []
        # Repeating occurrences planned for that day and not done.
        for o in self._range(d, d, area).get(ds, []):
            if o["recurring"] and not o["done"] and d < today:
                missed.append(o["title"])
        # One-offs planned for that day (or carried through it by the rollover) and
        # not finished by the end of it.
        extra, params = _area_sql(area)
        for r in self.conn.execute(
            "SELECT title, date, orig_date, done_at FROM items WHERE deleted_at IS NULL AND in_inbox = 0 "
            "AND rule IS NULL AND date IS NOT NULL" + extra + " ORDER BY sort", params
        ):
            first = r["orig_date"] or r["date"]
            planned_then = first <= ds <= r["date"] if r["orig_date"] else r["date"] == ds
            finished_by_then = r["done_at"] is not None and r["done_at"][:10] <= ds
            if planned_then and not finished_by_then and d < today:
                missed.append(r["title"])
        n, m = len(done), len(missed)
        label = "Yesterday" if d == today - timedelta(days=1) else ("Today" if d == today else
                f"On {recurrence.WEEKDAY_NAMES[d.weekday()]}")
        if n == 0 and m == 0:
            text = f"{label} was quiet: nothing planned, nothing checked off."
        elif m == 0:
            text = f"{label}: {n} done and nothing left behind."
        elif n == 0:
            text = f"{label}: {m} thing{'s' if m != 1 else ''} didn't get done. Today is a fresh go."
        else:
            text = f"{label}: {n} done, {m} left undone."
        return {"date": ds, "done": done, "missed": missed, "done_count": n, "missed_count": m,
                "text": text}

    # ------------------------------------------------------------ export / account
    def export_excel(self, path: str, area: str | None = None) -> str:
        from . import export
        return export.export_excel(self, path, _area(area))

    def account_status(self) -> dict:
        from .account import LocalAccount
        return LocalAccount().status()

    # ------------------------------------------------------------ inbox
    def _inbox_entry(self, row: sqlite3.Row, load: dict | None = None, cands: list | None = None,
                     no: Any = ()) -> dict:
        today = self.today_date()
        if row["date"]:
            d = date.fromisoformat(row["date"])
            sugg = {"date": row["date"], "label": learn.day_label(d, today), "icon": "ti-calendar",
                    "basis": "The day you gave it"}
        else:
            s = learn.suggest_day(self.conn, row["category"], today,
                                  load if load is not None else self._load(today, 7))
            sugg = {"date": s["date"], "label": s["label"], "icon": s["icon"], "basis": s["basis"]}
        out = {"id": row["id"], "title": row["title"], "category": row["category"], "suggestion": sugg}
        if cands is not None and row["id"] not in no:
            m = self.link_match(row["title"], cands=[c for c in cands if c[0] != row["id"]])
            if m:
                out["match"] = m
        return out

    def _inbox_rows(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM items WHERE deleted_at IS NULL AND in_inbox = 1 ORDER BY created_at, sort"
        ).fetchall()

    def inbox_list(self) -> list[dict]:
        rows = self._inbox_rows()
        if not rows:
            return []
        load = self._load(self.today_date(), 7)
        cands, no = self._link_candidates(), set(self._get("link_no", []) or [])
        return [self._inbox_entry(r, load, cands, no) for r in rows]

    def inbox_add(self, text: str, split: bool | None = None) -> dict:
        """Add one thing to the inbox, or several when the text is a list.

        split=None follows nlp.split_items' default; True/False is the user's explicit choice.
        One item returns its entry; several return {"items": [...], "count": n}.
        """
        s = nlp.split_items(text)
        pieces = s["pieces"] if (s["split"] if split is None else split) and len(s["pieces"]) > 1 else [text]
        ids = []
        with transaction(self.conn):
            for piece in pieces:
                p = nlp.parse(piece, self.now(), self.conn)
                ids.append(self._insert_item(title=p["title"], date=p["date"], time=p["time"], rule=p["rule"],
                                             category=p["category"], priority=p["priority"],
                                             remind=p["remind"], in_inbox=True, area=p["area"]))
        # a note that clearly belongs to a task on the tracker becomes one of its steps right away
        cands, linked, keep = self._link_candidates(), [], []
        for i in ids:
            row = self._raw(i)
            m = self.link_match(row["title"], cands=cands) if self._get("autolink", True) else None
            if m and m["verdict"] == "auto":
                linked.append({**self.task_make_step(i, m["id"], text=m["step"]), "note": row["title"]})
            else:
                keep.append(i)
        entries = [self._inbox_entry(self._raw(i), None, cands) for i in keep]
        if len(ids) == 1 and entries:
            return entries[0]
        return {"items": entries, "count": len(entries), "linked": linked}

    def capture(self, text: str, split: bool | None = None) -> dict:
        """The one capture box. Each piece: part of a task on the tracker -> a step of it;
        has a day, time or repeat -> scheduled; otherwise it waits under "Not planned yet"."""
        s = nlp.split_items(text)
        pieces = s["pieces"] if (s["split"] if split is None else split) and len(s["pieces"]) > 1 else [text]
        now, auto = self.now(), self._get("autolink", True)
        cands = self._link_candidates()
        out: dict = {"tasks": [], "inbox": [], "linked": []}
        for piece in pieces:
            p = nlp.parse(piece, now, self.conn)
            someday = bool(SOMEDAY.search(piece))
            dated = bool(p["date"] or p["rule"] or p["time"]) or not someday   # typed on Today = for today
            day = p["date"] or (self.today_date().isoformat() if not p["rule"] and not someday else None)
            if someday:
                p["title"] = SOMEDAY.sub("", p["title"]).strip(" ,.-") or p["title"]
            with transaction(self.conn):
                iid = self._insert_item(title=p["title"], date=day, time=p["time"], rule=p["rule"],
                                        category=p["category"], priority=p["priority"], remind=p["remind"],
                                        in_inbox=not dated, area=p["area"])
            m = None if p["rule"] else self.link_match(p["title"], cands=cands)
            if m and m["verdict"] == "auto" and auto:
                out["linked"].append({**self.task_make_step(iid, m["id"], text=m["step"]), "note": p["title"]})
            elif dated:
                out["tasks"].append({**self._occ_for(iid), "match": m if m and m["verdict"] != "same" else None})
            else:
                out["inbox"].append(self._inbox_entry(self._raw(iid), None, cands))
        return out

    def inbox_split(self, text: str = "") -> dict:
        """Preview for the Brain inbox: how a capture would be split, with each piece's title."""
        s = nlp.split_items(text)
        now = self.now()
        return {"split": s["split"], "pieces": [nlp.parse(p, now, self.conn)["title"] for p in s["pieces"]]}

    def inbox_accept(self, id: str | None = None, all: bool = False) -> int:
        if all:
            rows = self._inbox_rows()
        elif id:
            rows = [r for r in self._inbox_rows() if r["id"] == id]
        else:
            raise ValueError("inbox.accept needs id or all:true")
        if not rows:
            return 0
        load = self._load(self.today_date(), 7)
        n = 0
        with transaction(self.conn):
            for r in rows:
                entry = self._inbox_entry(r, load)
                d = r["date"] or entry["suggestion"]["date"]
                rule = r["rule"]
                if rule:
                    rule = json.dumps(recurrence.normalize(rule, d))
                self.conn.execute(
                    "UPDATE items SET date = ?, rule = ?, in_inbox = 0, updated_at = ? WHERE id = ?",
                    (d, rule, self._ts(), r["id"]))
                self._log("move", r, d)
                load[date.fromisoformat(d)] = load.get(date.fromisoformat(d), 0) + 1
                n += 1
        return n

    # ------------------------------------------------------------ habits
    def _habit(self, row: sqlite3.Row) -> dict:
        today = self.today_date()
        logs = {r["date"] for r in self.conn.execute(
            "SELECT date FROM habit_logs WHERE habit_id = ?", (row["id"],))}
        monday = today - timedelta(days=today.weekday())
        week = [(monday + timedelta(days=i)).isoformat() in logs for i in range(7)]
        d = today if today.isoformat() in logs else today - timedelta(days=1)
        streak = 0
        while d.isoformat() in logs:
            streak += 1
            d -= timedelta(days=1)
        created = datetime.fromisoformat(row["created_at"]).date()
        span = max(1, min(30, (today - created).days + 1))
        window = {(today - timedelta(days=i)).isoformat() for i in range(span)}
        pct30 = round(100 * len(window & logs) / span)
        return {"id": row["id"], "name": row["name"], "icon": row["icon"], "category": row["category"],
                "week": week, "streak": streak, "pct30": pct30}

    def _habit_row(self, id: str) -> sqlite3.Row:
        row = self.conn.execute("SELECT * FROM habits WHERE id = ? AND archived = 0", (id,)).fetchone()
        if row is None:
            raise ValueError(f"Habit not found: {id}")
        return row

    def habits_list(self) -> list[dict]:
        return [self._habit(r) for r in self.conn.execute(
            "SELECT * FROM habits WHERE archived = 0 ORDER BY sort, created_at")]

    def habits_toggle(self, id: str, date: str | None = None) -> dict:
        row = self._habit_row(id)
        d = _iso(date) or self.today_date().isoformat()
        with transaction(self.conn):
            if self.conn.execute("SELECT 1 FROM habit_logs WHERE habit_id = ? AND date = ?",
                                 (id, d)).fetchone():
                self.conn.execute("DELETE FROM habit_logs WHERE habit_id = ? AND date = ?", (id, d))
            else:
                self.conn.execute("INSERT INTO habit_logs(habit_id, date) VALUES(?,?)", (id, d))
        return self._habit(row)

    def habits_create(self, name: str, icon: str | None = None, category: str | None = None) -> dict:
        name = (name or "").strip()
        if not name:
            raise ValueError("Habit name is required")
        hid = _uid()
        with transaction(self.conn):
            n = self.conn.execute("SELECT COALESCE(MAX(sort), 0) FROM habits").fetchone()[0]
            self.conn.execute(
                "INSERT INTO habits(id, name, icon, category, created_at, sort) VALUES(?,?,?,?,?,?)",
                (hid, name, icon or DEFAULT_HABIT_ICON, category or learn.categorize(name, self.conn),
                 self._ts(), n + 1))
        return self._habit(self._habit_row(hid))

    def habits_delete(self, id: str) -> bool:
        self._habit_row(id)
        with transaction(self.conn):
            self.conn.execute("UPDATE habits SET archived = 1 WHERE id = ?", (id,))
        return True

    # ------------------------------------------------------------ notes
    def _notebook(self, row: sqlite3.Row) -> dict:
        count = self.conn.execute("SELECT COUNT(*) FROM pages WHERE notebook_id = ?",
                                  (row["id"],)).fetchone()[0]
        return {"id": row["id"], "name": row["name"], "color": row["color"], "count": count}

    @staticmethod
    def _sticky(row: sqlite3.Row) -> dict:
        return {"id": row["id"], "text": row["text"], "color": row["color"]}

    @staticmethod
    def _page(row: sqlite3.Row) -> dict:
        return {"id": row["id"], "title": row["title"], "lines": _norm_lines(row["lines"]),
                "paper": row["paper"]}

    def notes_list(self) -> dict:
        return {
            "notebooks": [self._notebook(r) for r in self.conn.execute(
                "SELECT * FROM notebooks ORDER BY sort, name")],
            "stickies": [self._sticky(r) for r in self.conn.execute(
                "SELECT * FROM stickies ORDER BY sort")],
        }

    def notes_pages(self, notebook_id: str) -> list[dict]:
        return [self._page(r) for r in self.conn.execute(
            "SELECT * FROM pages WHERE notebook_id = ? ORDER BY sort, created_at", (notebook_id,))]

    def notes_save_page(self, notebook_id: str, title: str = "", lines: Any = None,
                        paper: str | None = None, id: str | None = None) -> dict:
        if self.conn.execute("SELECT 1 FROM notebooks WHERE id = ?", (notebook_id,)).fetchone() is None:
            raise ValueError(f"Notebook not found: {notebook_id}")
        lines_j = json.dumps(_norm_lines(lines))
        ts = self._ts()
        with transaction(self.conn):
            existing = self.conn.execute("SELECT * FROM pages WHERE id = ?", (id,)).fetchone() if id else None
            if existing is not None:
                self.conn.execute(
                    "UPDATE pages SET notebook_id = ?, title = ?, lines = ?, paper = ?, updated_at = ? "
                    "WHERE id = ?",
                    (notebook_id, title or "", lines_j, paper or existing["paper"], ts, id))
            else:
                id = id or _uid()
                n = self.conn.execute("SELECT COALESCE(MAX(sort), 0) FROM pages WHERE notebook_id = ?",
                                      (notebook_id,)).fetchone()[0]
                self.conn.execute(
                    "INSERT INTO pages(id, notebook_id, title, lines, paper, sort, created_at, updated_at) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (id, notebook_id, title or "", lines_j, paper or DEFAULT_PAPER, n + 1, ts, ts))
        return self._page(self.conn.execute("SELECT * FROM pages WHERE id = ?", (id,)).fetchone())

    def notes_delete_page(self, id: str) -> bool:
        with transaction(self.conn):
            self.conn.execute("DELETE FROM pages WHERE id = ?", (id,))
        return True

    def notes_save_notebook(self, name: str, color: str | None = None, id: str | None = None) -> dict:
        name = (name or "").strip()
        if not name:
            raise ValueError("Notebook name is required")
        with transaction(self.conn):
            existing = self.conn.execute("SELECT * FROM notebooks WHERE id = ?", (id,)).fetchone() if id else None
            if existing is not None:
                self.conn.execute("UPDATE notebooks SET name = ?, color = ? WHERE id = ?",
                                  (name, color or existing["color"], id))
            else:
                id = id or _uid()
                n = self.conn.execute("SELECT COALESCE(MAX(sort), 0) FROM notebooks").fetchone()[0]
                self.conn.execute("INSERT INTO notebooks(id, name, color, sort) VALUES(?,?,?,?)",
                                  (id, name, color or "#FBF3D5", n + 1))
        return self._notebook(self.conn.execute("SELECT * FROM notebooks WHERE id = ?", (id,)).fetchone())

    def stickies_save(self, text: str = "", color: str | None = None, id: str | None = None) -> dict:
        with transaction(self.conn):
            existing = self.conn.execute("SELECT * FROM stickies WHERE id = ?", (id,)).fetchone() if id else None
            if existing is not None:
                self.conn.execute("UPDATE stickies SET text = ?, color = ? WHERE id = ?",
                                  (text or "", color or existing["color"], id))
            else:
                id = id or _uid()
                n = self.conn.execute("SELECT COALESCE(MAX(sort), 0) FROM stickies").fetchone()[0]
                self.conn.execute("INSERT INTO stickies(id, text, color, sort) VALUES(?,?,?,?)",
                                  (id, text or "", color or "#FBE38E", n + 1))
        return self._sticky(self.conn.execute("SELECT * FROM stickies WHERE id = ?", (id,)).fetchone())

    def stickies_delete(self, id: str) -> bool:
        with transaction(self.conn):
            self.conn.execute("DELETE FROM stickies WHERE id = ?", (id,))
        return True

    # ------------------------------------------------------------ learning
    def insights(self, area: str | None = None) -> dict:
        return learn.insights(self.conn, self.today_date(), _area(area))

    def suggestions(self) -> list[dict]:
        now = self.now()
        today = now.date()
        return learn.suggestions(self.conn, today, now_hour=now.hour + now.minute / 60,
                                 load=self._load(today, 7))

    # ------------------------------------------------------------ settings / license
    def settings_get(self, key: str) -> Any:
        return self._get(key)

    def settings_set(self, key: str, value: Any = None) -> Any:
        with transaction(self.conn):
            return self._set(key, value)

    def license_status(self) -> dict:
        return licensing.status(self._get, self.settings_set, self.now())

    def license_redeem(self, code: str = "") -> dict:
        """Unlock with a work access code. Wrong codes change nothing."""
        if not licensing.code_valid(code):
            raise ValueError("That code isn't valid. Check it and try again.")
        self.settings_set(licensing.ACCESS_CODE_KEY, licensing.normalize_code(code))
        return self.license_status()

    # ------------------------------------------------------------ samples
    def data_clear_samples(self) -> int:
        ids = self._get("seed_ids", {}) or {}
        n = 0
        ts = self._ts()
        with transaction(self.conn):
            for iid in ids.get("items", []):
                n += self.conn.execute(
                    "UPDATE items SET deleted_at = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
                    (ts, ts, iid)).rowcount
            for hid in ids.get("habits", []):
                n += self.conn.execute("UPDATE habits SET archived = 1 WHERE id = ? AND archived = 0",
                                       (hid,)).rowcount
            for pid in ids.get("pages", []):
                n += self.conn.execute("DELETE FROM pages WHERE id = ?", (pid,)).rowcount
            for nid in ids.get("notebooks", []):
                # keep a sample notebook if the user has written their own pages in it
                if self.conn.execute("SELECT COUNT(*) FROM pages WHERE notebook_id = ?",
                                     (nid,)).fetchone()[0] == 0:
                    n += self.conn.execute("DELETE FROM notebooks WHERE id = ?", (nid,)).rowcount
            for sid in ids.get("stickies", []):
                n += self.conn.execute("DELETE FROM stickies WHERE id = ?", (sid,)).rowcount
            self._set("seed_ids", {})
        return n


def create_service(path: str | None = None, clock: Callable[[], datetime] | None = None,
                   wipe_legacy: bool = True, seed_first_run: bool = True) -> Service:
    """Convenience startup: open the DB, wipe legacy files once, seed on first run."""
    from . import paths, seed as seed_mod
    conn = db.open_db(path or paths.db_path())
    if wipe_legacy:
        with transaction(conn):
            paths.wipe_legacy(conn)
    svc = Service(conn, clock)
    if seed_first_run:
        seed_mod.seed(svc)
    return svc
