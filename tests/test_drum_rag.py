"""Tests for the Drum RAG engine."""

from drum_rag import DrumRAG, expand_query, tokenize


def test_tokenize_keeps_slash():
    assert tokenize("4/4") == {"4/4"}
    assert tokenize("hip-hop_basic") == {"hip", "hop", "basic"}


def test_expand_query_alias():
    assert expand_query("jazze") == "jazz"
    assert "hip" in expand_query("hip hop")


def test_retrieve_jazz():
    eng = DrumRAG()
    names = eng.retrieve("jazze")
    assert names
    assert all("jazz" in n.lower() for n in names)


def test_compose_hiphop():
    eng = DrumRAG()
    res = eng.compose("hip hop")
    assert res is not None
    data, name = res
    assert isinstance(data, dict) and "grid" in data
    assert "hip" in tokenize(name)


def test_compose_unknown_returns_none():
    eng = DrumRAG()
    assert eng.compose("xyzzy quux") is None


def test_feedback_rerank(tmp_path):
    lib = {
        "alpha groove 4/4": {
            "time_signature": [4, 4],
            "subdivision": "semicroma",
            "bars": 1,
            "grid": {"kick": []},
        },
        "beta groove 4/4": {
            "time_signature": [4, 4],
            "subdivision": "semicroma",
            "bars": 1,
            "grid": {"kick": []},
        },
    }
    state = str(tmp_path / "state.json")
    eng = DrumRAG(library=lib, state_path=state)
    names = eng.retrieve("groove")
    assert len(names) == 2
    eng.rate(names[0], False)
    names2 = eng.retrieve("groove")
    assert names2[0] == names[1]
    stats = eng.get_stats(names[0])
    assert stats["dislikes"] == 1


def test_learn_keywords(tmp_path):
    lib = {
        "alpha groove 4/4": {
            "time_signature": [4, 4],
            "subdivision": "semicroma",
            "bars": 1,
            "grid": {"kick": []},
        }
    }
    eng = DrumRAG(library=lib, state_path=str(tmp_path / "state.json"))
    name = "alpha groove 4/4"
    assert eng.learn_keywords(name, "foo")
    names = eng.retrieve("foo")
    assert names == [name]
    assert eng.get_stats(name)["keywords"] == ["foo"]
