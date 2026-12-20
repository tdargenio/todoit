import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from todoit.core import db  # noqa: E402
from todoit.core.scheduler import Scheduler  # noqa: E402
from todoit.core.service import Service  # noqa: E402


class FakeClock:
    """Callable clock. Never depends on the real date."""

    def __init__(self, start: datetime):
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def set(self, dt: datetime) -> None:
        self.now = dt

    def advance(self, **kw) -> datetime:
        self.now = self.now + timedelta(**kw)
        return self.now


# Wednesday, 2026-12-16, 09:30 local
START = datetime(2026, 12, 16, 9, 30)


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("TODOIT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("TODOIT_LICENSE_MOCK", raising=False)


@pytest.fixture
def clock():
    return FakeClock(START)


@pytest.fixture
def conn(tmp_path):
    c = db.open_db(tmp_path / "test.db")
    yield c
    c.close()


@pytest.fixture
def svc(conn, clock):
    return Service(conn, clock)


@pytest.fixture
def sched(svc):
    return Scheduler(svc)
