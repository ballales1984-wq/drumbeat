"""Drum RAG: retrieval-augmented generation over the drum pattern library.

The knowledge base is the pattern library (drum_patterns.json). Each entry
exposes tokens (name words, instrument names, time signature, subdivision)
so queries in plain language ("jazze", "hip hop", "rock 4/4", "kick e snare")
retrieve the most relevant patterns.

The engine is also self-improving: the user rates retrieved patterns
(like/dislike) and the system re-ranks by feedback, learns extra keywords
for a pattern, and persists stats in a JSON state file.
"""

import json
import os
import re

DEFAULT_STATE_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "drum_rag_state.json"
)

SYNONYMS = {
    "jazze": "jazz",
    "afrobeat": "afrobeats",
    "afrobeats cubano": "afro-cuban",
    "hip hop": "hip-hop",
}

_engine = None


def tokenize(text):
    """Split text into lowercase tokens; keep '/' so '4/4' stays one token."""
    s = str(text).lower()
    s = re.sub(r"[-_]", " ", s)
    return set(s.split())


def expand_query(query):
    """Map common Italian/English aliases to library keywords."""
    q = str(query).strip().lower()
    if q in SYNONYMS:
        q = SYNONYMS[q]
    tokens = tokenize(q)
    mapped = set()
    for t in tokens:
        mapped.add(SYNONYMS.get(t, t))
    return " ".join(sorted(mapped))


def _entry_tokens(name, data):
    tokens = tokenize(name)
    grid = data.get("grid", {}) if isinstance(data, dict) else {}
    tokens |= set(grid.keys())
    ts = data.get("time_signature") if isinstance(data, dict) else None
    if ts:
        tokens.add(f"{ts[0]}/{ts[1]}")
    sub = data.get("subdivision") if isinstance(data, dict) else None
    if sub:
        tokens.add(sub)
    return tokens


class DrumRAG:
    """RAG engine over the drum pattern library with feedback state."""

    def __init__(self, library=None, state_path=DEFAULT_STATE_PATH):
        if library is None:
            from library import load_library

            library = load_library()
        self.library = library
        self.state_path = state_path
        self._index = {}
        for name, data in library.items():
            self._index[name] = _entry_tokens(name, data)
        self._stats = {}
        self._load_stats()

    # -- state persistence -------------------------------------------------
    def _load_stats(self):
        if os.path.exists(self.state_path):
            try:
                with open(self.state_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    self._stats = loaded
            except Exception:
                self._stats = {}

    def _save_stats(self):
        with open(self.state_path, "w", encoding="utf-8") as f:
            json.dump(self._stats, f, indent=2, ensure_ascii=False)

    def _stat_score(self, name):
        s = self._stats.get(name) or {}
        return s.get("likes", 0) - s.get("dislikes", 0)

    def get_stats(self, name):
        return dict(self._stats.get(name) or {"likes": 0, "dislikes": 0})

    # -- retrieval ----------------------------------------------------------
    def retrieve(self, query, top=5):
        qtokens = tokenize(expand_query(query))
        if not qtokens:
            return []
        name_tokens = {name: tokenize(name) for name in self._index}
        scored = []
        for name, tokens in self._index.items():
            base = 0
            for t in qtokens:
                if t in tokens:
                    base += 2
                if t in name_tokens[name]:
                    base += 1
            scored.append((base, self._stat_score(name), name))
        if not any(x[0] > 0 for x in scored):
            return []
        scored.sort(key=lambda x: (-x[0], -x[1], x[2]))
        return [x[2] for x in scored[:top]]

    # -- generation ---------------------------------------------------------
    def compose(self, query):
        names = self.retrieve(query, top=1)
        if not names:
            return None
        name = names[0]
        if name not in self.library:
            return None
        return self.library[name], name

    # -- self-improvement ---------------------------------------------------
    def rate(self, name, like):
        if name not in self.library:
            return False
        s = self._stats.setdefault(name, {"likes": 0, "dislikes": 0})
        if like:
            s["likes"] += 1
        else:
            s["dislikes"] += 1
        self._save_stats()
        return True

    def learn_keywords(self, name, *words):
        if name not in self._index:
            return False
        tokens = set(self._index[name])
        for w in words:
            tokens |= tokenize(w)
        self._index[name] = tokens
        s = self._stats.setdefault(name, {"likes": 0, "dislikes": 0})
        known = s.setdefault("keywords", [])
        for w in words:
            if w not in known:
                known.append(w)
        self._save_stats()
        return True


def get_engine():
    """Singleton engine (loads library and state on first use)."""
    global _engine
    if _engine is None:
        _engine = DrumRAG()
    return _engine
