"""The Mac app's Python side (todoit/machost.py) and the Mac-only rules in licensing / m365."""
import json
import sys
import time

from todoit import m365, machost
from todoit.core import licensing
from todoit.mailhub import MailHub


def _core(svc, tmp_path):
    mail = MailHub(svc, m365.FakeM365(tmp_path), machost.push, tmp_path / "dropped")
    return machost.Core(service=svc, mail=mail)


def test_calls_answer_like_the_windows_bridge(svc, tmp_path):
    core = _core(svc, tmp_path)
    ok = machost.handle(core, {"id": 1, "method": "task.create", "payload": {"title": "Pay rent", "date": "2026-12-20"}})
    assert ok["ok"] and ok["data"]["title"] == "Pay rent"
    bad = machost.handle(core, {"id": 2, "method": "no.such.method", "payload": {}})
    assert bad["ok"] is False and bad["error"]
    assert machost.handle(core, {"method": "m365.status"})["data"]["signed_in"] is False


def test_ticks_start_after_ready_and_events_drain(svc, tmp_path):
    machost.drain()
    core = _core(svc, tmp_path)
    core.next_mail = time.monotonic() + 999
    core.timers()
    assert json.loads(machost.drain()) == []  # nothing before the page says it's ready
    assert machost.handle(core, {"method": "__ready"})["data"] is True
    machost.push({"type": "toast", "text": "hi"})
    core.timers()
    items = json.loads(machost.drain())
    assert {"event": {"type": "toast", "text": "hi"}} in items


def test_mac_store_uses_apple_status_and_no_access_codes(svc, tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("TODOIT_MAS", "1")
    assert licensing.is_packaged() and licensing.is_mac_store()
    assert licensing.code_valid("9T3U-TR2A-TRHZ") is False   # Apple: unlock only through in-app purchase
    first = svc.license_status()   # the free week is Apple's offer: nothing counts down here
    assert (first["state"], first.get("offer")) == ("expired", True)
    core = _core(svc, tmp_path)
    assert core.call("license.apple", {"active": True})["state"] == "active"
    assert core.call("license.apple", {"active": False}).get("offer") is True


def test_windows_still_accepts_the_access_code(monkeypatch):
    monkeypatch.delenv("TODOIT_MAS", raising=False)
    assert licensing.code_valid("9T3U-TR2A-TRHZ")


def test_mac_keeps_the_microsoft_sign_in_in_the_keychain(monkeypatch):
    store = {}

    class FakeMac:
        @staticmethod
        def keychain_set(k, v):
            if v:
                store[k] = bytes(v)
            else:
                store.pop(k, None)

        @staticmethod
        def keychain_get(k):
            return store.get(k)

    monkeypatch.setitem(sys.modules, "_todoit_mac", FakeMac)
    raw = b'{"AccessToken": {}}'
    on_disk = m365._protect(raw)
    assert on_disk == m365.KEYCHAIN_MARK and raw not in on_disk
    assert m365._unprotect(on_disk) == raw
