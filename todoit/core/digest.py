"""The daily digest email: what's past due, what starts today, what's due in the next 7 days.

Built from the weekly list on this PC; sent (optionally) through the person's own Microsoft 365 mailbox,
to themselves. Plain inline-styled HTML so it looks right in Outlook.
"""
from __future__ import annotations

from datetime import date, timedelta
from html import escape

NAVY, CARD, LINE, TEXT, MUTED, GOLD, CYAN, RED = "#0B1830", "#12233F", "#22385C", "#EAF2FF", "#9FB3CF", "#E3B866", "#5FD4E8", "#FF7A85"


def build(service) -> dict:
    today = service.today_date()
    rows = service.tracker_week(today.isoformat())["rows"] + \
        service.tracker_week((today + timedelta(days=7)).isoformat())["rows"]
    seen, past_due, starting, soon = set(), [], [], []
    for r in rows:
        k = (r["id"], r["occ"] or r["due"])
        if k in seen or r["status"] == "done":
            continue
        seen.add(k)
        if r["status"] == "past_due":
            past_due.append(r)
        elif r["days_until"] <= 7:
            soon.append(r)
        elif r["start_work"] and r["start_work"] <= today.isoformat():
            starting.append(r)
    past_due.sort(key=lambda r: r["due"])
    soon.sort(key=lambda r: (r["due"], r["title"].lower()))
    starting.sort(key=lambda r: (r["due"], r["title"].lower()))
    return {"date": today.isoformat(), "past_due": past_due, "due_soon": soon, "working": starting,
            "count": len(past_due) + len(soon) + len(starting)}


def _when(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.strftime('%a')}, {d.strftime('%b')} {d.day}"


def subject(d: dict) -> str:
    parts = []
    if d["past_due"]:
        parts.append(f"{len(d['past_due'])} past due")
    if d["due_soon"]:
        parts.append(f"{len(d['due_soon'])} due this week")
    if d["working"]:
        parts.append(f"{len(d['working'])} in progress")
    return "ToDo It · " + (", ".join(parts) if parts else "nothing due this week")


def html(d: dict) -> str:
    def row(r, tone):
        note = (f"{r['late_by']} day{'s' if r['late_by'] != 1 else ''} late" if r["status"] == "past_due"
                else "due today" if r["days_until"] == 0 else "due tomorrow" if r["days_until"] == 1
                else f"due {_when(r['due'])}")
        step = f"<div style='color:{MUTED};font-size:12px;margin-top:2px'>Next: {escape(r['next_step']['text'])}</div>" \
            if r.get("next_step") else ""
        ext = f" <span style='color:{GOLD};font-size:12px'>(extended from {_when(r['extended_from'])})</span>" \
            if r.get("extended_from") else ""
        return (f"<tr><td style='padding:9px 12px;border-top:1px solid {LINE}'>"
                f"<div style='color:{TEXT};font-size:14px'>{escape(r['title'])}{ext}</div>{step}</td>"
                f"<td style='padding:9px 12px;border-top:1px solid {LINE};color:{tone};font-size:13px;white-space:nowrap;text-align:right'>{note}</td></tr>")

    def section(title, items, tone):
        if not items:
            return ""
        return (f"<div style='margin:18px 0 6px;color:{tone};font-size:11px;letter-spacing:2px;text-transform:uppercase'>{title}</div>"
                f"<table cellpadding='0' cellspacing='0' width='100%' style='background:{CARD};border:1px solid {LINE};border-radius:10px'>"
                + "".join(row(r, tone) for r in items) + "</table>")

    body = (section("Past due", d["past_due"], RED) + section("Due in the next 7 days", d["due_soon"], CYAN)
            + section("Started, due later", d["working"], GOLD)) or \
        f"<p style='color:{MUTED}'>Nothing past due or due in the next week. Enjoy it.</p>"
    return (f"<div style='background:{NAVY};padding:28px;font-family:Segoe UI,Arial,sans-serif'>"
            f"<div style='color:{GOLD};font-size:11px;letter-spacing:3px'>TODO IT · DAILY DIGEST</div>"
            f"<div style='color:{TEXT};font-family:Georgia,serif;font-size:26px;margin:6px 0 2px'>{_when(d['date'])}</div>"
            f"{body}<p style='color:{MUTED};font-size:11px;margin-top:22px'>Sent from your own mailbox by ToDo It on your PC. "
            f"Turn it off in ToDo It → Settings → Notifications.</p></div>")
