"""Excel export of the master tracker (openpyxl, imported lazily)."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

HEADER_FILL = "00152C"
STATUS_LABELS = {"not_started": "Not started", "in_progress": "In progress", "waiting": "Waiting",
                 "done": "Done", "past_due": "Past due"}
DATE_FMT = "yyyy-mm-dd"
DATETIME_FMT = "yyyy-mm-dd hh:mm"


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


def _dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def _people(people: list[dict]) -> str:
    return "; ".join(f"{p['role']}: {p['name']}" if p.get("role") else p.get("name", "") for p in people)


def export_excel(service, path: str | Path, area: str | None = None) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        path = path.with_suffix(".xlsx")
    path.parent.mkdir(parents=True, exist_ok=True)

    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor=HEADER_FILL)

    def sheet(ws, headers: list[str], widths: list[int]) -> None:
        ws.append(headers)
        for i, w in enumerate(widths, start=1):
            c = ws.cell(row=1, column=i)
            c.font = head_font
            c.fill = head_fill
            c.alignment = Alignment(vertical="center")
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "A2"

    wb = Workbook()

    # Tracker -----------------------------------------------------------------
    ws = wb.active
    ws.title = "Tracker"
    sheet(ws, ["Task", "Category", "Frequency", "Next due", "Start work", "Status", "People",
               "Last done", "On-time %", "Comments count", "Deadline", "Priority", "Steps done",
               "Next step", "Next step planned", "Sticky note"],
          [44, 12, 26, 12, 12, 13, 34, 17, 10, 15, 9, 9, 11, 30, 16, 50])
    rows = service.tracker_list(filter="all", area=area)
    for r in rows:
        ws.append([
            r["title"], r["category"], r["frequency"], _d(r["next_due"]), _d(r["start_work"]),
            STATUS_LABELS.get(r["status"], r["status"]), _people(r["people"]), _dt(r["last_done"]),
            r["on_time_pct"] / 100 if r["on_time_pct"] is not None else None, r["comments"],
            "Firm" if r.get("kind") == "firm" else "Flexible", "Yes" if r.get("priority") else "",
            f'{r["steps_done"]}/{len(r["steps"])}' if r.get("steps") else "",
            (r.get("next_step") or {}).get("text"), _d((r.get("next_step") or {}).get("plan")),
            r.get("notes") or "",
        ])
        n = ws.max_row
        ws.cell(row=n, column=15).number_format = DATE_FMT
        ws.cell(row=n, column=4).number_format = DATE_FMT
        ws.cell(row=n, column=5).number_format = DATE_FMT
        ws.cell(row=n, column=8).number_format = DATETIME_FMT
        ws.cell(row=n, column=9).number_format = "0%"

    # Steps (for the repeat each row is on) -------------------------------------
    ss = wb.create_sheet("Steps")
    sheet(ss, ["Task", "Due", "#", "Step", "Planned", "Done"], [44, 12, 5, 40, 12, 8])
    for r in rows:
        for st in r.get("steps") or []:
            ss.append([r["title"], _d(r["next_due"]), st["n"], st["text"], _d(st["plan"]), "Yes" if st["done"] else ""])
            ss.cell(row=ss.max_row, column=2).number_format = DATE_FMT
            ss.cell(row=ss.max_row, column=5).number_format = DATE_FMT

    # Completion history -------------------------------------------------------
    hs = wb.create_sheet("Completion history")
    sheet(hs, ["Task", "Occurrence", "Done at", "On time / days late"], [44, 12, 17, 20])
    hist = []
    for r in rows:
        for h in service.tracker_history(r["id"]):
            hist.append((r["title"], h))
    hist.sort(key=lambda x: x[1]["done_at"], reverse=True)
    for title, h in hist:
        late = "On time" if h["on_time"] else f"{h['days_late']} day{'s' if h['days_late'] != 1 else ''} late"
        hs.append([title, _d(h["occ"]), _dt(h["done_at"]), late])
        n = hs.max_row
        hs.cell(row=n, column=2).number_format = DATE_FMT
        hs.cell(row=n, column=3).number_format = DATETIME_FMT

    # This week (board: one column per day, plus Pending) ----------------------
    wk = service.week(area=area)
    bs = wb.create_sheet("This week")
    headers = [f"{d['label']} {date.fromisoformat(d['date']).strftime('%m/%d')}" for d in wk["days"]] + ["Pending"]
    sheet(bs, headers, [30] * len(headers))
    columns = [[_cell_text(o) for o in d["items"]] for d in wk["days"]] + [[_cell_text(o) for o in wk["pending"]]]
    for i in range(max((len(c) for c in columns), default=0)):
        bs.append([c[i] if i < len(c) else None for c in columns])
    for row in bs.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")

    wb.save(path)
    return str(path)


def _cell_text(o: dict) -> str:
    mark = "✓ " if o["done"] else ""
    t = f"{o['time']} " if o.get("time") else ""
    return f"{mark}{t}{o['title']}"
