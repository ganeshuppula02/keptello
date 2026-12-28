"""Old info in your chats: you live in Bangalore now, and an old chat still has you in Pune.

An AI goes by what its own chat says, so a chat that has the old detail goes on using it. This finds those chats: you wrote the
old words there before the change, as something about you, and never the new ones after that. Few and sure: "Google Sheets" says
nothing about working at Google. extension/local.js has the same rules.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

MOST = 40  # changes looked at, newest first
LONG = 1500  # a longer message is a pasted text: for facts, what it mentions isn't about you
MONTH = re.compile(r"(?:may|march)", re.I)  # also ordinary words
PLACE = re.compile(r"(?:(?:user )?lives? in|living in|moved to|based in|(?:home |current )?(?:city|town)|home|location|address)", re.I)
YOURS = re.compile(r"(?:works? (?:at|for|as|in)|working (?:at|for|as)|employer|company|workplace|job(?: title)?|occupation|profession|role"
                   r"|(?:full |first |last |sur)?name|phone(?: number)?|mobile(?: number)?|e-?mail(?: address)?|stud(?:ies|ying) (?:at|in)|school|college|university)", re.I)
WORK = re.compile(r"(?:works? (?:at|for)|working (?:at|for)|employer|company|workplace)", re.I)
ME = ("i", "i'm", "i’m", "me", "my", "mine", "we", "our", "us", "main", "mai", "mera", "meri", "mere", "hum",
      "मैं", "मेरा", "मेरी", "मेरे", "हम", "हमारा", "हमारी")
AWAY = re.compile(r"(?:trips?|travel\w*|visit\w*|hotels?|flights?|trains?|holidays?|vacation|tours?|tourists?|history|essay|article|from)", re.I)
MARKS = "\u0300-\u036f\u0900-\u0903\u093a-\u094f"  # accents and Hindi vowel signs: \w leaves them out


def tidy(text: str) -> str:
    return " ".join(re.sub(r"(?<=\d),(?=\d)", "", unicodedata.normalize("NFC", text)).split())


def _in_word(ch: str) -> bool:
    return unicodedata.category(ch)[0] in "LMN"


def _find(text: str, words: str) -> re.Match[str] | None:
    """The first place in text (tidy) with these whole words: "Pune" is not in "Puneet", "$5" not in "$5.50"."""
    w = tidy(words)
    if not w:
        return None
    for m in re.finditer(re.escape(w), text, 0 if MONTH.fullmatch(w) else re.I):
        a, b = text[:m.start()], text[m.end():]
        if (_in_word(w[0]) and a and _in_word(a[-1])) or (_in_word(w[-1]) and b and _in_word(b[0])):
            continue
        if MONTH.fullmatch(w) and re.match(r"\s(?:I|i|we|you)\s", b):
            continue
        if (w[0].isdigit() and re.search(r"\d[.:]$", a)) or (w[-1].isdigit() and re.match(r"[.:]\d", b)):
            continue
        return m
    return None


def mentions(text: str, words: str) -> bool:
    return _find(tidy(text), words) is not None


def _word(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![^\W\d_{MARKS}])(?<![{MARKS}])(?:{pattern})(?![^\W\d_])(?![{MARKS}])", re.I)


_ME, _AWAY = _word("|".join(map(re.escape, ME))), _word(AWAY.pattern)
_IN = re.compile(r"(?:^|[\W\d_])(?:in|near|around|at)\s$", re.I)
_AT = re.compile(r"(?:^|[\W\d_])(?:at|for|with|join(?:ed|ing)?)\s$", re.I)
_MEIN = re.compile(rf"\s(?:me|mein|mai|में)(?![^\W\d_])(?![{MARKS}])", re.I)


def holds(c: dict[str, Any], text: str) -> bool:
    """Did you write the old value here as something about you? own: you named the words yourself, so any mention counts."""
    if not mentions(text, c["old"]):
        return False
    if c.get("own"):
        return True
    if len(text) > LONG:
        return False
    for s in re.split(r"[\n.!?।]+(?=\s|$)|\n", unicodedata.normalize("NFC", text)):
        x = tidy(s)
        m = _find(x, c["old"])
        if not m:
            continue
        rest = x[m.end():]
        if PLACE.fullmatch(c["what"]):
            if not _AWAY.search(x) and (_IN.search(x[:m.start()]) or _MEIN.match(rest)
                                        or (_ME.search(x) and re.search("live|living|home|address", x, re.I))):
                return True
        elif _ME.search(x) and not (len(rest) > 1 and rest[0] == " " and rest[1].isupper()):  # "my Google Maps list"
            if not WORK.fullmatch(c["what"]) or _AT.search(x[:m.start()]) or re.search("work|job|team|colleague|manager|compan|office|employ|boss", x, re.I):
                return True
    return False


def usable(old: str, new: str) -> bool:
    """Words that say something by themselves, and a new value that doesn't say the old one again."""
    n = sum(_in_word(c) for c in old)
    return ((n >= 3 or (n >= 2 and any(c == "%" or unicodedata.category(c) == "Sc" for c in old)))
            and len(old) <= 80 and len(old.split()) <= 6 and 0 < len(new) <= 120
            and "[REDACTED" not in old + new and not mentions(new, old))


def changes(st: Any) -> list[dict[str, Any]]:
    out = []
    for f in st.db.execute("SELECT * FROM facts WHERE status='superseded' AND superseded_by IS NOT NULL ORDER BY valid_to DESC LIMIT 200"):
        now, seen, corrected = f, set(), False
        while now and now["status"] == "superseded" and now["id"] not in seen:
            seen.add(now["id"])
            now = st.db.execute("SELECT * FROM facts WHERE id=?", (now["superseded_by"],)).fetchone()
            corrected = corrected or bool(now and str(now["note"] or "").startswith("corrected"))
        what = f["predicate"].replace("_", " ")
        mine = f["subject"] == "user" and (PLACE.fullmatch(what) or YOURS.fullmatch(what) or corrected)
        if now and now["status"] == "active" and mine and usable(f["value"], now["value"]):
            out.append({"old": f["value"], "new": now["value"], "at": f["valid_to"] or now["valid_from"], "what": what})
    return out


def _time(at: str) -> float:
    try:
        d = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def old_info(st: Any, given: list[dict[str, str]], conversation: str | None = None) -> list[dict[str, Any]]:
    """given: changes you told Keptello yourself. conversation: look in this chat only."""
    todo, done = [], set()
    for c in [{**g, "own": True} for g in given if usable(g["old"], g["new"])] + changes(st):
        key = (tidy(c["old"]).lower(), tidy(c["new"]).lower())
        if key not in done and len(todo) < MOST:
            done.add(key)
            todo.append(c)
    if not todo:
        return []
    chats: dict[str, list[Any]] = {}
    sql = ("SELECT conversation_id, source_app, occurred_at, content FROM episodes WHERE role='user' AND origin='user' AND source_app LIKE '%-web'"
           " AND source_app NOT IN ('keptello-web','browser-web','popup-web') AND conversation_id ")
    for r in st.db.execute(sql + "=?", (conversation,)) if conversation else st.db.execute(sql + "IS NOT NULL"):
        chats.setdefault(r["conversation_id"], []).append((_time(r["occurred_at"]), r))
    for said in chats.values():
        said.sort(key=lambda x: x[0])
    out = []
    for c in todo:
        hint = max(tidy(c["old"]).lower().split(), key=len) if tidy(c["old"]).isascii() and not re.search(r"\d", c["old"]) else ""
        found = []
        for cid, said in chats.items():
            first = next(((at, r) for at, r in said if (not hint or hint in r["content"].lower()) and holds(c, r["content"])), None)
            if not first or first[0] >= _time(c["at"]) or any(at >= first[0] and mentions(r["content"], c["new"]) for at, r in said):
                continue
            r = first[1]
            title = st.db.execute("SELECT title FROM conversations WHERE id=?", (cid,)).fetchone()
            found.append((first[0], {"app": r["source_app"], "chat": cid.removeprefix(f"{r['source_app']}:"), "title": title["title"] if title else None, "at": r["occurred_at"]}))
        if found or (c.get("own") and conversation is None):
            found.sort(key=lambda x: x[0], reverse=True)
            out.append({"old": c["old"], "new": c["new"], "at": c["at"], "own": bool(c.get("own")), "chats": [x for _, x in found[:30]], "more": max(0, len(found) - 30)})
    return out
