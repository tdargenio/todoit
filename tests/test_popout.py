"""Which calls count as an edit, so other windows are told (todoit/popout.py)."""
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")
from todoit.popout import edited  # noqa: E402

OK, BAD = '{"ok": true, "data": 1}', '{"ok": false, "error": "x"}'


@pytest.mark.parametrize("m", ["task.update", "task.complete", "tracker.set_status", "comments.add", "task.step", "settings.set"])
def test_edits(m):
    assert edited(m, OK)
    assert not edited(m, BAD)


@pytest.mark.parametrize("m", ["task.get", "today", "tracker.list", "comments.list", "settings.get", "app.info",
                               "window.pop", "phone.sync", "license.status", "pop.pin", "insights"])
def test_not_edits(m):
    assert not edited(m, OK)
