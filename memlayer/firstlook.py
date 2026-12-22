"""A first look at someone's chats, without any AI: what they seem to have said about themselves.

Used by the "Start here" page right after an import, when no AI app has read the messages yet. Plain
patterns over the user's own words find statements like "I live in Pune". They are only guesses: nothing is
saved, and no AI app sees them, until the user says yes. The patterns prefer missing something to
guessing wrong, and work for English only.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Iterable

MAX_LEN = 1500  # longer messages are mostly pasted text, which is about something else

# "Act as...", stories and drafts: the "I" in them isn't the user.
_FICTION = re.compile(
    r"\b(act as|pretend|imagine|role-?play|hypothetical|suppose|story|poem|lyrics|script|dialogue|character|novel|essay|"
    r"cover letter|speech|template|translate|rewrite|rephrase|paraphrase|proofread|summari[sz]e|correct (?:this|my|the)|"
    r"grammar|dear|sincerely|regards|on behalf|write (?:a|an|me|this|the)|draft|email to|reply to|respond to|for example|e\.g\.|sample|sentence|"
    r"fix (?:this|the) (?:text|english)|quote)\b", re.I)
_CODE = re.compile(r"```.*?(?:```|\Z)|`[^`\n]*`|\"[^\"\n]*\"|“[^”\n]*”|^\s*>.*$", re.S | re.M)

# A name: capitalised words, as in "New Delhi" or "Farah Siddiqui". Case matters, so an all-lowercase text gives none.
_NAME = r"[A-Z][\w'&+#-]*(?:[ .-](?:(?:of|de|la|the|and|&) )?[A-Z0-9][\w&+#-]*){0,3}"
_ROLE = (r"(?:(?:senior|junior|lead|staff|principal|freelance|full[- ]?stack|front[- ]?end|back[- ]?end|software|web|mobile|data|"
         r"machine learning|ml|ai|devops|ux|ui|product|project|graphic|game|civil|mechanical|electrical|marketing|sales|high school|"
         r"primary school|college|university|graduate|phd|medical|law|registered|small business|stay-at-home|retired|self-employed|"
         r"computer science|english|math|science|history|real estate|account|hr|qa|security|cloud|backend|frontend|financial|"
         r"business|research|content|technical|video|professional|part-time|full-time) )*"
         r"(?:engineer|developer|programmer|designer|student|teacher|professor|doctor|nurse|manager|founder|freelancer|analyst|"
         r"writer|lawyer|consultant|researcher|scientist|architect|accountant|photographer|artist|musician|chef|pharmacist|"
         r"therapist|psychologist|librarian|journalist|editor|electrician|mechanic|pilot|entrepreneur|marketer|recruiter|"
         r"administrator|technician|dentist|veterinarian|paramedic|farmer|mom|dad|parent)")
_KIN = r"wife|husband|partner|son|daughter|mother|mom|father|dad|brother|sister|dog|cat|boss|manager"
_I = r"\bI(?:'m| am|’m)"
_NOW = r"(?: (?:currently|now|also|actually|mostly|usually|really|still|just|recently))?"
_END = r"(?=\s*(?:[.,;!)\n]|$|\b(?:and|but|so|because|with|for|since|as|where|which|who|in|on|at|from|right now|now|these days|currently)\b))"

# (relation, pattern, a new value replaces the old one). {name} parts match with case, the rest without.
_P: list[tuple[str, re.Pattern[str], bool]] = [(rel, re.compile(p), ex) for rel, p, ex in [
    ("name", rf"\b[Mm]y name(?:'s|’s| is) (?P<v>{_NAME})", True),
    ("lives in", rf"\bI{_NOW} live in (?P<v>{_NAME})", True),
    ("lives in", rf"{_I}{_NOW} (?:based|living) in (?P<v>{_NAME})", True),
    ("lives in", rf"\b(?:I|[Ww]e)(?:'ve| have)?{_NOW} (?:moved|relocated) to (?P<v>{_NAME})", True),
    ("comes from", rf"{_I} (?:originally )?from (?P<v>{_NAME})", True),
    ("works at", rf"\bI{_NOW} work (?:at|for) (?P<v>{_NAME})", True),
    ("works at", rf"{_I}{_NOW} working (?:at|for) (?P<v>{_NAME})", True),
    ("job title", rf"\bI{_NOW} work as an? (?P<v>(?i:{_ROLE}))\b(?! (?:at heart|of))", True),
    ("job title", rf"{_I}{_NOW} an? (?P<v>(?i:{_ROLE}))\b(?! (?:at heart|of))", True),
    ("diet", rf"{_I}{_NOW}(?: an?)? (?P<v>(?i:vegetarian|vegan|pescatarian|lactose[- ]intolerant|gluten[- ]free|celiac|coeliac|diabetic))\b", False),
    ("allergy", rf"{_I}{_NOW} (?:severely |very |highly )?allergic to (?P<v>[a-z][\w -]{{2,30}}?){_END}", False),
    ("speaks", rf"\bI speak (?P<v>[A-Z][a-z]+(?:(?:, | and |, and )[A-Z][a-z]+){{0,4}})", False),
    ("birthday", r"\b[Mm]y birthday is (?:on )?(?P<v>(?:the )?\d{1,2}(?:st|nd|rd|th)?(?: of)? [A-Z][a-z]{2,8}|[A-Z][a-z]{2,8} \d{1,2}(?:st|nd|rd|th)?)", True),
    ("is learning", rf"{_I}{_NOW} learning (?P<v>(?!to\b|how\b|about\b|the\b|a\b|more\b)(?:how to )?[A-Za-z][\w+#.-]*(?: [A-Z][\w+#.-]*){{0,2}}){_END}", False),
    ("is studying for", rf"{_I}{_NOW} (?:studying|preparing) for (?:the |my )?(?P<v>(?:[A-Z][\w-]+ ){{0,4}}[\w-]*(?: ?(?i:exam|exams|certification|test|interview)))\b", False),
    ("is building", rf"{_I}{_NOW} (?:building|developing|creating) (?P<v>an? [\w' -]{{6,60}}?){_END}", False),
    ("prefers", r"\bI(?: always| generally| usually| really)? prefer (?P<v>(?!to |not|that you|if|[^,.;!)\n]*\b(?:it|them|this|that|these|those|you|your|one|ones)\b)[\w' /+#.-]{3,50}?(?: (?:over|to|rather than|instead of) [\w' /+#.-]{2,30}?)?)(?=[,;!)\n]|\.(?:\s|$)|$| (?:because|since|but|so|when|for)\b)", False),
    ("car", rf"\bI{_NOW} drive an? (?P<v>(?:\d{{4}} )?{_NAME})", True),
]]
_KIN_NAME = re.compile(rf"\b[Mm]y (?P<k>{_KIN})(?:'s name is |’s name is | is (?:called|named) |, |,? named | )(?P<v>[A-Z][a-z]+)\b(?!['’]s? (?:Day|day))")
_STACK = re.compile(rf"\b(?:[Ww]e(?:'re| are)?|[Oo]ur (?:project|app|team|backend|frontend)|[Tt]his project) (?:use|uses|using) (?P<v>{_NAME})(?: (?:for|as) (?:the |our )?(?P<r>[a-z][a-z ]{{2,24}}?){_END})?")
# Words that start with a capital without naming a place, person or company.
_NOT_NAMES = set("i i'm i've i'd the a an my your it this that these what how why when where who can could would should please "
                 "if and but or so also here there today yesterday tomorrow monday tuesday wednesday thursday friday "
                 "saturday sunday next first last ok hi hello thanks".split())


_ASKS = re.compile(r"(?i)(?:,| -|;)? (?:so |and |but )?(?:which|what|what's|how|can|could|should|do|does|is|are|where|any|would|will|who) (?=.*\?$)")


def _plain(text: str) -> str:
    return _CODE.sub(" ", text.replace("’", "'"))


def _as_first_person(text: str) -> str:
    """Another app's saved memory says "User lives in Pune": read it as if the user had said it."""
    for a, b in ((r"^(?:The )?[Uu]ser's\b", "My"), (r"^(?:The )?[Uu]ser is\b", "I am"), (r"^(?:The )?[Uu]ser has\b", "I have"),
                 (r"^(?:The )?[Uu]ser (\w+?)(?:e?s)\b", None)):
        if b:
            text = re.sub(a, b, text)
        else:
            text = re.sub(a, lambda m: "I " + {"liv": "live", "us": "use", "driv": "drive"}.get(m[1], m[1]), text)
    return text


def spot(text: str, *, note: bool = False, project: str | None = None) -> list[dict[str, Any]]:
    """Statements about the writer in one message. note: a saved memory from another app."""
    if len(text) > MAX_LEN or _FICTION.search(text):
        return []
    text = _plain(_as_first_person(text) if note else text)
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        s = sentence.strip()
        if s.endswith("?"):  # "I'm allergic to peanuts, which cafes are safe?" states something, then asks
            s = _ASKS.split(s)[0] if _ASKS.search(s) else s
        if not s or s.endswith("?") or re.match(r"(?i)(if|when|whenever|say|let's say|would|should|could|what)\b", s):
            continue
        for rel, pat, exclusive in _P:
            for m in pat.finditer(s):
                if re.search(r"(?i)\b(if|would|wish|as though|like|says?|said|told|asks?|tells?|think|thinks|that|when)\W*$", s[:m.start()]):
                    continue  # "if I lived...", "she said I'm...", "people like I'm a..."
                values = re.split(r", and |, | and ", m["v"]) if rel == "speaks" else [m["v"]]
                for v in values:
                    v = v.strip(" .,-'")
                    if v and v.lower().split()[0] not in _NOT_NAMES:
                        out.append({"subject": "user", "predicate": rel, "value": v, "exclusive": exclusive})
        for m in _KIN_NAME.finditer(s):
            if m["v"].lower() not in _NOT_NAMES:
                out.append({"subject": "user", "predicate": {"mom": "mother", "dad": "father", "boss": "manager"}.get(m["k"], m["k"]),
                            "value": m["v"], "exclusive": m["k"] in ("wife", "husband", "partner", "mother", "mom", "father", "dad", "boss", "manager")})
        if project:
            for m in _STACK.finditer(s):
                if m["v"].lower().split()[0] not in _NOT_NAMES:
                    out.append({"subject": f"project {project}", "predicate": (m["r"] or "uses").strip(), "value": m["v"],
                                "exclusive": bool(m["r"])})
    return out


def promising(text: str) -> int:
    """How likely this message says something lasting about its writer (0 to 2). Used to read such messages first."""
    if spot(text):
        return 2
    return int(bool(re.search(r"\b(?:I(?: live| work| use| prefer| like| love| hate| moved| never| always| decided)|"
                          r"my (?:name|wife|husband|partner|son|daughter|job|team|company|project|boss|manager|car|dog|cat|birthday)|"
                          r"we (?:use|decided|chose|switched|moved|are using))\b", text[:4000], re.I)) and not text.rstrip().endswith("?"))


# ---------------------------------------------------------------- from the store


def _key(f: dict[str, Any], scope: str) -> str:
    return hashlib.sha256("|".join([scope, f["subject"], f["predicate"], f["value"].lower()]).encode()).hexdigest()[:24]


def guesses(store, limit: int = 12, scan: int = 20_000) -> list[dict[str, Any]]:
    """The best guesses from saved messages: newest value for things that have one, minus what is already
    known and what the user said no to."""
    found: dict[tuple, dict[str, Any]] = {}
    rows = store.db.execute(
        "SELECT id, content, scope, source_app, occurred_at, origin FROM episodes WHERE flagged=0 AND "
        "(origin='user' OR source_app LIKE '%-memory') AND length(content)<=? ORDER BY occurred_at DESC LIMIT ?",
        (MAX_LEN, scan))
    for r in rows:
        note = r["origin"] != "user"
        for f in spot(r["content"], note=note, project=r["scope"] if r["scope"] != "personal" else None):
            # What you say about yourself while working on a project is about you, not the project.
            scope = r["scope"] if f["subject"] != "user" else "personal"
            k = (scope, f["subject"], f["predicate"]) + (() if f["exclusive"] else (f["value"].lower(),))
            if k in found:
                found[k]["times"] += found[k]["value"].lower() == f["value"].lower()
                continue  # rows come newest first
            found[k] = {**f, "scope": scope, "episode_id": r["id"], "said_at": r["occurred_at"], "app": r["source_app"],
                        "message": r["content"][:300], "times": 1}
    no = {r[0].removeprefix("not_true:") for r in store.db.execute("SELECT k FROM sync_meta WHERE k LIKE 'not_true:%'")}
    out = []
    for f in found.values():
        f["key"] = _key(f, f["scope"])
        if f["key"] in no:
            continue
        known = store.db.execute(
            "SELECT 1 FROM facts WHERE scope=? AND subject=? AND predicate=? AND "
            "(lower(value)=lower(?) OR (exclusive=1 AND status='active' AND valid_from>=?))",
            (f["scope"], f["subject"], f["predicate"], f["value"], f["said_at"])).fetchone()
        if not known:
            out.append(f)
    order = {p: i for i, (p, _, _) in enumerate(_P)}
    out.sort(key=lambda f: (f["subject"] != "user", order.get(f["predicate"], 11), -f["times"]))
    # At most three of a kind, so one long list can't fill the page.
    per: dict[str, int] = {}
    kept = []
    for f in out:
        per[f["predicate"]] = per.get(f["predicate"], 0) + 1
        if per[f["predicate"]] <= 3:
            kept.append(f)
    return kept[:limit]


def answer(store, key: str, yes: bool, value: str | None = None) -> dict[str, Any]:
    """The user's yes (saved as a fact they stated, dated when they said it) or no (never asked again)."""
    from .maintenance import normalize_timelines

    f = next((g for g in guesses(store, limit=10_000) if g["key"] == key), None)
    if not f:
        raise ValueError("That guess is gone; reload the page")
    with store.db:
        if not yes or (value and value.strip().lower() != f["value"].lower()):
            store.db.execute("INSERT OR REPLACE INTO sync_meta VALUES(?, '1')", (f"not_true:{key}",))
        if not yes:
            return {"status": "not saved"}
        fact = {k: f[k] for k in ("subject", "predicate", "exclusive")} | {"value": (value or f["value"]).strip()}
        out = store._add_fact(fact, "user", f["scope"], f["episode_id"], f["said_at"], False, note="confirmed by you")
        normalize_timelines(store, {(f["scope"], f["subject"], f["predicate"])})
    store._embed_new()
    return out


_TITLE_STOP = set("""the a an and or of for to in on with from by at as is are how what why when where who which can i my your
you me we our it this that these not no do does did vs using use used into about new best better make making create creating
build building write writing get getting help request question questions chat conversation untitled general guide tips ideas
idea overview explained explanation explaining understanding comparison difference between error errors issue issues problem
problems fix fixing solution solutions example examples simple review analysis discussion assistance inquiry plan planning
set setup up out all one two three more other than up between their its first top list steps step way ways improve improving
change changing update updating add adding find finding need needed want work working good great like just user users some looking trying thinking recommendations recommend suggest suggestions advice was were here have has
had am been being i'm i've i'd i'll it's don't can't there they them then also any many much very really want wanted know tell
give show please hey hello thanks would could should will may might if but because so own through after before during
over under while recently currently today planning considering interested information explain write need""".split())


def topics(store, limit: int = 10) -> list[dict[str, Any]]:
    """Words that come up in the titles of several conversations."""
    n: dict[str, set[str]] = {}
    spelled: dict[str, str] = {}
    for r in store.db.execute("SELECT id, title FROM conversations WHERE title IS NOT NULL AND app<>'claude-code'"):
        for w in re.findall(r"[^\W\d_][\w+#.-]{2,}", r["title"]):
            w = w.rstrip(".-")
            low = w.lower()
            if low in _TITLE_STOP or len(low) < 3:
                continue
            n.setdefault(low, set()).add(r["id"])
            if low not in spelled or w[:1].isupper():
                spelled[low] = w
    top = sorted(((len(v), k) for k, v in n.items() if len(v) >= 3), key=lambda x: (-x[0], x[1]))[:limit]
    return [{"topic": spelled[k], "conversations": c} for c, k in top]


def overview(store) -> dict[str, Any]:
    db = store.db
    r = db.execute("SELECT count(*), sum(origin='user'), min(occurred_at), max(occurred_at) FROM episodes").fetchone()
    return {
        "messages": r[0], "yours": r[1] or 0, "from": r[2], "to": r[3],
        "conversations": db.execute("SELECT count(*) FROM conversations").fetchone()[0],
        "facts": db.execute("SELECT count(*) FROM facts WHERE status='active'").fetchone()[0],
        "apps": [{"app": a[0], "messages": a[1]} for a in db.execute(
            "SELECT source_app, count(*) n FROM episodes GROUP BY source_app ORDER BY n DESC LIMIT 6")],
        "projects": [{"project": p[0], "messages": p[1], "last": p[2]} for p in db.execute(
            "SELECT scope, count(*) n, max(occurred_at) FROM episodes WHERE scope<>'personal' GROUP BY scope ORDER BY 3 DESC LIMIT 8")],
        "topics": topics(store), "guesses": guesses(store), "waiting": store.pending_count(),
    }
