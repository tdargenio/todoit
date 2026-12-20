"""Build a realistic, lived-in database for Microsoft Store screenshots.

    python packaging/store_demo_data.py <data_dir>

Simulates ~10 weeks of use (work + personal, a master tracker of recurring
deadlines, habits, notes) by driving the real Service with a moving clock, so
Insights, History and on-time rates are genuine outputs of the app.
Never point this at a real user's data folder.
"""
from __future__ import annotations

import random
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from todoit.core.scheduler import Scheduler  # noqa: E402
from todoit.core.service import create_service  # noqa: E402

rnd = random.Random(24)
NOW = datetime.combine(date.today(), time(9, 40))
clock_value = [NOW - timedelta(days=72)]


def clock():
    return clock_value[0]


def at(d: date, hh: int, mm: int = 0):
    clock_value[0] = datetime.combine(d, time(hh, mm))


def main(data_dir: str):
    out = Path(data_dir)
    out.mkdir(parents=True, exist_ok=True)
    db = out / "todoit.db"
    if db.exists():
        raise SystemExit(f"{db} already exists; use an empty folder")
    svc = create_service(str(db), clock=clock, wipe_legacy=False, seed_first_run=True)
    d = svc.dispatch
    sched = Scheduler(svc)
    d("data.clear_samples", {})
    for k, v in {"tour_done": True, "theme": "Ambiance", "area_filter": "all"}.items():
        d("settings.set", {"key": k, "value": v})

    start = (NOW - timedelta(days=72)).date()
    at(start, 9)

    def rule(freq, **kw):
        return {"freq": freq, "interval": kw.pop("interval", 1), **kw}

    # ---- master tracker: recurring responsibilities ---------------------------------
    T = {}
    T["tax"] = d("task.create", {"title": "Quarterly sales tax filing", "date": "2026-10-15", "rule": rule("monthly", interval=3, bymonthday=[15]),
                                 "category": "Money", "area": "work", "lead_days": 7, "reminders": [14, 7, 3, 1, 0], "tags": ["tax", "state"],
                                 "people": [{"role": "Tech POC", "name": "Dana Ruiz"}, {"role": "PPM POC", "name": "Lee Park"}],
                                 "steps": [{"text": "Export Q4 sales from the POS", "done": False}, {"text": "Reconcile with bank deposits", "done": False},
                                           {"text": "File on the state portal", "done": False}, {"text": "Save confirmation to the Filings folder", "done": False}],
                                 "links": [{"label": "Filings", "target": "C:\\Users\\Public\\Documents\\Filings"}, {"label": "State tax portal", "target": "https://www.example.gov/tax"}]})
    T["payroll"] = d("task.create", {"title": "Payroll report", "date": str(start + timedelta(days=(4 - start.weekday()) % 7)), "rule": rule("weekly", interval=2, byweekday=[4]),
                                     "category": "Focus", "area": "work", "lead_days": 2, "reminders": [1, 0], "time": "10:00",
                                     "people": [{"role": "Approver", "name": "Morgan Hale"}]})
    T["standup"] = d("task.create", {"title": "Team standup notes", "date": str(start), "time": "09:30", "rule": rule("weekly", byweekday=[0, 1, 2, 3, 4]),
                                     "category": "Focus", "area": "work"})
    T["invoice"] = d("task.create", {"title": "Client invoices", "date": "2026-10-31", "rule": rule("monthly", bymonthday=[31]), "category": "Money",
                                     "area": "work", "lead_days": 3, "reminders": [3, 1], "people": [{"role": "Client", "name": "Northwind Co."}]})
    T["compliance"] = d("task.create", {"title": "Safety compliance audit", "date": "2027-01-08", "rule": rule("monthly", interval=6, bymonthday=[8]),
                                        "category": "Focus", "area": "work", "lead_days": 14, "reminders": [30, 14, 7, 1], "tags": ["audit"],
                                        "people": [{"role": "Inspector", "name": "J. Whitaker"}]})
    T["license"] = d("task.create", {"title": "Renew business license", "date": "2027-01-20", "rule": rule("yearly"), "category": "Errand",
                                     "area": "work", "lead_days": 30, "reminders": [30, 14, 7]})
    T["rent"] = d("task.create", {"title": "Pay rent", "date": "2026-11-01", "time": "09:00", "rule": rule("monthly", bymonthday=[1]), "category": "Money",
                                  "area": "personal", "reminders": [3, 0]})
    T["gym"] = d("task.create", {"title": "Gym", "date": str(start), "time": "18:30", "rule": rule("weekly", byweekday=[0, 2, 4]), "category": "Health", "area": "personal"})
    T["plants"] = d("task.create", {"title": "Water the plants", "date": str(start), "time": "08:00", "rule": rule("weekly", byweekday=[6]), "category": "Home", "area": "personal"})
    T["car"] = d("task.create", {"title": "Car registration", "date": "2027-02-12", "rule": rule("yearly"), "category": "Errand", "area": "personal",
                                 "lead_days": 14, "reminders": [30, 14, 3]})
    T["mom"] = d("task.create", {"title": "Call Mom", "date": str(start), "time": "19:00", "rule": rule("weekly", byweekday=[6]), "category": "People", "area": "personal"})

    habits = [d("habits.create", {"name": n, "icon": i}) for n, i in
              [("Drink water", "ti-glass-full"), ("Read 20 minutes", "ti-book"), ("Walk 8k steps", "ti-run"), ("No phone after 10", "ti-device-mobile-off")]]

    one_offs = ["Book dentist cleaning", "Order printer toner", "Reply to Northwind proposal", "Update résumé", "Pick up dry cleaning",
                "Schedule 1:1 with Lee", "Return library books", "Renew passport photos", "Plan Sam's birthday dinner", "Review vendor contract",
                "Back up laptop", "Cancel unused streaming sub", "Fix leaky faucet", "Draft Q1 goals", "Send thank-you note to Dana"]

    # ---- replay ~10 weeks of real use --------------------------------------------------
    day = start
    while day < NOW.date():
        at(day, 7, 50)
        if day.weekday() < 5 and rnd.random() < 0.55:
            title = one_offs.pop(0) if one_offs else None
            if title:
                o = d("task.create", {"title": title, "date": str(day + timedelta(days=rnd.choice([0, 0, 1, 2]))),
                                      "area": "work" if rnd.random() < 0.5 else "personal",
                                      "category": rnd.choice(["Focus", "Errand", "People", "Home", "Money"])})
        items = d("day", {"date": str(day)})["items"]
        for it in items:
            if it.get("done") or it["id"] == T["tax"]["id"]:
                continue  # the filing is finished late below, on purpose
            p = 0.93 if it.get("recurring") else 0.85
            if day.weekday() >= 5:
                p -= 0.12
            if rnd.random() < p:
                if it.get("time"):
                    hh, mm = map(int, it["time"].split(":"))
                    hh = min(22, max(7, hh + rnd.choice([0, 0, 0, 1, -1])))
                else:
                    hh = rnd.choice([9, 10, 10, 11, 11, 14, 15, 16])
                    mm = rnd.randrange(0, 60)
                at(day, hh, mm)
                d("task.complete", {"id": it["id"], "occ": it["occ"], "done": True})
        for h, p in zip(habits, (0.9, 0.7, 0.62, 0.5)):
            if rnd.random() < p:
                at(day, 21, 0)
                d("habits.toggle", {"id": h["id"], "date": str(day)})
        day += timedelta(days=1)
        at(day, 0, 5)
        sched.tick(clock())  # the real nightly rollover

    # filings: complete the October quarter late, so History shows a real record
    at(date(2026, 10, 17), 11, 20)
    try:
        d("task.complete", {"id": T["tax"]["id"], "occ": "2026-10-15", "done": True})
    except Exception:
        pass

    # ---- today: a believable mix ----------------------------------------------------------
    clock_value[0] = NOW
    today = NOW.date()
    for title, t, cat, area in [("Prep slides for Thursday review", "11:00", "Focus", "work"), ("Lunch with Priya", "12:30", "People", "personal"),
                                ("Approve expense reports", "15:00", "Money", "work"), ("Pick up groceries", None, "Errand", "personal")]:
        d("task.create", {"title": title, "date": str(today), "time": t, "category": cat, "area": area})
    for it in d("today", {})["items"]:  # a believable morning: the first two things are already done
        if it["title"] in ("Team standup notes", "Prep slides for Thursday review"):
            at(today, 9 if it["title"].startswith("Team") else 10, 35)
            d("task.complete", {"id": it["id"], "occ": it["occ"], "done": True})
    clock_value[0] = NOW
    for txt in ["renew passport", "gift idea for Sam: film camera", "look into standing desk", "ask Dana about Q1 deadlines"]:
        d("inbox.add", {"text": txt})

    d("tracker.set_status", {"id": T["compliance"]["id"], "status": "in_progress"})
    d("comments.add", {"id": T["tax"]["id"], "text": "Emailed Dana for the December POS export."})
    d("comments.add", {"id": T["tax"]["id"], "text": "Dana sent the numbers. Reconciling tomorrow morning."})
    d("comments.add", {"id": T["compliance"]["id"], "text": "Waiting on the fire-extinguisher inspection report."})

    # ---- notes ------------------------------------------------------------------------------
    nbs = d("notes.list", {})
    personal = nbs["notebooks"][0]["id"] if nbs.get("notebooks") else d("notes.save_notebook", {"name": "Personal"})["id"]
    work = d("notes.save_notebook", {"name": "Work"})["id"]
    d("notes.save_page", {"notebook_id": work, "title": "Q1 filing checklist", "paper": "Cream", "lines": [
        {"text": "Pull POS export for Jan–Mar", "done": True}, {"text": "Reconcile against bank deposits", "done": True},
        {"text": "Confirm exemption certificates", "done": False}, {"text": "File on the state portal by the 15th", "done": False},
        {"text": "Save confirmation PDF to Filings", "done": False}]})
    d("notes.save_page", {"notebook_id": personal, "title": "Weekend", "paper": "Mint", "lines": [
        {"text": "Farmers market, early", "done": False}, {"text": "Call Mom Sunday", "done": False}, {"text": "Finish the mystery novel", "done": False}]})
    for text, color in [("Dentist moved to Tue 3:15", "#FBE38E"), ("Wi-Fi for guests:\nbluehouse-guest", "#A8E6CF")]:
        d("stickies.save", {"text": text, "color": color})
    print("demo data ready:", db)


if __name__ == "__main__":
    main(sys.argv[1])
