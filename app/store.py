"""Small JSON stores in data/: saved decks and AI question history."""
import json
import os
import threading
import time

import engine

_lock = threading.Lock()


def _path(name):
    return os.path.join(engine.DATA_DIR, name)


def _load(name, default):
    try:
        with open(_path(name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(name, data):
    os.makedirs(engine.DATA_DIR, exist_ok=True)
    tmp = _path(name) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, _path(name))


# ---------- saved decks (the decks you're aiming for) ----------
def saved_decks():
    return _load("saved_decks.json", [])


def save_deck(url):
    deck = engine.deck_by_url(url)
    entry = {"url": deck.get("url"), "name": (deck.get("deckType") or {}).get("name") or "Deck",
             "type_id": (deck.get("deckType") or {}).get("_id"),
             "author": engine.author_name(deck), "event": engine.event_name(deck),
             "saved_at": int(time.time()), "deck": deck}
    with _lock:
        items = [d for d in saved_decks() if d["url"] != entry["url"]]
        items.insert(0, entry)
        _save("saved_decks.json", items)
    return entry


def unsave_deck(url):
    with _lock:
        items = [d for d in saved_decks() if d["url"] != url]
        _save("saved_decks.json", items)


def saved_deck(url):
    return next((d for d in saved_decks() if d["url"] == url), None)


# ---------- AI history ----------
def history(key=None):
    items = _load("ai_history.json", [])
    return [h for h in items if key is None or h["key"] == key]


def add_history(entry):
    with _lock:
        items = _load("ai_history.json", [])
        entry = dict(entry, id=f"{int(time.time() * 1000)}", at=int(time.time()))
        items.insert(0, entry)
        _save("ai_history.json", items[:500])
    return entry


def delete_history(hid):
    with _lock:
        _save("ai_history.json", [h for h in _load("ai_history.json", []) if h["id"] != hid])
