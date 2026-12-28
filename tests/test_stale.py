from keptello import stale
from keptello.native_host import Handler
from keptello.store import MemoryStore


def say(h, site, chat, content, at, role="user", facts=()):
    r = h.handle({"id": 1, "method": "remember", "params": {"site": site, "role": role, "content": content, "chat": chat, "at": at, "facts": list(facts)}})
    assert r["ok"], r


def lives(city):
    return [{"predicate": "lives in", "value": city, "exclusive": True}]


def test_whole_words_only():
    for text, words, yes in [("I live in Pune.", "pune", True), ("for Puneet", "Pune", False), ("मैं पुणे में हूँ", "पुणे", True), ("पुणेकर", "पुणे", False),
                             ("cost ₹4,500 now", "₹4,500", True), ("New  Delhi", "new delhi", True), ("", "Pune", False), ("Pune", "", False)]:
        assert stale.mentions(text, words) is yes, (text, words)


def test_chats_that_still_have_the_old_city(tmp_path):
    h = Handler(lambda: st)
    st = MemoryStore(tmp_path / "m.db")
    say(h, "chatgpt", "gym", "I live in Pune. Find me a gym.", "2026-01-05T10:00:00Z", facts=lives("Pune"))
    say(h, "claude", "food", "Dinners with shops in Pune.", "2026-01-06T10:00:00Z")
    say(h, "claude", "essay", "An essay about the history of Pune, please.", "2026-01-06T10:30:00Z")
    say(h, "claude", "name", "A card for Puneet.", "2026-01-06T11:00:00Z")
    say(h, "gemini", "told", "Weather in Pune?", "2026-01-07T10:00:00Z")
    say(h, "gemini", "told", "I am in Bangalore these days.", "2026-01-08T10:00:00Z")
    say(h, "chatgpt", "only", "Pune is a city.", "2026-01-08T10:00:00Z", role="assistant")
    say(h, "claude", "paste", "Pune " + "report " * 400, "2026-01-08T10:00:00Z")

    def ask(**p):
        r = h.handle({"id": 1, "method": "old_info", "params": p})
        assert r["ok"], r
        return [(c["old"], c["new"], [x["chat"] for x in c["chats"]]) for c in r["result"]]

    assert ask() == []
    say(h, "gemini", "new", "I live in Bangalore now.", "2026-03-01T10:00:00Z", facts=lives("Bangalore"))
    say(h, "claude", "trip", "Trains to Pune?", "2026-04-01T10:00:00Z")
    assert ask() == [("Pune", "Bangalore", ["food", "gym"])]
    assert ask(site="claude", chat="food") == [("Pune", "Bangalore", ["food"])]
    assert ask(site="chatgpt", chat="food") == []
    # Moved again: both old cities lead to the newest.
    say(h, "gemini", "new2", "I live in Goa now.", "2026-05-01T10:00:00Z", facts=lives("Goa"))
    assert ("Pune", "Goa", ["told", "food", "gym"]) in ask()
    # What you say yourself counts in long messages as well, and stays listed with no chat left.
    given = [{"old": "Dinners", "new": "lunches", "at": "2026-06-01T10:00:00Z"}, {"old": "xyzzy", "new": "abc", "at": "2026-06-01T10:00:00Z"}, {"old": 5}]
    got = ask(given=given)
    assert got[0] == ("Dinners", "lunches", ["food"]) and got[1] == ("xyzzy", "abc", [])
    assert ask(given=given, site="gemini", chat="new2") == []


def test_moved_back_is_not_old_info(tmp_path):
    st = MemoryStore(tmp_path / "m.db")
    h = Handler(lambda: st)
    for i, city in enumerate(["Pune", "Goa", "Pune"]):
        say(h, "claude", f"c{i}", f"I live in {city}.", f"2026-0{i + 1}-01T10:00:00Z", facts=lives(city))
    r = h.handle({"id": 1, "method": "old_info", "params": {}})["result"]
    assert [(c["old"], c["new"]) for c in r] == [("Goa", "Pune")]


def test_every_site_the_extension_knows_has_its_name_here_too():
    import pathlib
    import re

    from keptello.why import app_name

    root = pathlib.Path(__file__).parent.parent
    sites = re.findall(r'^  (\w+): \{ name: "([^"]+)"', (root / "extension/sites.js").read_text("utf-8"), re.M)
    inbox = (root / "keptello/inbox_ui/index.html").read_text("utf-8")
    assert len(sites) >= 11
    for site, name in sites:
        assert app_name(f"{site}-web") == name
        assert f'"{site}-web": "{name}"' in inbox


HOLDS = [  # what changed, the old value, a message, is it about you?
    ("lives in", "Pune", "I live in Pune.", True), ("lives in", "Pune", "Find a gym in pune", True), ("lives in", "Pune", "A card for Puneet", False),
    ("lives in", "Pune", "Hotels in Pune for my parents", False), ("lives in", "Pune", "The history of Pune", False),
    ("lives in", "पुणे", "मैं पुणे में रहता हूँ", True), ("lives in", "पुणे", "पुणे में जिम ढूँढो", True), ("lives in", "पुणे", "पुणेकर कैसे होते हैं", False),
    ("lives in", "Pune", "Main Pune me rehta hu", True), ("lives in", "München", "ich wohne, I live in MÜNCHEN", True),
    ("lives in", "München", "I live in Mu\u0308nchen", True), ("lives in", "Pune", "Pune " + "x " * 800, False),
    ("works at", "Google", "I work at Google", True), ("works at", "Google", "How do I freeze a row in Google Sheets?", False),
    ("works at", "Google", "Can I export my Google Maps list?", False), ("works at", "Google", "Google the best places for me", False),
    ("works at", "Google", "My team at Google is hiring", True), ("works as", "nurse", "I am a nurse", True), ("works as", "nurse", "What does a nurse do?", False),
    ("phone", "98765 43210", "My number is 98765 43210.", True),
    (None, "May", "The launch is in May", True), (None, "May", "May I ask something?", False), (None, "May", "this may be wrong", False),
    (None, "₹45,000", "Ad for ₹45000", True), (None, "$50", "it costs $50.", True), (None, "$50", "it costs $50.99", False), (None, "$50", "it costs $500", False),
    (None, "Python 3.8", "use python 3.8", True), (None, "Python 3.8", "use python 3.80", False), (None, "C++ 11", "in C++ 11 please", True),
    (None, "École", "mon école", True), (None, "5 PM", "at 5 pm", True), (None, "100% cotton", "a 100% cotton shirt", True), (None, "🎉 day", "the 🎉 day!", True),
]


def test_the_browser_and_the_program_have_the_same_rules():
    import json
    import pathlib
    import shutil
    import subprocess

    import pytest

    mine = [stale.holds({"old": old, "own": what is None, "what": what}, text) for what, old, text, _ in HOLDS]
    assert mine == [yes for *_, yes in HOLDS], [c for c, m in zip(HOLDS, mine) if m != c[3]]
    if not shutil.which("node"):
        pytest.skip("needs node")
    ext = pathlib.Path(__file__).parent.parent / "extension"
    js = ("const fs=require('fs'),vm=require('vm');const c=vm.createContext({crypto,console,structuredClone,setTimeout});"
          "for(const f of process.argv.slice(1))vm.runInContext(fs.readFileSync(f,'utf8'),c);c.IN=fs.readFileSync(0,'utf8');"
          "console.log(vm.runInContext('JSON.stringify(JSON.parse(IN).map(([what,old,text])=>Local.holds({what,old,own:what===null},text)))',c))")
    r = subprocess.run(["node", "-e", js, *(str(ext / f) for f in ("sites.js", "markdown.js", "local.js"))], input=json.dumps(HOLDS),
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    theirs = json.loads(r.stdout)
    assert theirs == mine, [c for c, m in zip(HOLDS, theirs) if m != c[3]]
