"""First-run getting-started content. Everything created here is recorded in
settings.seed_ids so ``data.clear_samples`` can remove exactly this, and the
learner can ignore it."""
from __future__ import annotations

from datetime import timedelta

from .db import transaction

SEEDED_KEY = "seeded"
SEED_IDS_KEY = "seed_ids"

WELCOME_LINES = [
    {"text": "Welcome to ToDo It.", "done": False},
    {"text": "This is a notebook page. Write anything here.", "done": False},
    {"text": "Tick a line to mark it done.", "done": True},
    {"text": "Drag the corner to turn the page.", "done": False},
    {"text": "Everything stays on this PC.", "done": False},
]


def seed(service) -> bool:
    """Seed once. Returns True if content was created, False if already seeded."""
    if service._get(SEEDED_KEY):
        return False
    today = service.today_date()
    ids: dict[str, list[str]] = {"items": [], "habits": [], "notebooks": [], "pages": [], "stickies": []}
    with transaction(service.conn):
        add = service._insert_item
        ids["items"].append(add(
            title="Try the capture bar: type 'call mom tomorrow 6pm'", date=today.isoformat(),
            time=None, rule=None, category="Focus",
            notes="Dates, times, repeats and categories are understood as you type.", log=False))
        ids["items"].append(add(
            title="Tap the circle to complete this task", date=today.isoformat(), time=None,
            rule=None, category="Focus", log=False))
        ids["items"].append(add(
            title="Drag this task to another day in Week view",
            date=(today + timedelta(days=1)).isoformat(), time=None, rule=None, category="Focus",
            steps=[{"text": "Open Week", "done": False}, {"text": "Drag me", "done": False}], log=False))
        ids["items"].append(add(
            title="Plan tomorrow", date=today.isoformat(), time="21:00",
            rule={"freq": "daily", "interval": 1, "byweekday": [], "bymonthday": [], "until": None},
            category="Home", notes="A five-minute daily ritual. Repeating tasks are one item, never copies.",
            log=False))

        habit = service.habits_create("Drink water", icon="ti-glass-full", category="Health")
        ids["habits"].append(habit["id"])

        nb = service.notes_save_notebook("Personal", color="#FBF3D5")
        ids["notebooks"].append(nb["id"])
        page = service.notes_save_page(notebook_id=nb["id"], title="Welcome", lines=WELCOME_LINES)
        ids["pages"].append(page["id"])

        for text, color in (("Water the plants!", "#FBE38E"), ("Ideas go here", "#A8E6CF")):
            ids["stickies"].append(service.stickies_save(text=text, color=color)["id"])

        service._set(SEED_IDS_KEY, ids)
        service._set(SEEDED_KEY, True)
    return True
