import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest

from app import db, engine, llm
from app.schemas import Action


def A(action, **kw):
    return Action(action=action, **kw)


def run(path, say, actions):
    return engine.process(say, lambda t, ctx: (actions, {"model": "fake"}), str(path))


def items(path, where="1=1"):
    c = db.init(str(path))
    return [dict(r) for r in c.execute(f"SELECT * FROM items WHERE deleted=0 AND {where}")]


@pytest.fixture
def p(tmp_path):
    return tmp_path / "t.db"


def test_two_adds_with_day_deadline(p):
    r = run(p, "jeans leni hai aur kal Python course dekhna hai", [
        A("add", text="Jeans", list_id="shopping", confidence=0.9),
        A("add", text="Python course", list_id="learning", deadline="2099-12-22", deadline_precision="day", confidence=0.9)])
    assert [x["action"] for x in r["results"]] == ["add", "add"]
    py = [i for i in items(p) if i["text"] == "Python course"][0]
    assert py["list_id"] == "learning" and py["deadline_precision"] == "day"
    assert [i for i in items(p) if i["text"] == "Jeans"][0]["deadline"] is None


def test_dropped_item_is_flagged_not_lost(p):
    r = run(p, "jeans leni hai aur kal Python course dekhna hai", [A("add", text="Jeans", list_id="shopping", confidence=0.9)])
    assert any(x["action"] == "review" for x in r["results"])
    assert items(p, "needs_review=1")[0]["list_id"] == "inbox"


def test_create_list_needs_explicit_ask(p):
    r = run(p, "Goa trip ke liye sunscreen lena hai", [
        A("create_list", name="Goa Trip"), A("add", text="Sunscreen", list_id="new", confidence=0.9)])
    c = db.init(str(p))
    assert not c.execute("SELECT 1 FROM lists WHERE name='Goa Trip'").fetchone()
    assert items(p)[0]["list_id"] == "inbox" and r["warnings"]


def test_create_list_explicit(p):
    run(p, "Goa Trip ki nayi list bana aur sunscreen add kar", [
        A("create_list", name="Goa Trip"), A("add", text="Sunscreen", list_id="new", confidence=0.9)])
    c = db.init(str(p))
    lid = c.execute("SELECT id FROM lists WHERE name='Goa Trip'").fetchone()["id"]
    assert items(p)[0]["list_id"] == lid


def test_low_confidence_goes_to_inbox_with_suggestion(p):
    run(p, "charger lena hai", [A("add", text="Charger", list_id="shopping", confidence=0.4)])
    i = items(p)[0]
    assert i["list_id"] == "inbox" and i["suggested_list_id"] == "shopping"


def test_unknown_list_id_goes_to_inbox(p):
    run(p, "kuch lena hai", [A("add", text="Kuch", list_id="hallucinated", confidence=0.9)])
    assert items(p)[0]["list_id"] == "inbox"


def test_show_writes_nothing(p):
    r = run(p, "shopping list dikha", [A("show", list_id="shopping")])
    assert r["show_list_id"] == "shopping" and items(p) == []


def test_undo_chain(p):
    r1 = run(p, "jeans leni hai", [A("add", text="Jeans", list_id="shopping", confidence=0.9)])
    iid = r1["results"][0]["item_id"]
    run(p, "jeans le li", [A("complete", item_id=iid, confidence=0.9)])
    assert items(p)[0]["status"] == "done"
    c = db.init(str(p))
    engine.undo(c)
    assert items(p)[0]["status"] == "open"
    engine.undo(c)
    assert items(p) == []


def test_ai_unavailable_saves_raw(p):
    def boom(t, ctx):
        raise llm.AIUnavailable("down")
    r = engine.process("jeans leni hai", boom, str(p))
    assert r["ai_unavailable"] and items(p)[0]["list_id"] == "inbox"


def test_parse_handles_think_and_fences():
    out = llm.parse('<think>hmm</think>```json\n{"actions":[{"action":"add","text":"a","list_id":"inbox"}]}```')
    assert out[0].text == "a"


def test_one_task_with_and_is_not_flagged(p):
    r = run(p, "Claude 101 and aage ke certifications month end se pehle khatam krne hai", [
        A("add", text="Claude 101 aur aage ke certifications khatam karne hai", list_id="learning", confidence=0.9)])
    assert [x["action"] for x in r["results"]] == ["add"]


def test_ambiguity_note_becomes_warning(p):
    r = run(p, "sunday morning 6pm gym", [A("add", text="Gym", list_id="errands", confidence=0.7, note="Subah ya shaam? check kar")])
    assert "Subah ya shaam? check kar" in r["warnings"]


def test_provider_fallback_on_timeout(monkeypatch):
    import httpx
    from app.config import S
    monkeypatch.setattr(S, "keys", ["k1"]); monkeypatch.setattr(S, "model", "m1")
    monkeypatch.setattr(S, "base_url", "http://a"); monkeypatch.setattr(S, "fallback_models", [])
    monkeypatch.setattr(S, "keys2", ["k2"]); monkeypatch.setattr(S, "model2", "m2")
    monkeypatch.setattr(S, "base_url2", "http://b"); monkeypatch.setattr(S, "fallback_models2", [])
    calls = []

    def fake(url, **kw):
        calls.append(url)
        if "//a" in url:
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    monkeypatch.setattr(llm.httpx, "post", fake)
    text, model = llm._cloud([{"role": "user", "content": "hi"}])
    assert model == "m2" and calls == ["http://a/chat/completions", "http://b/chat/completions"]


def test_option_list_is_not_flagged(p):
    say = ("Mujhe sports shoes bhi kharidne hai dekhte hai mere dimaag mai abhi options mai hai cdc ke ya fir "
           "new balance 550 ya phir as usual nike")
    r = run(p, say, [A("add", text="Sports shoes (CDC, New Balance 550, Nike)", list_id="shopping", confidence=0.9)])
    assert [x["action"] for x in r["results"]] == ["add"]


def test_dropped_second_item_with_shared_filler_word_is_flagged(p):
    r = run(p, "doodh lena hai aur ande lena hai", [A("add", text="Doodh lena hai", list_id="shopping", confidence=0.9)])
    assert any(x["action"] == "review" for x in r["results"])


def test_recovery_pass_adds_skipped_part(p):
    calls = []

    def fake(t, ctx):
        calls.append(t)
        if len(calls) == 1:
            return [A("add", text="Jeans", list_id="shopping", confidence=0.9)], {"model": "fake"}
        return [A("add", text="Python course", list_id="learning", confidence=0.9)], {"model": "fake"}

    r = engine.process("jeans leni hai aur kal Python course dekhna hai", fake, str(p))
    assert len(calls) == 2 and "Python" in calls[1]
    assert [x["action"] for x in r["results"]] == ["add", "add"]


def test_unrecovered_parts_flagged_one_by_one(p):
    r = run(p, "jeans leni hai aur kal Python course dekhna hai aur doodh lena hai",
            [A("add", text="Jeans", list_id="shopping", confidence=0.9)])
    flagged = [x["text"] for x in r["results"] if x["action"] == "review"]
    assert len(flagged) == 2 and any("Python" in f for f in flagged) and any("doodh" in f for f in flagged)
