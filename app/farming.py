"""Crystal (gem) farming advisor: advice only, it never plays the game.

Combines your saved decks, your collection and masterduelmeta's card sources to say
which packs to target, what to craft, what you can dismantle, and how far your gems go.
"""
import datetime
import json
import os
import time
import urllib.parse

import engine
import store

# Official per-slot odds (each pack: 8 cards, 1 guaranteed Rare-or-better; buying 10 at once
# guarantees an SR+ in the 10 and a UR within 20 if the previous 10 had none).
UR_PER_10_PACKS = 2.1   # ~80 slots x 2.5% + guaranteed-SR slot upgrades
SR_PER_10_PACKS = 6.6   # ~80 slots x 7.5% + guaranteed SR


def _sources(names):
    """card name -> list of currently obtainable sources {name, type, expires, url} (cached 1 day)."""
    path = os.path.join(engine.DATA_DIR, "mdm_sources.json")
    cache = {}
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < 86400:
        with open(path, encoding="utf-8") as f:
            cache = json.load(f)
    todo = [n for n in names if n not in cache]
    for i in range(0, len(todo), 40):
        chunk = todo[i:i + 40]
        q = "&".join("name%5B%24in%5D%5B%5D=" + urllib.parse.quote(n) for n in chunk)
        for c in engine._get_json(f"{engine.MDM}/cards?{q}&limit=200&fields=name,obtain") or []:
            lst = cache.setdefault(c["name"], [])
            for o in c.get("obtain") or []:
                src = o.get("source") or {}
                if src.get("name") and not any(x["name"] == src["name"] for x in lst):
                    art = src.get("linkedArticle") or {}
                    lst.append({"name": src["name"], "type": src.get("type"), "expires": src.get("expires"),
                                "url": ("https://www.masterduelmeta.com" + art["url"]) if art.get("url") else None})
        for n in chunk:
            cache.setdefault(n, [])
    os.makedirs(engine.DATA_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cache, f)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    return {n: [s for s in cache.get(n, []) if s.get("type") and (not s.get("expires") or s["expires"] > now)]
            for n in names}


STRUCTURE_PRICE = 500   # gems per Structure Deck
STRUCTURE_LIMIT = 3     # each Structure Deck can be bought 3 times


def structure_decks():
    """Structure Decks on sale now: [{id, name, release, url, cards: [{name, rarity, amount}]}].
    The list of decks is refreshed daily; a deck's contents never change, so they are cached for good."""
    sets = engine.cached("mdm_structure_sets", f"{engine.MDM}/sets?type=Structure%20Deck&limit=200", 86400) or []
    if isinstance(sets, dict):
        sets = [sets]
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    path = os.path.join(engine.DATA_DIR, "mdm_structure_contents.json")
    contents = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            contents = json.load(f)
    changed, out = False, []
    for st in sets:
        sid, name = st.get("_id"), st.get("name") or ""
        if not sid or name == "Starting Deck" or (st.get("expires") and st["expires"] <= now):
            continue
        if sid not in contents:
            cards = engine._get_json(f"{engine.MDM}/cards?obtain.source={sid}&limit=200&fields=name,rarity,obtain") or []
            if isinstance(cards, dict):
                cards = [cards]
            lst = []
            for c in cards:
                amt = sum(o.get("amount") or 1 for o in c.get("obtain") or []
                          if ((o.get("source") or {}).get("_id") if isinstance(o.get("source"), dict) else o.get("source")) == sid)
                lst.append({"name": c["name"], "rarity": c.get("rarity"), "amount": amt or 1})
            if not lst:
                continue  # don't cache an empty answer (API hiccup)
            contents[sid] = lst
            changed = True
        art = st.get("linkedArticle") or {}
        out.append({"id": sid, "name": name, "release": st.get("release"),
                    "url": ("https://www.masterduelmeta.com" + art["url"]) if art.get("url") else None,
                    "cards": contents[sid]})
    if changed:
        os.makedirs(engine.DATA_DIR, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(contents, f)
    return out


def _structure_plan(missing, rarity):
    """For each Structure Deck, what the 1st/2nd/3rd copy would give towards your saved decks."""
    try:
        decks = structure_decks()
    except Exception:
        return []
    res = []
    for d in decks:
        left = dict(missing)
        copies = []
        for k in range(STRUCTURE_LIMIT):
            got = {r: 0 for r in engine.RARITIES}
            cards = []
            for c in d["cards"]:
                n = c["name"]
                take = min(c["amount"], left.get(n, 0))
                if take:
                    left[n] -= take
                    r = rarity.get(n) or c.get("rarity")
                    if r in got:
                        got[r] += take
                    cards.append({"name": n, "rarity": r, "copies": take})
            if not cards:
                break
            score = got["UR"] + got["SR"] / 3
            verdict = "worth it" if score >= 1 else ("maybe" if got["UR"] or got["SR"] else "low value")
            copies.append({"copy": k + 1, "got": got, "cp_saved": {r: v * 30 for r, v in got.items()},
                           "cards": cards, "verdict": verdict, "score": round(score, 2)})
        if copies:
            res.append({"name": d["name"], "url": d["url"], "release": d["release"], "price": STRUCTURE_PRICE,
                        "copies": copies})
    res.sort(key=lambda x: (-x["copies"][0]["score"], -sum(x["copies"][0]["got"].values()), x["name"]))
    return res[:8]


def plan(collection, deck=None):
    """Plan for every saved deck combined, or (deck given) just that one deck."""
    all_saved = store.saved_decks()
    if deck is not None:
        saved = [{"url": deck.get("url"), "name": (deck.get("deckType") or {}).get("name") or "Deck",
                  "author": engine.author_name(deck), "deck": deck}]
    else:
        saved = list(all_saved)
        # Your own in-game decks that still have cards you don't own count as decks you're aiming for too.
        for d in engine.my_decks(collection):
            if d.get("status") and d["status"]["missing_total"]:
                saved.append({"url": None, "name": "My deck: " + d["name"], "author": "You",
                              "deck": engine.my_deck_as_mdm(d)})
    cur = (collection or {}).get("currencies", {})
    cp_have = {"N": cur.get("cp_n", 0), "R": cur.get("cp_r", 0), "SR": cur.get("cp_sr", 0), "UR": cur.get("cp_ur", 0)}
    owned = (collection or {}).get("cards", {})
    db = engine.card_db()

    # Combined need across all saved decks: a card needed by several decks counts at its highest copy count.
    need, rarity, used_by = {}, {}, {}
    per_deck, over_limit = [], []
    for s in saved:
        a = engine.analyse(s["deck"], collection)
        per_deck.append({"url": s["url"], "name": s["name"], "author": s["author"],
                         "cards_missing": a["cards_missing"], "shortfall": a["shortfall"], "complete": a["complete"]})
        over_limit += [p for p in a["limit_problems"] if p not in over_limit]
        counts = {}
        for r in a["rows"]:
            counts[r["name"]] = counts.get(r["name"], 0) + r["need"]
            rarity[r["name"]] = r["rarity"]
            used_by.setdefault(r["name"], set()).add(s["name"])
        for n, c in counts.items():
            need[n] = max(need.get(n, 0), c)

    missing = {}
    for n, c in need.items():
        info = db.get(n.lower()) or {}
        have = (owned.get(info.get("id")) or {}).get("total", 0) if info else 0
        if c > have:
            missing[n] = c - have
    missing_by_rarity = {r: sum(v for n, v in missing.items() if rarity.get(n) == r) for r in engine.RARITIES}
    cp_cost = {r: missing_by_rarity[r] * 30 for r in engine.RARITIES}
    shortfall = {r: max(0, cp_cost[r] - cp_have[r]) for r in engine.RARITIES}
    spare = engine.spare_cp(collection, [sd["deck"] for sd in saved] + [sd["deck"] for sd in all_saved])

    # Which packs hold the most of your missing SR/UR cards.
    targets = [n for n in missing if rarity.get(n) in ("UR", "SR")]
    sources = _sources(targets) if targets else {}
    packs = {}
    for n in targets:
        for s in sources.get(n, []):
            p = packs.setdefault(s["name"], {**s, "UR": 0, "SR": 0, "cards": []})
            p[rarity[n]] += missing[n]
            p["cards"].append({"name": n, "rarity": rarity[n], "copies": missing[n]})
    # Normal packs (Master Pack) have thousands of cards, so the odds of hitting a specific one are tiny.
    weight = {"Secret Pack": 1.0, "Selection Pack": 0.9, "Normal Pack": 0.15}
    pack_list = sorted(packs.values(), key=lambda p: (-(p["UR"] * 3 + p["SR"]) * weight.get(p["type"], 0.5), p["name"]))
    pack_list = [p for p in pack_list if p["type"] not in ("Bonus Pack", "Structure Deck")][:12]
    structures = _structure_plan(missing, rarity)
    no_pack = [{"name": n, "rarity": rarity[n], "copies": missing[n]} for n in targets if not sources.get(n)]

    gems = cur.get("gems_total", 0)
    advice = _advice(shortfall, spare, gems, pack_list, missing_by_rarity, collection, structures)
    if over_limit:
        advice.insert(0, "Check the banlist before you craft. These cards are over the current limit: " + " ".join(over_limit))
    return {
        "saved_count": len(saved), "decks": per_deck, "scope": "deck" if deck is not None else "all",
        "missing_by_rarity": missing_by_rarity, "cp_cost": cp_cost, "cp_have": cp_have, "shortfall": shortfall,
        "spare": spare, "gems": gems,
        "gem_math": {"ur_per_1000": UR_PER_10_PACKS, "sr_per_1000": SR_PER_10_PACKS,
                     "ten_packs_affordable": gems // 1000},
        "packs": pack_list, "craft_only": no_pack, "advice": advice,
        "structures": structures,
    }


def _advice(shortfall, spare, gems, packs, missing, collection, structures=()):
    tips = []
    best = [d for d in structures if d["copies"][0]["verdict"] == "worth it"]
    if best:
        d = best[0]
        n = sum(1 for c in d["copies"] if c["verdict"] == "worth it")
        g = d["copies"][0]["got"]
        tips.append(f"Buy Structure Deck \"{d['name']}\" ({STRUCTURE_PRICE} gems{', ' + str(n) + ' copies' if n > 1 else ''}): "
                    f"the first copy gives {g['UR']} UR and {g['SR']} SR copies you need, guaranteed, "
                    "which beats spending the same gems on random packs.")
    for r in ("UR", "SR"):
        if shortfall[r] and spare[r]["cp"]:
            tips.append(f"Dismantling your spare {r}s (copies none of your decks need) gives {spare[r]['cp']} {r} CP "
                        f"toward the {shortfall[r]} you're short.")
    secret = [p for p in packs if p["type"] == "Secret Pack"]
    if secret:
        p = secret[0]
        tips.append(f"Secret Pack \"{p['name']}\" holds {p['UR']} UR and {p['SR']} SR copies you still need. "
                    "It's unlocked for 24 hours by pulling or crafting any SR/UR from it, so craft one card you need "
                    "from it first, then open it in 10-packs.")
    sel = [p for p in packs if p["type"] == "Selection Pack"]
    if sel:
        p = sel[0]
        exp = (p.get("expires") or "")[:10]
        tips.append(f"Selection Pack \"{p['name']}\" has {p['UR']} UR / {p['SR']} SR copies you need"
                    + (f" and leaves the shop on {exp}." if exp else "."))
    if gems >= 1000:
        tips.append(f"You can afford {gems // 1000} ten-pack(s). Always buy in 10s: only 10-pack purchases carry the "
                    "SR and UR guarantees. On average 1,000 gems gives about 2 URs and 6-7 SRs.")
    else:
        tips.append(f"You have {gems} gems, below one ten-pack (1,000). Save up rather than buying single packs, "
                    "which skip the SR/UR guarantees.")
    if missing["UR"]:
        tips.append("Crafting beats pulling for staples that sit in no current pack (listed under 'Craft only'), "
                    "and for cards you need 3 of: 90 UR CP is often cheaper than chasing a third copy.")
    dp = ((collection or {}).get("duelpass") or {})
    if dp and dp.get("grade", 0) <= 1:
        tips.append("Your Duel Pass is still at grade 1. The free track pays gems as you play ranked and events, "
                    "so a few duels a day is the steadiest free gem source.")
    tips.append("Free gems also come from Solo Mode gates, missions, events and the daily login bonus. "
                "This tool only advises: it never plays duels for you.")
    return tips
