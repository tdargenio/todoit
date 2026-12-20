"""Work access codes unlock everything; nothing else does."""
from datetime import datetime

import pytest

from todoit.core import licensing

GOOD = "9T3U-TR2A-TRHZ"


def store():
    d = {}
    return d, d.get, d.__setitem__


@pytest.mark.parametrize("packaged,frozen", [(True, True), (False, True), (False, False)])
def test_valid_code_unlocks_everywhere(packaged, frozen):
    d, get, set_ = store()
    d["first_run"] = "2020-01-01T00:00:00"  # trial long over
    d[licensing.ACCESS_CODE_KEY] = licensing.normalize_code(GOOD)
    st = licensing.status(get, set_, datetime(2026, 12, 17), packaged=packaged, frozen=frozen,
                          store_query=lambda: {"is_active": False})
    assert st["state"] == "active" and st["via"] == "code"


def test_code_typing_is_forgiving():
    assert licensing.code_valid(GOOD.lower())
    assert licensing.code_valid(GOOD.replace("-", " "))


@pytest.mark.parametrize("bad", ["", None, "AAAA-BBBB-CCCC", GOOD[:-1], GOOD + "X", "1", True])
def test_bad_or_tampered_code_never_unlocks(bad):
    d, get, set_ = store()
    d["first_run"] = "2020-01-01T00:00:00"
    d[licensing.ACCESS_CODE_KEY] = bad
    st = licensing.status(get, set_, datetime(2026, 12, 17), packaged=False, frozen=True)
    assert st["state"] == "expired" and "via" not in st


def test_redeem_through_service(svc):
    with pytest.raises(ValueError):
        svc.dispatch("license.redeem", {"code": "WRONG-CODE-0000"})
    assert svc.settings_get(licensing.ACCESS_CODE_KEY) is None
    st = svc.dispatch("license.redeem", {"code": GOOD.lower()})
    assert st["state"] == "active" and st["via"] == "code"
    assert svc.license_status()["via"] == "code"


def test_code_not_stored_in_plain_text_in_the_app():
    import pathlib
    src = pathlib.Path(licensing.__file__).read_text(encoding="utf-8")
    assert licensing.normalize_code(GOOD) not in src.replace("-", "")


def test_the_simple_code_free_unlocks_too():
    assert licensing.code_valid("FREE")
    assert licensing.code_valid(" free ")
    assert not licensing.code_valid("FREEE")
