"""paths, db, licensing, seed, ai, and the no-Qt rule."""
import ast
import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from todoit import __version__
from todoit.ai import NullProvider, Provider
from todoit.core import db, licensing, paths, seed
from todoit.core.service import Service, create_service

CORE = Path(__file__).resolve().parents[1] / "todoit" / "core"


def test_version():
    assert __version__ == "24.0.15"


def test_no_qt_imports_in_core():
    for f in CORE.glob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for n in names:
                assert not n.split(".")[0].lower().startswith(("pyside", "pyqt", "qt")), f"{f.name}: {n}"


# ---------------------------------------------------------------- paths

def test_data_dir_override(tmp_path, monkeypatch):
    target = tmp_path / "custom"
    monkeypatch.setenv("TODOIT_DATA_DIR", str(target))
    assert paths.data_dir() == target and target.is_dir()
    assert paths.db_path() == target / "todoit.db"


def test_data_dir_default_localappdata(tmp_path, monkeypatch):
    monkeypatch.delenv("TODOIT_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert paths.data_dir() == tmp_path / "Local" / "ToDoIt"


def test_wipe_legacy_once(tmp_path, monkeypatch):
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    for name in ("dynamic_todo.db", "dynamic_todo.db-wal", "dynamic_todo.db-shm", "dynamic_todo_2.db",
                 "keep_me.db", "todoit.db"):
        (legacy / name).write_text("x")
    found = paths.legacy_db_files([legacy])
    assert sorted(p.name for p in found) == ["dynamic_todo.db", "dynamic_todo.db-shm",
                                             "dynamic_todo.db-wal", "dynamic_todo_2.db"]
    conn = db.open_db(tmp_path / "t.db")
    deleted = paths.wipe_legacy(conn, [legacy])
    assert len(deleted) == 4
    assert sorted(p.name for p in legacy.iterdir()) == ["keep_me.db", "todoit.db"]
    assert db.get_setting(conn, "legacy_wiped")["deleted"] == deleted
    # Second call does nothing even if a file reappears.
    (legacy / "dynamic_todo.db").write_text("x")
    assert paths.wipe_legacy(conn, [legacy]) == []
    assert (legacy / "dynamic_todo.db").exists()


def test_legacy_search_dirs_include_parent_and_cwd(tmp_path, monkeypatch):
    data = tmp_path / "LocalCache" / "Local" / "ToDoIt"
    monkeypatch.setenv("TODOIT_DATA_DIR", str(data))
    monkeypatch.chdir(tmp_path)
    dirs = paths._legacy_search_dirs()
    assert data.parent in dirs and Path.cwd() in dirs


# ---------------------------------------------------------------- db

def test_open_db_settings(tmp_path):
    conn = db.open_db(tmp_path / "x.db")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert conn.row_factory is not None
    conn.close()
    # Reopen: migrations are idempotent.
    conn = db.open_db(tmp_path / "x.db")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION


def test_transaction_rolls_back(tmp_path):
    conn = db.open_db(tmp_path / "x.db")
    with pytest.raises(RuntimeError):
        with db.transaction(conn):
            db.set_setting(conn, "a", 1)
            raise RuntimeError
    assert db.get_setting(conn, "a") is None


def test_newer_schema_refused(tmp_path):
    conn = db.open_db(tmp_path / "x.db")
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
    conn.close()
    with pytest.raises(RuntimeError):
        db.open_db(tmp_path / "x.db")


# ---------------------------------------------------------------- licensing

class Store:
    def __init__(self):
        self.d = {}

    def get(self, k):
        return self.d.get(k)

    def set(self, k, v):
        self.d[k] = v
        return v


NOW = datetime(2026, 12, 16, 9)


def test_dev_trial_counts_down():
    s = Store()
    r = licensing.status(s.get, s.set, NOW, packaged=False, frozen=False)
    assert r == {"state": "dev", "days_left": 7, "price": "$4.99/month"}
    assert licensing.status(s.get, s.set, NOW + timedelta(days=3), packaged=False, frozen=False)["days_left"] == 4
    assert licensing.status(s.get, s.set, NOW + timedelta(days=30), packaged=False, frozen=False) == \
        {"state": "dev", "days_left": 0, "price": "$4.99/month"}


def test_mock_only_in_dev(monkeypatch):
    monkeypatch.setenv("TODOIT_LICENSE_MOCK", "active")
    s = Store()
    assert licensing.status(s.get, s.set, NOW, packaged=False, frozen=False)["state"] == "active"
    assert licensing.status(s.get, s.set, NOW, packaged=False, frozen=True)["state"] != "active"

    def boom():
        raise OSError("no store")
    assert licensing.status(s.get, s.set, NOW, packaged=True, frozen=True, store_query=boom)["state"] != "active"


def test_frozen_unpackaged_expires():
    s = Store()
    licensing.status(s.get, s.set, NOW, packaged=False, frozen=True)
    assert licensing.status(s.get, s.set, NOW + timedelta(days=8), packaged=False, frozen=True)["state"] == "expired"


def test_packaged_store_results():
    s = Store()
    active = lambda: {"is_active": True, "is_trial": False, "trial_seconds": 0, "addon_active": True}
    assert licensing.status(s.get, s.set, NOW, packaged=True, store_query=active)["state"] == "active"
    assert s.d["license_cache"]["state"] == "active"
    trial = lambda: {"is_active": True, "is_trial": True, "trial_seconds": 2.5 * 86400, "addon_active": False}
    assert licensing.status(s.get, s.set, NOW, packaged=True, store_query=trial) == \
        {"state": "trial", "days_left": 3, "price": "$4.99/month"}
    none = lambda: {"is_active": True, "is_trial": False, "trial_seconds": 0, "addon_active": False}
    assert licensing.status(s.get, s.set, NOW, packaged=True, store_query=none)["state"] == "trial"
    assert licensing.status(s.get, s.set, NOW + timedelta(days=9), packaged=True, store_query=none)["state"] == "expired"


def test_store_failure_falls_back_to_cache():
    s = Store()
    active = lambda: {"is_active": True, "is_trial": False, "trial_seconds": 0, "addon_active": True}
    licensing.status(s.get, s.set, NOW, packaged=True, store_query=active)

    def boom():
        raise RuntimeError("winrt exploded")
    assert licensing.status(s.get, s.set, NOW, packaged=True, store_query=boom)["state"] == "active"


def test_status_never_raises():
    def bad_get(k):
        raise RuntimeError("db gone")
    r = licensing.status(bad_get, lambda k, v: v, NOW, packaged=True, store_query=lambda: {})
    assert r["state"] in {"expired", "trial", "dev"}


def test_is_packaged_false_in_tests():
    assert licensing.is_packaged() is False
    assert licensing.SUBSCRIPTION_STORE_ID == ""


# ---------------------------------------------------------------- seed / startup

def test_seed_contents(svc):
    assert seed.seed(svc) is True
    t = svc.today()
    titles = [o["title"] for o in t["items"]]
    assert "Try the capture bar: type 'call mom tomorrow 6pm'" in titles
    assert any(o["recurring"] for o in t["items"])
    assert len(svc.habits_list()) == 1
    notes = svc.notes_list()
    assert [nb["name"] for nb in notes["notebooks"]] == ["Personal"] and notes["notebooks"][0]["count"] == 1
    assert len(notes["stickies"]) == 2
    assert svc.notes_pages(notebook_id=notes["notebooks"][0]["id"])[0]["title"] == "Welcome"
    # Seeding doesn't create learner-visible activity.
    assert svc.conn.execute("SELECT COUNT(*) FROM activity").fetchone()[0] == 0


def test_create_service(tmp_path):
    clock = lambda: NOW
    svc = create_service(str(tmp_path / "data" / "todoit.db"), clock=clock)
    assert svc.settings_get(key="seeded") is True
    assert svc.settings_get(key="legacy_wiped") is not None
    assert len(svc.today()["items"]) == 3
    svc.conn.close()
    svc = create_service(str(tmp_path / "data" / "todoit.db"), clock=clock)
    assert len(svc.today()["items"]) == 3  # no re-seed
    svc.conn.close()


# ---------------------------------------------------------------- ai

def test_null_provider():
    p = NullProvider()
    assert isinstance(p, Provider)
    assert p.suggest("anything", {}) is None
