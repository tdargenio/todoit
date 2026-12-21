"""Does a quick note belong to something already on the tracker?

"compliance rpt: get Dana's sign-off" -> "Monthly compliance report", with "Get Dana's sign-off" as a step.
Runs on this PC only. Words that are rare across your own task titles count more than common ones
("compliance" says more than "report"), small typos and shorthand still match.
"""
from __future__ import annotations

import math
import re
from difflib import SequenceMatcher
from functools import lru_cache

STOP = {"a", "an", "the", "and", "or", "of", "for", "to", "on", "in", "at", "by", "with", "from", "re",
        "about", "my", "our", "is", "be", "it", "this", "that", "need", "needs", "do", "i", "we", "me",
        "please", "pls", "also", "still", "next", "new", "s"}
# common in titles: a match on these alone is never enough
GENERIC = {"report", "reports", "task", "review", "meeting", "call", "email", "update", "file", "filing",
           "monthly", "weekly", "quarterly", "annual", "yearly", "daily", "project", "work", "check", "send",
           "get", "make", "follow", "up", "list", "notes", "plan", "prep", "draft", "final", "doc", "docs"}
# how often it happens: people leave it out when they jot a note, so it only counts when it's there
CADENCE = {"monthly", "weekly", "quarterly", "annual", "yearly", "daily", "biweekly", "semi-annual"}
ABBR = {"rpt": "report", "qtrly": "quarterly", "qtr": "quarterly", "mthly": "monthly", "mo": "monthly",
        "yr": "yearly", "yrly": "yearly", "wk": "weekly", "wkly": "weekly", "mtg": "meeting", "recon": "reconcile",
        "acct": "account", "accts": "accounts", "fin": "financial", "approv": "approval", "eoy": "year-end",
        "ye": "year-end", "eom": "month-end", "me": "month-end"}
CONNECT = r"(?:for|on|re|about|regarding|in|to|of|the|-|–|—|:|,|\.)"

AUTO = 0.84       # link without asking
SUGGEST = 0.5     # ask


@lru_cache(4096)
def words(s: str) -> tuple[str, ...]:
    s = s.lower().replace("’", "'").replace("year end", "year-end").replace("month end", "month-end")
    out = []
    for w in re.findall(r"[a-z0-9][a-z0-9\-']*", s):
        w = w.strip("-'")
        if w.endswith("'s"):
            w = w[:-2]
        w = ABBR.get(w, w)
        if w and w not in STOP:
            out.append(w)
    return tuple(out)


@lru_cache(65536)
def _same(a: str, b: str) -> float:
    """How well two words match: 1 exact, less for plurals, typos and shorthand."""
    if a == b:
        return 1.0
    if len(a) >= 4 and len(b) >= 4:
        n = len(_prefix(a, b))
        if n >= 5 and n >= 0.7 * min(len(a), len(b)):
            return 0.92
        if 2 * min(len(a), len(b)) >= 0.84 * (len(a) + len(b)) and SequenceMatcher(None, a, b).ratio() >= 0.84:
            return 0.85
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    if 3 <= len(short) <= 5 and short[0] == long_[0] and _subseq(short, long_):
        return 0.75
    return 0.0


def _prefix(a: str, b: str) -> str:
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return a[:i]


def _subseq(s: str, t: str) -> bool:
    it = iter(t)
    return all(c in it for c in s)


def match(text: str, candidates: list[tuple[str, str]]) -> list[dict]:
    """Rank tracker items for a note. candidates: (id, title). Best first, only real matches."""
    tw = words(text)
    if not tw or not candidates:
        return []
    titles = [(cid, title, sorted(set(words(title)))) for cid, title in candidates]
    n = len(titles)
    df: dict[str, int] = {}
    for _cid, _t, ws in titles:
        for w in ws:
            df[w] = df.get(w, 0) + 1

    def weight(w: str) -> float:
        idf = math.log(1 + n / df.get(w, 1)) if n > 1 else 1.0
        return idf * (0.3 if w in GENERIC or w.isdigit() else 1.0)

    out = []
    for cid, title, ws in titles:
        if not ws:
            continue
        total = got = 0.0
        specific = 0
        for w in ws:
            wt = weight(w)
            total += wt
            best = max((_same(w, x) for x in tw), default=0.0)
            if not best and w in CADENCE:
                total -= wt  # "compliance report" still means "Monthly compliance report"
                continue
            if best:
                got += wt * best
                if w not in GENERIC and not w.isdigit():
                    specific += 1
        if not got or not specific or total <= 0:
            continue
        score = got / total
        if len(ws) == 1 and score < 1:
            continue
        out.append({"id": cid, "title": title, "score": round(score, 3), "specific": specific})
    out.sort(key=lambda m: -m["score"])
    return out


def verdict(ranked: list[dict]) -> str | None:
    """'auto' when it's clearly one task, 'ask' when it's probably one, else None."""
    if not ranked:
        return None
    top = ranked[0]
    second = ranked[1]["score"] if len(ranked) > 1 else 0.0
    if top["score"] >= AUTO and top["score"] - second >= 0.25 and top["specific"] >= 1:
        return "auto"
    if top["score"] >= SUGGEST:
        return "ask"
    return None


def step_text(note: str, title: str) -> str:
    """What's left of the note once the task's name is taken out: the step itself."""
    s = re.sub(r"\b(year|month) end\b", r"\1-end", note.strip(), flags=re.I)
    tw = set(words(title))
    toks = re.findall(r"\S+", s)

    def hit(tok: str) -> bool:
        ws = words(tok)
        return bool(ws) and all(max((_same(w, t) for t in tw), default=0) for w in ws)

    # drop the run of words that names the task (at the start or the end), plus joining words around it
    flags = [hit(t) for t in toks]
    if any(flags):
        i0 = flags.index(True)
        i1 = len(flags) - 1 - flags[::-1].index(True)
        span_ok = all(flags[i] or not words(toks[i]) or toks[i].lower().strip(":,-") in STOP
                      for i in range(i0, i1 + 1))
        if span_ok:
            rest = toks[:i0] + toks[i1 + 1:]
            r = " ".join(rest)
            r = re.sub(r"^\s*(?:i\s+)?(?:need to|needs to|have to|has to|gotta|must|should|remember to|to-?do:?)\s+", "", r, flags=re.I)
            r = re.sub(rf"^\s*{CONNECT}+\s*", "", r, flags=re.I)
            r = re.sub(rf"(\s+{CONNECT})+\s*$", "", r, flags=re.I).strip(" :-–—,.")
            rw = words(r)
            if len(rw) >= 2 or (rw and rw[0] not in GENERIC and len(rw[0]) >= 4):
                return r[0].upper() + r[1:]
    s = note.strip()
    return s[0].upper() + s[1:] if s else s
