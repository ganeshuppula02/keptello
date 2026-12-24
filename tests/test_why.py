"""The "why do you think that?" card, and undoing the last change to a fact."""

import json

import pytest

from keptello import maintenance, sync, why
from keptello.inbox import Api
from keptello.native_host import Handler
from keptello.store import MemoryStore


@pytest.fixture
def s(tmp_path):
    st = MemoryStore(tmp_path / "m.db")
    yield st
    st.close()


def say(st, text, predicate, value, at=None, subject="user", exclusive=True, app="chatgpt-web", **kw):
    return st.remember(text, facts=[{"subject": subject, "predicate": predicate, "value": value, "exclusive": exclusive}],
                       occurred_at=at, source_app=app, **kw)["facts"][0]["fact_id"]


def current(st, predicate):
    return sorted(r[0] for r in st.db.execute("SELECT value FROM facts WHERE status='active' AND predicate=?", (predicate,)))


def reasons(st, fid):
    return " ".join(why.card(st, fid)["why"])


def rows(st):
    return [tuple(r) for r in st.db.execute("SELECT id, status, valid_to, supersedes, superseded_by, note FROM facts ORDER BY id")]


def test_says_who_said_it_where_when_and_what_it_replaced(s):
    a = say(s, "I live in Pune", "lives in", "Pune", "2024-02-01T12:00:00Z")
    b = say(s, "We moved to Goa", "lives in", "Goa", "2026-03-01T12:00:00Z", app="claude-web",
            conversation_id="c", conversation_title="Beach life")
    say(s, "Still in Goa", "lives in", "Goa", "2026-04-01T12:00:00Z")
    c = why.card(s, b)
    assert c["why"] == ["You said it in Claude on 1 Mar 2026, in “Beach life”.", "It came up again 1 more time.",
                        "It replaced “Pune” (from 1 Feb 2024)."]
    assert c["quote"] == "We moved to Goa" and c["undo"]["label"] == "Go back to “Pune”"
    assert "“Goa” replaced it on 1 Mar 2026." in reasons(s, a) and why.card(s, a)["undo"] is None
    assert s.explain(b)["why"] == c["why"]


def test_is_honest_about_ai_web_and_loose_readings(s):
    x = say(s, "You could be a teacher", "job title", "teacher", role="assistant", origin="assistant", app="cursor")
    assert "An AI said it in Cursor" in reasons(s, x) and "didn't come from you" in reasons(s, x)
    w = say(s, "The user's car is a Kia", "car", "Kia", origin="web", app="claude-code")
    assert "a web page" in reasons(s, w) and "waiting for your OK" in reasons(s, w) and why.card(s, w)["undo"] is None
    ok = s.review(w, True)["fact_id"]
    assert "a web page" in reasons(s, ok) and "You approved it" in reasons(s, ok) and "You said" not in reasons(s, ok)
    g = say(s, "ugh, meetings before ten kill me", "prefers", "late mornings")
    assert "how an AI understood it" in reasons(s, g)


def test_counts_lookups_by_ai_apps_only(s):
    f = say(s, "I live in Pune", "lives in", "Pune")
    s.recall("where do I live", client_app="inbox")
    Handler(lambda: s).handle({"id": 1, "method": "recall", "params": {"query": "where do I live", "site": "popup"}})
    assert "looked it up" not in reasons(s, f)
    s.recall("where do I live", client_app="cursor")
    assert "looked it up once, in Cursor" in reasons(s, f)
    s.recall("where do I live", client_app="codex")
    s.recall("where do I live", client_app="codex")
    assert "looked it up 3 times, last in Codex" in reasons(s, f)


def test_quotes_the_right_part_of_a_long_message():
    text = "Hello there. " + "Blah blah. " * 60 + "By the way, my daughter Mira started school. " + "More words. " * 60
    q = why.quote("Mira", text)
    assert "my daughter Mira started school." in q and q.startswith("…") and q.endswith("…") and len(q) < 300
    assert "Mira" in why.quote("Mira", "word " * 200 + "Mira " + "word " * 200)
    assert why.quote("x", "z" * 1000).startswith("z")


def test_undo_a_correction_and_undo_the_undo(s):
    a = say(s, "I live in Pune", "lives in", "Pune", "2024-02-01")
    s.recall("where do I live", client_app="cursor")
    b = s.correct(a, "Goa")["fact_id"]
    assert s.utility(a).get("flag")
    assert why.undo(s, b)["current"] == [{"fact_id": a, "value": "Pune"}]
    assert current(s, "lives in") == ["Pune"] and not s.utility(a).get("flag")
    assert "You undid it" in reasons(s, b)
    maintenance.run(s)  # the nightly cleanup must not bring it back
    maintenance.normalize_timelines(s, {("personal", "user", "lives in")})
    assert current(s, "lives in") == ["Pune"]
    assert why.undo(s, b)["current"][0]["value"] == "Goa"
    assert current(s, "lives in") == ["Goa"] and "corrected" in reasons(s, b)
    assert why.undo(s, b) and current(s, "lives in") == ["Pune"]
    assert [f["value"] for f in s.list_facts(status="history")["facts"]] == ["Goa"]
    assert "Goa" not in str(s.recall("where do I live")["facts"])


def test_bring_back_what_was_marked_no_longer_true(s):
    a = say(s, "I live in Pune", "lives in", "Pune", "2024-02-01")
    s.correct(a, None)
    assert "no longer true" in reasons(s, a) and why.undo(s, a) and current(s, "lives in") == ["Pune"]
    s.correct(a, None)
    say(s, "I live in Goa", "lives in", "Goa", "2025-02-01")
    assert why.card(s, a)["undo"] is None  # it would hide the newer value
    before = rows(s)
    with pytest.raises(ValueError, match="nothing to undo"):
        why.undo(s, a)
    assert rows(s) == before


def test_undo_where_several_values_can_be_true(s):
    a = say(s, "I like tea", "likes", "tea", exclusive=False)
    say(s, "I like jazz", "likes", "jazz", exclusive=False)
    b = s.correct(a, "coffee")["fact_id"]
    assert current(s, "likes") == ["coffee", "jazz"]
    why.undo(s, b)
    assert current(s, "likes") == ["jazz", "tea"]
    why.undo(s, b)
    assert current(s, "likes") == ["coffee", "jazz"]


@pytest.mark.parametrize("exclusive", [True, False])
def test_undo_a_change_of_mind(s, exclusive):
    say(s, "I like sushi", "likes", "sushi", "2024-01-01", exclusive=exclusive)
    b = say(s, "I don't like sushi any more", "dislikes", "sushi", "2025-01-01", exclusive=exclusive)
    if current(s, "likes"):
        pytest.skip("these relation names are not opposites")
    maintenance.normalize_timelines(s, {("personal", "user", "likes")})
    assert current(s, "likes") == []  # rebuilding the history must not revive it
    assert "likes sushi" in reasons(s, b)
    why.undo(s, b)
    assert (current(s, "likes"), current(s, "dislikes")) == (["sushi"], [])
    why.undo(s, b)
    assert (current(s, "likes"), current(s, "dislikes")) == ([], ["sushi"])


def test_every_history_survives_undo_and_redo(s):
    """Whatever the order of changes, undo then undo again gives back the same current values."""
    ids = [say(s, f"I live in {c}", "lives in", c, f"20{20 + i}-01-01") for i, c in enumerate(["Pune", "Goa", "Agra", "Kochi"])]
    s.correct(ids[-1], "Delhi")
    for _ in range(4):
        cur = s.db.execute("SELECT * FROM facts WHERE status='active'").fetchone()
        was = current(s, "lives in")
        why.undo(s, cur["id"])
        assert len(current(s, "lives in")) == 1 and current(s, "lives in") != was
        why.undo(s, cur["id"])
        assert current(s, "lives in") == was
        why.undo(s, cur["id"])
    assert current(s, "lives in") == ["Pune"]
    assert why.card(s, ids[0])["undo"] is None


def test_an_undo_reaches_other_devices(tmp_path):
    folder = lambda: sync.SyncFolder(tmp_path / "f", "correct horse battery staple")  # noqa: E731
    sync.SyncFolder(tmp_path / "f", "correct horse battery staple", create=True)
    one, two = MemoryStore(tmp_path / "1.db"), MemoryStore(tmp_path / "2.db")
    a = say(one, "I live in Pune", "lives in", "Pune", "2024-02-01")
    b = one.correct(a, "Goa")["fact_id"]
    sync.sync(one, folder()), sync.sync(two, folder())
    assert current(two, "lives in") == ["Goa"]
    why.undo(two, b)
    for st in (two, one, two, one):
        sync.sync(st, folder())
    assert current(one, "lives in") == current(two, "lives in") == ["Pune"]
    assert rows(one) == rows(two)
    one.close(), two.close()


def test_the_page_and_the_extension_get_the_same_card(s):
    a = say(s, "I live in Pune", "lives in", "Pune")
    page = Api(s).fact({"id": a})["card"]
    ext = Handler(lambda: s).handle({"id": 1, "method": "why", "params": {"fact_id": a}})
    assert ext["ok"] and ext["result"] == page and json.dumps(page)
    assert "no longer exists" in Handler(lambda: s).handle({"id": 1, "method": "why", "params": {}})["error"]
    s.correct(a, None)
    assert Api(s).undo({"fact_id": a})["current"][0]["value"] == "Pune"
