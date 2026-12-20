"""Brain inbox: one capture holding several things."""
from todoit.core import nlp


def test_comma_list_of_tasks_splits():
    s = nlp.split_items("Grocery shopping, brush teeth, clean apartment")
    assert s == {"pieces": ["Grocery shopping", "brush teeth", "clean apartment"], "split": True}


def test_shopping_list_can_split_but_stays_whole_by_default():
    s = nlp.split_items("milk, eggs, bread")
    assert s["pieces"] == ["milk", "eggs", "bread"] and s["split"] is False


def test_comma_inside_a_date_is_not_a_separator():
    assert nlp.split_items("pay rent Dec 18, 2026")["pieces"] == ["pay rent Dec 18, 2026"]


def test_pasted_lines_always_split_and_lose_bullets():
    s = nlp.split_items("- call mom\n- milk\n\n• renew passport")
    assert s == {"pieces": ["call mom", "milk", "renew passport"], "split": True}


def test_and_before_the_last_item():
    assert nlp.split_items("call mom, pay rent, and book dentist")["pieces"] == ["call mom", "pay rent", "book dentist"]
    assert nlp.split_items("call mom, brush teeth and clean apartment")["pieces"] == ["call mom", "brush teeth", "clean apartment"]
    assert nlp.split_items("buy bread, salt and pepper")["pieces"] == ["buy bread", "salt and pepper"]


def test_single_thing_is_untouched():
    assert nlp.split_items("renew passport") == {"pieces": ["renew passport"], "split": False}


def test_inbox_add_splits_by_default_and_each_piece_is_parsed(svc):
    r = svc.inbox_add(text="grocery shopping, call sam friday, clean apartment")
    assert r["count"] == 3
    titles = [e["title"] for e in svc.dispatch("inbox.list", {})]
    assert sorted(titles) == ["Call sam", "Clean apartment", "Grocery shopping"]


def test_inbox_add_respects_keep_as_one(svc):
    r = svc.inbox_add(text="grocery shopping, brush teeth", split=False)
    assert "count" not in r and r["title"].lower().startswith("grocery shopping, brush teeth")


def test_inbox_add_can_force_a_split(svc):
    assert svc.inbox_add(text="milk, eggs, bread", split=True)["count"] == 3


def test_split_preview_titles(svc):
    p = svc.dispatch("inbox.split", {"text": "grocery shopping, brush teeth"})
    assert p == {"split": True, "pieces": ["Grocery shopping", "Brush teeth"]}
