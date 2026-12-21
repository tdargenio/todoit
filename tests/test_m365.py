"""Microsoft 365: attached emails follow their thread. No real account or network is used."""
import json
from pathlib import Path

import pytest

from todoit import m365
from todoit.core import attach
from todoit.mailhub import MailHub, run

EML = b"""From: "Dana Ruiz" <dana@corp.test>
Subject: Q4 numbers
Message-ID: <q4@corp.test>
Date: Mon, 14 Dec 2026 09:12:00 +0000

Attached are the Q4 numbers.
"""


@pytest.fixture
def eml(tmp_path):
    p = tmp_path / "q4.eml"
    p.write_bytes(EML)
    return p


@pytest.fixture
def hub(svc, tmp_path):
    events = []
    h = MailHub(svc, m365.FakeM365(tmp_path / "data"), events.append, tmp_path / "data" / "dropped")
    h.events = events
    return h


def sync(h):
    return h.apply_sync(run(h.net_sync, h.to_sync()))


def test_message_id_is_read_from_eml(eml):
    assert attach.email_info(eml)["message_id"] == "<q4@corp.test>"


def test_attached_email_finds_its_thread_after_sign_in(svc, hub, eml):
    t = svc.task_create(title="Q4 close", date="2026-12-30")
    a = svc.attachments_add(id=t["id"], path=str(eml))
    assert a["msg_id"] == "<q4@corp.test>" and a["thread"] == []
    assert hub.to_sync()
    sync(hub)  # not signed in yet: nothing happens, nothing breaks
    assert svc.attachments_list(id=t["id"])[0]["thread"] == []
    hub.net_sign_in(None)
    evs = sync(hub)
    got = svc.attachments_list(id=t["id"])[0]
    assert got["conv_id"] == "c1" and [m["from"] for m in got["thread"]] == ["Dana Ruiz", "Sam Lee"]
    assert got["thread_new"] == 0  # what was already there isn't news
    assert not any(e["type"] == "toast" for e in evs)


def test_new_reply_is_flagged_notified_and_cleared(svc, hub, eml):
    t = svc.task_create(title="Q4 close", date="2026-12-30")
    a = svc.attachments_add(id=t["id"], path=str(eml))
    hub.net_sign_in(None)
    sync(hub)
    hub.m.reply("c1", "Dana Ruiz", "Updated numbers attached.")
    evs = sync(hub)
    assert any(e["type"] == "toast" and "Dana Ruiz" in e["text"] for e in evs)
    got = svc.attachments_list(id=t["id"])[0]
    assert got["thread_new"] == 1 and got["thread"][-1]["preview"] == "Updated numbers attached."
    row = next(r for r in svc.tracker_list() if r["id"] == t["id"])
    assert row["mail_new"] == 1
    assert any("New reply from Dana Ruiz" in n["text"] for n in svc.notifications_list())
    assert svc.attachments_seen(att_id=a["id"])["thread_new"] == 0
    assert next(r for r in svc.tracker_list() if r["id"] == t["id"])["mail_new"] == 0
    assert sync(hub) == [{"type": "changed"}]  # nothing new the second time


def test_attach_straight_from_the_mailbox(svc, hub):
    t = svc.task_create(title="Vendor renewal", date="2026-12-30")
    hub.net_sign_in(None)
    found = run(hub.net_search, "renewal")["data"]
    assert [m["subject"] for m in found] == ["Vendor renewal paperwork"]
    msg = found[0]
    a, evs = hub.apply_attach(run(hub.net_fetch, msg), {"id": t["id"]}, msg)
    assert a["kind"] == "email" and a["conv_id"] == "c2" and Path(a["path"]).exists()
    hub.apply_sync(run(hub.net_sync, hub.to_sync(a["id"])))
    assert len(svc.attachments_list(id=t["id"])[0]["thread"]) == 1


def test_expired_sign_in_disconnects_quietly(svc, hub, eml):
    t = svc.task_create(title="Q4 close", date="2026-12-30")
    svc.attachments_add(id=t["id"], path=str(eml))
    evs = hub.apply_sync({"ok": False, "error": "Your Microsoft 365 sign-in expired.", "signed_out": True}, quiet=False)
    assert evs[0] == {"type": "m365", **hub.status()} and not hub.status()["signed_in"]
    assert any(e["type"] == "toast" for e in evs)


def test_email_from_someone_elses_mailbox_is_left_alone(svc, hub, tmp_path):
    p = tmp_path / "other.eml"
    p.write_bytes(EML.replace(b"<q4@corp.test>", b"<nope@else.test>"))
    t = svc.task_create(title="X", date="2026-12-30")
    svc.attachments_add(id=t["id"], path=str(p))
    hub.net_sign_in(None)
    sync(hub)
    assert svc.attachments_list(id=t["id"])[0]["thread"] == []


# ---------------------------------------------------------------- the real Graph client, against a fake Microsoft
class FakeResp:
    def __init__(self, code, body):
        self.status_code, self._body = code, body
        self.content = json.dumps(body).encode() if not isinstance(body, bytes) else body

    def json(self):
        return self._body


class FakeSession:
    def __init__(self):
        self.calls = []
        self.fail401 = False

    def get(self, url, params=None, timeout=None, headers=None):
        self.calls.append((url, params, headers))
        if self.fail401:
            return FakeResp(401, {})
        if url.endswith("/me"):
            return FakeResp(200, {"mail": "me@corp.test"})
        f = (params or {}).get("$filter", "")
        if "internetMessageId" in f:
            return FakeResp(200, {"value": [{"id": "AAA", "conversationId": "CONV"}]})
        if "conversationId" in f:
            return FakeResp(200, {"value": [
                {"id": "2", "subject": "RE: x", "from": {"emailAddress": {"name": "Me", "address": "ME@corp.test"}},
                 "receivedDateTime": "2026-12-16T18:00:00Z", "bodyPreview": "thanks"},
                {"id": "1", "subject": "x", "from": {"emailAddress": {"name": "Dana", "address": "d@corp.test"}},
                 "receivedDateTime": "2026-12-15T18:00:00Z", "bodyPreview": "hi"},
                {"id": "3", "isDraft": True, "receivedDateTime": "2026-12-17T18:00:00Z"}]})
        return FakeResp(200, {"value": []})


class FakeMsal:
    def __init__(self):
        self.ok = True

    def get_accounts(self):
        return [{"username": "me@corp.test"}]

    def acquire_token_silent(self, scopes, account=None):
        return {"access_token": "TOKEN"} if self.ok else None

    def acquire_token_interactive(self, scopes, parent_window_handle=None, prompt=None):
        return {"access_token": "TOKEN", "id_token_claims": {"preferred_username": "me@corp.test", "name": "Me"}}

    def remove_account(self, a):
        pass


@pytest.fixture
def real(tmp_path):
    fm = FakeMsal()
    c = m365.M365(tmp_path, cid="client-id", session=FakeSession(), app_factory=lambda: fm)
    c.fm = fm
    return c


def test_not_configured_means_not_offered(tmp_path):
    c = m365.M365(tmp_path, cid="")
    assert c.status() == {"configured": False, "signed_in": False, "account": None, "name": None, "can_send": False,
                          "can_cal": False, "personal": False}
    with pytest.raises(RuntimeError):
        c.sign_in()


def test_sign_in_thread_and_quoting(real):
    real.cache_path.write_bytes(b"x")  # what MSAL writes after a real sign-in
    assert real.sign_in(123)["account"] == "me@corp.test"
    out = real.sync([{"att_id": "a1", "msg_id": "<it's@corp.test>", "conv_id": None}])
    att, conv, msgs = out[0]
    assert conv == "CONV" and [m["id"] for m in msgs] == ["1", "2"]  # oldest first, drafts dropped
    assert msgs[1]["sent"] is True and msgs[0]["sent"] is False
    filt = next(p["$filter"] for u, p, h in real._session.calls if p and "internetMessageId" in p.get("$filter", ""))
    assert filt == "internetMessageId eq '<it''s@corp.test>'"  # quote escaped
    assert all(h["Authorization"] == "Bearer TOKEN" for u, p, h in real._session.calls)


def test_expired_token_raises_not_signed_in(real):
    real.cache_path.write_bytes(b"x")
    real.sign_in(1)
    real.fm.ok = False
    with pytest.raises(m365.NotSignedIn):
        real.thread("CONV")
    real.fm.ok = True
    real._session.fail401 = True
    with pytest.raises(m365.NotSignedIn):
        real.thread("CONV")


def test_sign_out_forgets_everything(real):
    real.cache_path.write_bytes(b"x")
    real.sign_in(1)
    assert real.sign_out()["signed_in"] is False
    assert not real.cache_path.exists() and not real.info_path.exists()


def test_sign_in_cache_is_encrypted_on_disk():
    secret = b'{"AccessToken": {"secret": "abc"}}'
    sealed = m365._protect(secret)
    assert secret not in sealed and m365._unprotect(sealed) == secret


def test_failed_windows_picker_falls_back_to_the_browser(tmp_path):
    made = []

    class Broken(FakeMsal):
        def acquire_token_interactive(self, scopes, parent_window_handle=None, prompt=None):
            return {"error": "broker_error", "error_description": "(pii). Status: Response_Status.Status_ApiContractViolation"}

    def factory():
        made.append(len(made))
        return Broken() if len(made) == 1 else FakeMsal()

    c = m365.M365(tmp_path, cid="client-id", session=FakeSession(), app_factory=factory)
    c.cache_path.write_bytes(b"x")
    assert c.sign_in(1)["account"] == "me@corp.test" and len(made) == 2


# ---------------------------------------------------------------- daily digest email (optional)
def test_digest_lists_past_due_and_due_soon(svc):
    from todoit.core import digest
    svc.task_create(title="Late filing", date="2026-12-01", kind="firm")
    svc.task_create(title="Due Friday", date="2026-12-18")
    svc.task_create(title="Next Tuesday", date="2026-12-22")
    svc.task_create(title="Far away", date="2027-03-01")
    d = digest.build(svc)
    assert [r["title"] for r in d["past_due"]] == ["Late filing"]
    assert [r["title"] for r in d["due_soon"]] == ["Due Friday", "Next Tuesday"]
    assert digest.subject(d) == "ToDo It · 1 past due, 2 due this week"
    assert "Late filing" in digest.html(d) and "15 days late" in digest.html(d)


def test_digest_is_off_by_default_then_sends_once_a_day(svc, hub):
    from datetime import datetime
    svc.task_create(title="Due Friday", date="2026-12-18")
    hub.net_sign_in(None)
    now = datetime(2026, 12, 16, 9, 30)
    assert hub.digest_due(now) is None  # off until switched on
    svc.settings_set(key="digest_email", value=True)
    d = hub.digest_due(now)
    res = run(hub.net_digest, d)
    assert res["needs_permission"]  # connected without the send permission yet
    hub.apply_digest(res)
    svc.settings_set(key="digest_last", value=None)
    hub.net_sign_in(None, True)  # "Allow" in Settings
    hub.apply_digest(run(hub.net_digest, hub.digest_due(now)))
    assert hub.m.sent[0]["subject"].startswith("ToDo It · ")
    assert hub.digest_due(now) is None  # once a day
    assert hub.digest_due(datetime(2026, 12, 17, 6, 0)) is None  # not before 7 am
    assert hub.digest_due(datetime(2026, 12, 17, 7, 5)) is not None
