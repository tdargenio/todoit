"""SQLite connection, schema and migrations.

One connection, used from one thread. Autocommit mode (isolation_level=None);
multi-statement changes go through ``transaction(conn)``.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS settings(
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS items(
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'Focus',
    priority INTEGER NOT NULL DEFAULT 0,
    date TEXT,
    time TEXT,
    duration_min INTEGER,
    rule TEXT,
    done_at TEXT,
    in_inbox INTEGER NOT NULL DEFAULT 0,
    steps TEXT NOT NULL DEFAULT '[]',
    sort REAL NOT NULL DEFAULT 0,
    remind INTEGER NOT NULL DEFAULT 0,
    rolled INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_date ON items(date);
CREATE TABLE IF NOT EXISTS completions(
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    occ_date TEXT NOT NULL,
    done_at TEXT NOT NULL,
    PRIMARY KEY(item_id, occ_date)
);
CREATE TABLE IF NOT EXISTS overrides(
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    occ_date TEXT NOT NULL,
    new_date TEXT,
    new_time TEXT,
    skipped INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(item_id, occ_date)
);
CREATE TABLE IF NOT EXISTS habits(
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    icon TEXT,
    category TEXT,
    created_at TEXT NOT NULL,
    archived INTEGER NOT NULL DEFAULT 0,
    sort REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS habit_logs(
    habit_id TEXT NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    PRIMARY KEY(habit_id, date)
);
CREATE TABLE IF NOT EXISTS notebooks(
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    color TEXT,
    sort REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS pages(
    id TEXT PRIMARY KEY,
    notebook_id TEXT NOT NULL REFERENCES notebooks(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT '',
    lines TEXT NOT NULL DEFAULT '[]',
    paper TEXT NOT NULL DEFAULT 'lined',
    sort REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stickies(
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL DEFAULT '',
    color TEXT,
    sort REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS activity(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT,
    action TEXT NOT NULL,
    ts TEXT NOT NULL,
    date TEXT,
    hour INTEGER,
    weekday INTEGER,
    category TEXT,
    planned_time TEXT
);
CREATE INDEX IF NOT EXISTS idx_activity_action ON activity(action, ts);
"""

# v2: master tracker (lead time, people, links, tags, reminder offsets, status),
# per-occurrence status, comments, reminders sent, notifications, areas.
SCHEMA_V2 = """
ALTER TABLE items ADD COLUMN lead_days INTEGER;
ALTER TABLE items ADD COLUMN people TEXT NOT NULL DEFAULT '[]';
ALTER TABLE items ADD COLUMN links TEXT NOT NULL DEFAULT '[]';
ALTER TABLE items ADD COLUMN tags TEXT NOT NULL DEFAULT '[]';
ALTER TABLE items ADD COLUMN reminders TEXT NOT NULL DEFAULT '[]';
ALTER TABLE items ADD COLUMN status TEXT NOT NULL DEFAULT 'not_started';
ALTER TABLE items ADD COLUMN orig_date TEXT;
ALTER TABLE items ADD COLUMN area TEXT NOT NULL DEFAULT 'personal';
UPDATE items SET status = 'done' WHERE done_at IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_items_area ON items(area);
CREATE TABLE IF NOT EXISTS occ_status(
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    occ_date TEXT NOT NULL,
    status TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(item_id, occ_date)
);
CREATE TABLE IF NOT EXISTS comments(
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    occ_date TEXT,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comments_item ON comments(item_id);
CREATE TABLE IF NOT EXISTS sent_reminders(
    item_id TEXT NOT NULL,
    occ_date TEXT NOT NULL,
    kind TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    PRIMARY KEY(item_id, occ_date, kind)
);
CREATE TABLE IF NOT EXISTS notifications(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    icon TEXT,
    created_at TEXT NOT NULL,
    read INTEGER NOT NULL DEFAULT 0,
    item_id TEXT
);
"""

# Each entry upgrades the schema by one version. Index i takes user_version i -> i+1.
# v3: steps keep one definition per series but are checked off and planned per occurrence
# (like the original app's per-instance step completion), plus Task/Filing type.
SCHEMA_V3 = """
CREATE TABLE IF NOT EXISTS step_status(
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    occ_key TEXT NOT NULL,
    step_id TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    plan_date TEXT,
    PRIMARY KEY(item_id, occ_key, step_id)
);
CREATE INDEX IF NOT EXISTS idx_step_status_plan ON step_status(plan_date);
ALTER TABLE items ADD COLUMN kind TEXT NOT NULL DEFAULT 'task';
ALTER TABLE comments ADD COLUMN edited_at TEXT;
"""

SCHEMA_V4 = """
CREATE TABLE IF NOT EXISTS attachments(
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    occ_key TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    stored_path TEXT,
    source_path TEXT,
    size INTEGER,
    subject TEXT,
    sender TEXT,
    sent_at TEXT,
    status TEXT NOT NULL DEFAULT 'none',
    note TEXT NOT NULL DEFAULT '',
    added_at TEXT NOT NULL,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_attachments_item ON attachments(item_id, occ_key);
"""

# v5: generic deadline types instead of Task/Filing, and a work day per task (or repeat) that is
# separate from its due date. Anything that had a start-work lead or was a filing is a firm deadline.
SCHEMA_V5 = """
UPDATE items SET kind = CASE WHEN kind = 'filing' OR lead_days IS NOT NULL THEN 'firm' ELSE 'flexible' END;
CREATE TABLE IF NOT EXISTS work_plan(
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    occ_key TEXT NOT NULL DEFAULT '',
    work_date TEXT,
    worked_at TEXT,
    rolled INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(item_id, occ_key)
);
CREATE INDEX IF NOT EXISTS idx_work_plan_date ON work_plan(work_date);
"""

# v6: attached emails can follow their thread in Microsoft 365 (new replies show on the task).
SCHEMA_V6 = """
ALTER TABLE attachments ADD COLUMN msg_id TEXT;
ALTER TABLE attachments ADD COLUMN conv_id TEXT;
ALTER TABLE attachments ADD COLUMN thread TEXT;
ALTER TABLE attachments ADD COLUMN thread_seen INTEGER NOT NULL DEFAULT 0;
ALTER TABLE attachments ADD COLUMN synced_at TEXT;
"""

# v7: steps added to one occurrence only ("this month also needs ..."), e.g. from a brain dump.
# Check-offs and planned days stay in step_status like every other step.
SCHEMA_V7 = """
CREATE TABLE IF NOT EXISTS extra_steps(
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    occ_key TEXT NOT NULL,
    text TEXT NOT NULL,
    firm INTEGER NOT NULL DEFAULT 0,
    src_id TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_extra_steps_item ON extra_steps(item_id, occ_key);
"""

# v8: Outlook meetings (read-only copies, replaced on every refresh) and what to do with repeating ones.
SCHEMA_V8 = """
CREATE TABLE IF NOT EXISTS meetings(
    id TEXT PRIMARY KEY,
    series_id TEXT,
    subject TEXT NOT NULL,
    date TEXT NOT NULL,
    start TEXT,
    end TEXT,
    end_date TEXT NOT NULL,
    minutes INTEGER NOT NULL DEFAULT 0,
    all_day INTEGER NOT NULL DEFAULT 0,
    location TEXT,
    organizer TEXT,
    online TEXT,
    web TEXT,
    show_as TEXT,
    tentative INTEGER NOT NULL DEFAULT 0,
    hidden INTEGER NOT NULL DEFAULT 0,
    link_kind TEXT,
    item_id TEXT,
    occ_key TEXT NOT NULL DEFAULT '',
    step_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_meetings_date ON meetings(date);
CREATE INDEX IF NOT EXISTS idx_meetings_item ON meetings(item_id);
CREATE TABLE IF NOT EXISTS meeting_rules(
    key TEXT PRIMARY KEY,
    mode TEXT NOT NULL,
    item_id TEXT
);
"""

MIGRATIONS: list[str] = [SCHEMA_V1, SCHEMA_V2, SCHEMA_V3, SCHEMA_V4, SCHEMA_V5, SCHEMA_V6, SCHEMA_V7, SCHEMA_V8]

SCHEMA_VERSION = len(MIGRATIONS)


def open_db(path: str | Path) -> sqlite3.Connection:
    """Open (and create/migrate) the database at ``path``."""
    path = str(path)
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> int:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema {version} is newer than this app supports ({SCHEMA_VERSION})."
        )
    while version < SCHEMA_VERSION:
        script = MIGRATIONS[version]
        conn.executescript(
            "BEGIN;\n" + script + f"\nPRAGMA user_version = {version + 1};\nCOMMIT;"
        )
        version += 1
    return version


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """BEGIN IMMEDIATE ... COMMIT; nested calls join the outer transaction."""
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def get_setting(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is None or row[0] is None:
        return default
    try:
        return json.loads(row[0])
    except (ValueError, TypeError):
        return row[0]


def set_setting(conn: sqlite3.Connection, key: str, value: Any) -> Any:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value)),
    )
    return value
