"""Where ToDo It keeps its data.

``data_dir()`` is ``%LOCALAPPDATA%\\ToDoIt``. Under MSIX, Windows redirects that
folder into the package's private LocalCache automatically. Tests (and power
users) can override it with the ``TODOIT_DATA_DIR`` environment variable.
"""
from __future__ import annotations

import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Iterable

from . import db

APP_DIR_NAME = "ToDoIt"
DB_FILE_NAME = "todoit.db"
LEGACY_PATTERN = "dynamic_todo*.db"
LEGACY_SUFFIXES = ("", "-wal", "-shm", "-journal")
LEGACY_SETTING = "legacy_wiped"


def data_dir() -> Path:
    override = os.environ.get("TODOIT_DATA_DIR")
    if override:
        path = Path(override)
    elif sys.platform == "darwin":  # the Mac app: inside its App Store sandbox container
        path = Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    else:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        path = Path(base) / APP_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return data_dir() / DB_FILE_NAME


def _legacy_search_dirs() -> list[Path]:
    """Folders where the old app (v23 and earlier) kept dynamic_todo*.db.

    * data_dir's parent (``%LOCALAPPDATA%``, or the package's LocalCache\\Local
      when redirected by MSIX)
    * the package's ``LocalState`` folder (three levels up from data_dir when
      running inside a package: <pkg>\\LocalCache\\Local\\ToDoIt)
    * the current working directory (the old fallback location)
    """
    d = data_dir()
    dirs = [d, d.parent]
    try:
        pkg_root = d.parent.parent.parent
        if d.parent.parent.name.lower() == "localcache":
            dirs.append(pkg_root / "LocalState")
    except IndexError:  # pragma: no cover - very short paths
        pass
    dirs.append(Path.cwd())
    seen: list[Path] = []
    for p in dirs:
        if p not in seen:
            seen.append(p)
    return seen


def legacy_db_files(search_dirs: Iterable[Path] | None = None) -> list[Path]:
    dirs = list(search_dirs) if search_dirs is not None else _legacy_search_dirs()
    found: list[Path] = []
    for folder in dirs:
        folder = Path(folder)
        if not folder.is_dir():
            continue
        try:
            for base in folder.glob(LEGACY_PATTERN):
                for suffix in LEGACY_SUFFIXES:
                    f = base.with_name(base.name + suffix)
                    if f.is_file() and f not in found:
                        found.append(f)
        except OSError:
            continue
    return found


def wipe_legacy(conn: sqlite3.Connection, search_dirs: Iterable[Path] | None = None) -> list[str]:
    """Delete the old dynamic_todo*.db files once; record it in settings.

    Returns the list of deleted paths ([] if already done or nothing found).
    Never raises for file-system errors.
    """
    if db.get_setting(conn, LEGACY_SETTING):
        return []
    deleted: list[str] = []
    failed: list[str] = []
    for f in legacy_db_files(search_dirs):
        try:
            f.unlink()
            deleted.append(str(f))
        except OSError:
            failed.append(str(f))
    db.set_setting(
        conn,
        LEGACY_SETTING,
        {"at": datetime.now().isoformat(timespec="seconds"), "deleted": deleted, "failed": failed},
    )
    return deleted
