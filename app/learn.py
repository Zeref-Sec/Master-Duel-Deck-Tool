"""Deck learning data: card usage stats and masterduelmeta deck guides (with combo lines)."""
import json
import os
import time
import urllib.parse

import engine

MDM = engine.MDM


def _mdm_card_names(ids):
    """masterduelmeta card _id -> {name, id (game id)}; cached in data/mdm_cards.json."""
    path = os.path.join(engine.DATA_DIR, "mdm_cards.json")
    cache = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cache = json.load(f)
    missing = [i for i in ids if i not in cache]
    for start in range(0, len(missing), 100):
        chunk = missing[start:start + 100]
        q = "&".join("_id%5B%24in%5D%5B%5D=" + urllib.parse.quote(i) for i in chunk)
        for c in engine._get_json(f"{MDM}/cards?{q}&limit=100&fields=name,gameId,rarity"):
            cache[c["_id"]] = {"name": c["name"], "id": c.get("gameId"), "rarity": c.get("rarity")}
    if missing:
        os.makedirs(engine.DATA_DIR, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cache, f)
    return cache


def card_view(name, owned=None):
    info = engine.card_db().get((name or "").lower()) or {}
    have = 0
    if owned is not None and info.get("id"):
        have = (owned.get(info["id"]) or {}).get("total", 0)
    return {"name": name, "image": info.get("image"), "text": info.get("desc", ""),
            "rarity": info.get("md_rarity"), "have": have}


def deck_type_stats(type_id, collection=None):
    """Core / flex cards for a deck type from masterduelmeta's usage breakdown."""
    q = urllib.parse.urlencode({"_id": type_id, "fields": "name,deckBreakdown,tournamentPower"})
    data = engine._get_json(f"{MDM}/deck-types?{q}")
    dt = (data[0] if data else {}) if isinstance(data, list) else data
    bd = dt.get("deckBreakdown") or {}
    cards = bd.get("cards") or []
    names = _mdm_card_names([c["card"] for c in cards])
    owned = (collection or {}).get("cards", {})
    core, flex = [], []
    for c in cards:
        n = names.get(c["card"], {})
        v = card_view(n.get("name"), owned)
        v.update({"rarity": n.get("rarity") or v["rarity"], "usage": c.get("totalPer", 0),
                  "copies": round(c.get("avgAt", 0), 1)})
        if v["usage"] >= 80:
            core.append(v)
        elif v["usage"] >= 30:
            flex.append(v)
    return {"name": dt.get("name"), "decks_sampled": bd.get("total"), "core": core, "flex": flex}


# ---------- guides ----------
def find_guide(type_id):
    q = urllib.parse.urlencode({"category": "guide", "subCategory": "deck-type", "id": type_id,
                                "sort": "-date", "limit": 1, "fields": "title,url,date,modifiedOn"})
    found = engine._get_json(f"{MDM}/articles?{q}")
    if isinstance(found, list):
        return found[0] if found else None
    return found or None


def guide(type_id):
    """Latest masterduelmeta guide for a deck type, flattened into simple blocks:
    {"t": "h"|"p"|"li", "parts": [{"text"} | {"card"}]}, {"t": "cards"|"deck", ...}."""
    meta = find_guide(type_id)
    if not meta:
        return None
    data = engine._get_json(f"{MDM}/articles?" + urllib.parse.urlencode({"url": meta["url"]}))
    art = data[0] if isinstance(data, list) else data
    pm = art.get("parsedMarkdown") or {}
    comps = pm.get("customComponents") or {}
    blocks = []
    _flatten(pm.get("htmlTree") or [], comps, blocks)
    blocks = [b for b in blocks if b.get("t") in ("cards", "deck") or any(
        (p.get("text") or "").strip() or p.get("card") for p in b.get("parts", []))]
    names = set()
    for b in blocks:
        names.update(p["card"] for p in b.get("parts", []) if p.get("card"))
        names.update(b.get("cards", []))
        names.update(n for n, _ in b.get("main", []) + b.get("extra", []))
    db = engine.card_db()
    texts = {n: (db.get(n.lower()) or {}).get("desc", "") for n in names}
    return {"title": art.get("title"), "url": "https://www.masterduelmeta.com" + art.get("url", ""),
            "updated": art.get("modifiedOn") or art.get("date"), "blocks": blocks, "texts": texts}


_BLOCK_TAGS = {"h1": "h", "h2": "h", "h3": "h", "h4": "h", "h5": "h", "h6": "h", "p": "p", "li": "li"}


def _flatten(nodes, comps, blocks, current=None):
    for n in nodes:
        if n.get("type") == "text":
            if current is None:
                current = {"t": "p", "parts": []}
                blocks.append(current)
            current["parts"].append({"text": _unescape(n.get("content", ""))})
            continue
        if n.get("type") != "tag":
            continue
        name = n.get("name")
        if name == "component":
            comp = comps.get(str((n.get("attrs") or {}).get("id"))) or {}
            kind, props = comp.get("type"), comp.get("props") or {}
            if kind == "CardLink":
                if current is None:
                    current = {"t": "p", "parts": []}
                    blocks.append(current)
                current["parts"].append({"card": props.get("name", "").split(">")[0]})
            elif kind == "CardContainer":
                blocks.append({"t": "cards", "cards": [c["card"]["name"] for c in props.get("cards", [])]})
                current = None
            elif kind == "DeckContainer":
                blocks.append({"t": "deck", "title": props.get("skill") or "",
                               "main": [[c["card"]["name"], c.get("amount", 1)] for c in props.get("main", [])],
                               "extra": [[c["card"]["name"], c.get("amount", 1)] for c in props.get("extra", [])]})
                current = None
            elif kind == "Tab":
                blocks.append({"t": "h", "parts": [{"text": "Variant: " + str(props.get("tab", ""))}]})
                current = None
            continue
        if name in ("img", "hr", "br") or (name == "a" and "header-anchor" in str((n.get("attrs") or {}).get("class"))):
            continue
        if name in _BLOCK_TAGS:
            blk = {"t": _BLOCK_TAGS[name], "parts": []}
            blocks.append(blk)
            _flatten(n.get("children") or [], comps, blocks, blk)
            current = None
        else:  # inline (span, strong, em, a, ul, ol, div...)
            if name in ("ul", "ol", "div"):
                _flatten(n.get("children") or [], comps, blocks, None)
                current = None
            else:
                if current is None:
                    current = {"t": "p", "parts": []}
                    blocks.append(current)
                _flatten(n.get("children") or [], comps, blocks, current)


def _unescape(s):
    return (s.replace("&quot;", '"').replace("&#39;", "'").replace("&amp;", "&")
             .replace("&lt;", "<").replace("&gt;", ">").replace("&nbsp;", " "))


def guide_text(g):
    """Plain-text rendering of a flattened guide (for the AI explainer)."""
    lines = []
    for b in (g or {}).get("blocks", []):
        if b["t"] in ("h", "p", "li"):
            txt = "".join(p.get("text") or f'"{p["card"]}"' for p in b["parts"]).strip()
            lines.append(("\n## " if b["t"] == "h" else "- " if b["t"] == "li" else "") + txt)
        elif b["t"] == "cards":
            lines.append("[Cards: " + ", ".join(b["cards"]) + "]")
        elif b["t"] == "deck":
            lines.append(f"[Deck list {b['title']}: " + ", ".join(f"{n} x{a}" for n, a in b["main"] + b["extra"]) + "]")
    return "\n".join(lines)


def all_guides():
    """Every deck type with a masterduelmeta written guide (newest first, one per deck type)."""
    q = urllib.parse.urlencode({"category": "guide", "subCategory": "deck-type", "sort": "-date",
                                "limit": 500, "fields": "title,url,date,id"})
    data = engine.cached("mdm_guides", f"{MDM}/articles?{q}", 6 * 3600) or []
    seen, out = set(), []
    for a in data if isinstance(data, list) else [data]:
        tid = a.get("id")
        if not tid or tid in seen:
            continue
        seen.add(tid)
        title = a.get("title", "")
        name = title[:-6].strip() if title.lower().endswith(" guide") else title
        out.append({"type_id": tid, "name": name, "title": title, "date": a.get("date")})
    return out


# ---------- matching your own decks to deck types ----------
_sigs = None


def _mdm_all_cards():
    """masterduelmeta card _id -> game card id, for every card (cached for a week)."""
    path = os.path.join(engine.DATA_DIR, "mdm_card_ids.json")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < 7 * 86400:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    out, page = {}, 1
    while True:
        batch = engine._get_json(f"{MDM}/cards?limit=3000&page={page}&fields=gameId") or []
        for c in batch:
            if c.get("gameId"):
                out[c["_id"]] = str(c["gameId"])
        if len(batch) < 3000:
            break
        page += 1
    os.makedirs(engine.DATA_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f)
    return out


def _signatures():
    """deck type -> set of game card ids played in >=50% of its lists, minus generic staples."""
    global _sigs
    if _sigs is None:
        q = urllib.parse.urlencode({"limit": 1000, "fields": "name,deckBreakdown.cards.card,deckBreakdown.cards.totalPer"})
        types = engine.cached("mdm_deck_type_sigs", f"{MDM}/deck-types?{q}", 86400) or []
        ids = _mdm_all_cards()
        raw = {}
        for t in types:
            cards = ((t.get("deckBreakdown") or {}).get("cards")) or []
            sig = {ids[c["card"]] for c in cards if c.get("totalPer", 0) >= 50 and c.get("card") in ids}
            if sig:
                raw[t["_id"]] = (t["name"], sig)
        counts = {}
        for _, sig in raw.values():
            for cid in sig:
                counts[cid] = counts.get(cid, 0) + 1
        staple_cut = max(5, len(raw) * 0.05)  # hand traps etc. show up in many deck types
        _sigs = {}
        for tid, (name, sig) in raw.items():
            core = {c for c in sig if counts[c] <= staple_cut}
            if len(core) >= 3:
                _sigs[tid] = (name, core)
    return _sigs


def match_deck(card_ids, top=3):
    """Best matching masterduelmeta deck types for a list of game card ids."""
    mine = {str(c) for c in card_ids}
    guides = {g["type_id"]: g for g in all_guides()}
    scored = []
    for tid, (name, core) in _signatures().items():
        hit = len(mine & core)
        if hit:
            scored.append((hit / len(core), hit, tid, name))
    scored.sort(reverse=True)
    return [{"type_id": tid, "name": name, "match": round(score * 100), "shared_cards": hit,
             "has_guide": tid in guides} for score, hit, tid, name in scored[:top] if score >= 0.2]
