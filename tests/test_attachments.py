"""Attachments: documents, emails, folders, links and placeholders you are waiting on."""
import struct
from pathlib import Path

import pytest

from todoit.core import attach

EML = b"""From: "Dana Ruiz" <dana@example.com>
To: me@example.com
Subject: Q3 sales numbers
Date: Tue, 15 Dec 2026 09:30:00 -0500

Here you go.
"""


@pytest.fixture
def files(tmp_path):
    d = tmp_path / "src"
    d.mkdir()
    (d / "W-9 Acme.pdf").write_bytes(b"%PDF-1.4 test")
    (d / "Q3 numbers.eml").write_bytes(EML)
    (d / "Shared folder").mkdir()
    return d


def _quarterly(svc):
    return svc.task_create(title="Quarterly filing", date="2026-12-22",
                           rule={"freq": "monthly", "interval": 3, "bymonthday": [22]}, kind="filing")


def test_attach_file_copies_into_app_folder(svc, files, tmp_path):
    t = svc.task_create(title="Vendor setup", date="2026-12-20")
    a = svc.attachments_add(id=t["id"], path=str(files / "W-9 Acme.pdf"))
    assert a["kind"] == "file" and a["status"] == "received" and a["copied"]
    stored = Path(a["path"])
    assert stored.exists() and stored.parent == svc.files_dir / t["id"]
    (files / "W-9 Acme.pdf").unlink()  # original moved/deleted: our copy remains
    assert svc.attachments_list(id=t["id"])[0]["missing"] is False


def test_email_details_are_read(svc, files):
    t = svc.task_create(title="Sales tax", date="2026-12-20")
    a = svc.attachments_add(id=t["id"], path=str(files / "Q3 numbers.eml"))
    assert a["kind"] == "email" and a["name"] == "Q3 sales numbers"
    assert a["sender"] == "Dana Ruiz" and a["sent_at"].startswith("2026-12-15")


def test_folder_and_link_are_linked_not_copied(svc, files):
    t = svc.task_create(title="Audit", date="2026-12-20")
    f = svc.attachments_add(id=t["id"], path=str(files / "Shared folder"))
    assert f["kind"] == "folder" and not f["copied"] and f["status"] == "none"
    l = svc.attachments_add(id=t["id"], url="portal.example.gov/file")
    assert l["kind"] == "link" and l["path"] == "https://portal.example.gov/file"


def test_placeholder_then_fill(svc, files):
    t = svc.task_create(title="Vendor setup", date="2026-12-20")
    p = svc.attachments_add(id=t["id"], name="Signed W-9 from Acme")
    assert p["kind"] == "placeholder" and p["status"] == "needed" and p["path"] is None
    assert svc._tracker_row_for(t["id"])["docs_needed"] == 1
    f = svc.attachments_fill(att_id=p["id"], path=str(files / "W-9 Acme.pdf"))
    assert f["kind"] == "file" and f["status"] == "received" and f["name"] == "Signed W-9 from Acme"
    assert svc._tracker_row_for(t["id"])["docs_needed"] == 0


def test_per_repeat_and_shared(svc, files):
    t = _quarterly(svc)
    svc.attachments_add(id=t["id"], path=str(files / "W-9 Acme.pdf"), occ="2026-12-22")
    svc.attachments_add(id=t["id"], name="Filing instructions", shared=True, status="final")
    now = svc.attachments_list(id=t["id"], occ="2026-12-22")
    nxt = svc.attachments_list(id=t["id"], occ="2027-03-22")
    assert len(now) == 2 and [a["name"] for a in nxt] == ["Filing instructions"]
    assert nxt[0]["shared"] is True


def test_status_note_and_tracker_counts(svc, files):
    t = svc.task_create(title="Vendor setup", date="2026-12-20")
    a = svc.attachments_add(id=t["id"], path=str(files / "W-9 Acme.pdf"))
    svc.attachments_add(id=t["id"], name="Insurance cert")
    a = svc.attachments_update(att_id=a["id"], status="sent", note="Sent to AP on 12/15")
    assert a["status"] == "sent" and a["note"] == "Sent to AP on 12/15"
    row = [r for r in svc.tracker_list() if r["id"] == t["id"]][0]
    assert row["docs"] == 2 and row["docs_needed"] == 1
    with pytest.raises(ValueError):
        svc.attachments_update(att_id=a["id"], status="lost")


def test_delete_removes_only_our_copy(svc, files):
    t = svc.task_create(title="Vendor setup", date="2026-12-20")
    a = svc.attachments_add(id=t["id"], path=str(files / "W-9 Acme.pdf"))
    svc.attachments_delete(att_id=a["id"])
    assert not Path(a["path"]).exists() and (files / "W-9 Acme.pdf").exists()
    assert svc.attachments_list(id=t["id"]) == []


def test_all_documents_view(svc, files):
    t = svc.task_create(title="Vendor setup", date="2026-12-20", area="work")
    svc.attachments_add(id=t["id"], path=str(files / "Q3 numbers.eml"))
    svc.attachments_add(id=t["id"], name="Insurance cert")
    allr = svc.dispatch("attachments.all", {})
    assert allr[0]["status"] == "needed" and allr[0]["task"] == "Vendor setup"
    assert [a["kind"] for a in svc.attachments_all(kind="email")] == ["email"]
    assert len(svc.attachments_all(q="dana")) == 1
    assert svc.attachments_all(area="personal") == []


def test_missing_file_rejected(svc):
    t = svc.task_create(title="X", date="2026-12-20")
    with pytest.raises(ValueError):
        svc.attachments_add(id=t["id"], path="C:/nope/nothing.pdf")
    with pytest.raises(ValueError):
        svc.attachments_add(id=t["id"])


def test_outlook_drag_descriptor():
    def desc(name):
        d = bytearray(592)
        enc = name.encode("utf-16-le")
        d[72:72 + len(enc)] = enc
        return bytes(d)
    data = struct.pack("<I", 2) + desc("Re: Q3 numbers.msg") + desc("Invoice.msg")
    assert attach.parse_file_group_descriptor(data) == ["Re: Q3 numbers.msg", "Invoice.msg"]
    assert attach.safe_name('Re: Q3 "numbers"?.msg') == "Re_ Q3 _numbers__.msg"


def test_network_folder_link_kept_even_when_offline(svc):
    t = svc.task_create(title="Audit", date="2026-12-20")
    a = svc.attachments_add(id=t["id"], path=r"\\fileserver\Finance\Audit 2026", copy=False, shared=True)
    assert a["kind"] == "folder" and a["path"] == r"\\fileserver\Finance\Audit 2026" and not a["missing"]
    assert a["name"] == "Audit 2026"
    with pytest.raises(ValueError, match="network"):
        svc.attachments_add(id=t["id"], path=r"\\fileserver\Finance\report.pdf")  # copying needs the file
