"""Data sources and deck cost engine. Standard library only."""
import json
import os
import time
import urllib.parse
import urllib.request

import sys as _sys
FROZEN = getattr(_sys, "frozen", False)  # running as the packaged .exe
# Data, output and config.json live next to the .exe (or in the tool folder when run from source).
ROOT = os.path.dirname(os.path.abspath(_sys.executable)) if FROZEN else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
COLLECTION_PATH = os.path.join(ROOT, "output", "collection.json")
MDM = "https://www.masterduelmeta.com/api/v1"
YGO_ALL = "https://db.ygoprodeck.com/api/v7/cardinfo.php?misc=yes"
UA = {"User-Agent": "MasterDuelDeckTool/0.1 (personal use)"}
RARITIES = ["UR", "SR", "R", "N"]
RARITY_SHORT = {"Ultra Rare": "UR", "Super Rare": "SR", "Rare": "R", "Common": "N", "Normal": "N"}
RARITY_NUM = {"N": "1", "R": "2", "SR": "3", "UR": "4"}
MAX_COPIES = 3


def _get_json(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read().decode("utf-8").strip()
    return json.loads(body) if body else None


def cached(name, url, max_age):
    """Fetch url as JSON, caching it in data/<name>.json for max_age seconds."""
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, name + ".json")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    data = _get_json(url, timeout=180)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return data


# ---------- card database (name <-> game card id) ----------
_cards = None
_by_id = {}


def card_db():
    """name(lower) -> {id, name, md_rarity}. Game card IDs are Konami database IDs."""
    global _cards
    if _cards is None:
        raw = cached("ygoprodeck_cards", YGO_ALL, 7 * 86400)["data"]
        _cards = {}
        for c in raw:
            misc = (c.get("misc_info") or [{}])[0]
            kid = misc.get("konami_id")
            if kid:
                _by_id[str(kid)] = c["name"]
                _cards[c["name"].lower()] = {"id": str(kid), "name": c["name"],
                                             "md_rarity": misc.get("md_rarity"),
                                             "desc": c.get("desc", ""),
                                             "passcode": c["id"],
                                             "image": f"https://images.ygoprodeck.com/images/cards_small/{c['id']}.jpg"}
    return _cards


# ---------- banlist (Master Duel's own Forbidden & Limited list, via masterduelmeta) ----------
BANLIST_MAX_AGE = 86400
LIMIT_NAMES = {0: "Forbidden", 1: "Limited", 2: "Semi-Limited"}
_banlist, _banlist_retry = None, 0


def _name_key(name):
    """Letters and digits only: the two sites punctuate some names differently (Maliss <P> / Maliss P)."""
    return "".join(ch for ch in name.lower() if ch.isalnum())


def _parse_banlist(cards):
    """masterduelmeta cards -> {name key: copies allowed}, for cards allowed fewer than 3 copies."""
    out = {}
    for c in cards or []:
        status = c.get("banStatus") or ""
        if status == "Forbidden":
            out[_name_key(c["name"])] = 0
        elif status.startswith("Limited ") and status[8:].isdigit():
            out[_name_key(c["name"])] = int(status[8:])
    return out


def banlist():
    """{name key: copies allowed}, refreshed daily. If the site can't be reached the last downloaded
    list is used; with no list at all this returns None, meaning limits could not be checked."""
    global _banlist, _banlist_retry
    if time.time() < _banlist_retry:
        return _banlist
    path = os.path.join(DATA_DIR, "mdm_banlist.json")
    try:
        with open(path, encoding="utf-8") as f:
            _banlist = json.load(f) or None
        fresh = time.time() - os.path.getmtime(path) < BANLIST_MAX_AGE
    except (OSError, ValueError):
        fresh = False
    if not (fresh and _banlist):
        q = urllib.parse.urlencode({"banStatus[$in]": "Forbidden,Limited 1,Limited 2", "limit": 1000,
                                    "fields": "name,banStatus"})
        try:
            new = _parse_banlist(_get_json(f"{MDM}/cards?{q}", timeout=20))
            if new:  # never replace a good list with an empty answer
                _banlist = new
                os.makedirs(DATA_DIR, exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(new, f, ensure_ascii=False)
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            pass
    _banlist_retry = time.time() + 300  # look at the file or site again in 5 minutes
    return _banlist


def copy_limit(name):
    """Most copies of a card a deck may have across main, extra and side."""
    return min(MAX_COPIES, (banlist() or {}).get(_name_key(name), MAX_COPIES))


def limit_problems(counts):
    """{card name: copies in the deck} -> a message for each card over its copy limit."""
    out = []
    for name, n in counts.items():
        limit = copy_limit(name)
        if n <= limit:
            continue
        if limit == 0:
            out.append(f"{name}: Forbidden on the Master Duel banlist, so it can't be used ({n} in this deck).")
        else:
            why = f"{LIMIT_NAMES[limit]} on the Master Duel banlist, " if limit in LIMIT_NAMES else ""
            out.append(f"{name}: {why}{n} copies, the most allowed is {limit}.")
    return out


# ---------- masterduelmeta ----------
def deck_types():
    q = urllib.parse.urlencode({"limit": 60, "sort": "-tournamentPower",
                                "fields": "_id,name,tier,tournamentPower,popRank,masterPopRank"})
    data = cached("mdm_deck_types", f"{MDM}/deck-types?{q}", 6 * 3600)
    return [d for d in data if d.get("tournamentPower")]


def top_decks(deck_type_id, limit=20):
    q = urllib.parse.urlencode({"deckType": deck_type_id, "limit": limit, "sort": "-created",
                                "fields": "_id,url,created,author,rankedType,tournamentType,"
                                          "customTournamentName,tournamentPlacement,srPrice,urPrice"})
    data = _get_json(f"{MDM}/top-decks?{q}")
    data = data if isinstance(data, list) else [data]
    for d in data:  # normalise for the page: author can be an object or plain text
        d["author_name"], d["event"] = author_name(d), event_name(d)
    return data


def norm_url(url):
    """masterduelmeta deck link or path -> the path the API uses (e.g. /master-v/.../coprn/)."""
    url = url.strip()
    path = urllib.parse.urlparse(url).path if url.startswith("http") else url
    # Links copied from the browser are percent-encoded (e.g. emoji or symbols in user names);
    # the API stores the plain text, so decode first.
    path = urllib.parse.unquote(path)
    path = path.replace("/top-decks", "", 1) if path.startswith("/top-decks/") else path
    return path if path.endswith("/") else path + "/"


def deck_by_url(url):
    path = norm_url(url)
    data = _get_json(f"{MDM}/top-decks?" + urllib.parse.urlencode({"url": path}))
    data = data if isinstance(data, list) else [data]
    data = [d for d in data if d]
    if not data:
        # Fall back to the short deck code at the end of the link (e.g. .../7T5xU/).
        code = path.rstrip("/").rsplit("/", 1)[-1]
        if code and code.isalnum():
            found = _get_json(f"{MDM}/top-decks?" + urllib.parse.urlencode({"url[$regex]": "/" + code + "/$"}) + "&limit=1")
            data = [d for d in (found if isinstance(found, list) else [found]) if d]
    if not data:
        raise ValueError("Deck not found on masterduelmeta: " + url)
    return data[0]


# ---------- collection ----------
def load_collection():
    if not os.path.exists(COLLECTION_PATH):
        return None
    with open(COLLECTION_PATH, encoding="utf-8") as f:
        c = json.load(f)
    cur = c.get("currencies") or {}
    for k, v in list(cur.items()):
        try:
            cur[k] = int(v)
        except (TypeError, ValueError):
            cur[k] = 0
    # Older reads glued the gem strings together ("605" + "6" = "6056"), so always recompute the total.
    cur["gems_total"] = cur.get("gems_free", 0) + cur.get("gems_paid", 0)
    c["currencies"] = cur
    return c


def refresh_collection():
    import subprocess
    import sys
    # The reader runs as its own process: from source via Python, in the .exe via a hidden switch.
    cmd = [sys.executable, "--read-collection"] if FROZEN else [sys.executable, os.path.join(ROOT, "reader", "md_reader.py")]
    out = subprocess.run(cmd + ["--out", os.path.dirname(COLLECTION_PATH)], capture_output=True, text=True, timeout=120,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if out.returncode != 0:
        raise RuntimeError((out.stdout + out.stderr).strip()[-800:])
    return load_collection()


def author_name(deck):
    a = deck.get("author")
    return a.get("username") if isinstance(a, dict) else (a or "?")


def event_name(deck):
    """Ranked tier (e.g. Master I) or tournament name and placement."""
    if isinstance(deck.get("rankedType"), dict):
        return deck["rankedType"].get("name")
    t = deck.get("customTournamentName") or (deck.get("tournamentType") or {}).get("name") or ""
    place = deck.get("tournamentPlacement")
    return f"{t.strip()} ({place})" if place else t.strip()


# ---------- cost engine ----------
def analyse(deck, collection):
    db = card_db()
    owned = (collection or {}).get("cards", {})
    cur = (collection or {}).get("currencies", {})
    cp_have = {"N": cur.get("cp_n", 0), "R": cur.get("cp_r", 0),
               "SR": cur.get("cp_sr", 0), "UR": cur.get("cp_ur", 0)}

    rows, need_by_rarity, unmatched = [], {r: 0 for r in RARITIES}, 0
    have_left = {}  # copies not yet allocated, so a card in main + side isn't counted twice
    for section in ("main", "extra", "side"):
        for entry in deck.get(section) or []:
            card = entry["card"]
            info = db.get(card["name"].lower())
            cid = info["id"] if info else None
            key = cid or card["name"]
            if key not in have_left:
                have_left[key] = (owned.get(cid) or {}).get("total", 0) if cid else 0
            have = min(have_left[key], entry["amount"])
            have_left[key] -= have
            missing = entry["amount"] - have
            rarity = card.get("rarity") or (info or {}).get("md_rarity")
            rarity = RARITY_SHORT.get(rarity, rarity)
            if missing and not info:
                unmatched += missing
            if missing and rarity in need_by_rarity:
                need_by_rarity[rarity] += missing
            rows.append({"section": section, "name": card["name"], "id": cid,
                         "rarity": rarity, "need": entry["amount"], "have": have,
                         "missing": missing, "matched": bool(info), "limit": copy_limit(card["name"]),
                         "image": (info or {}).get("image")})

    totals = {}
    for r in rows:
        totals[r["name"]] = totals.get(r["name"], 0) + r["need"]

    cp_cost = {r: need_by_rarity[r] * 30 for r in RARITIES}
    shortfall = {r: max(0, cp_cost[r] - cp_have[r]) for r in RARITIES}
    import store  # local import: store imports engine
    spare = spare_cp(collection, [deck] + [sd["deck"] for sd in store.saved_decks()])
    after_dismantle = {r: max(0, shortfall[r] - spare[r]["cp"]) for r in RARITIES}
    return {
        "deck": {"name": (deck.get("deckType") or {}).get("name"), "url": deck.get("url"),
                 "type_id": (deck.get("deckType") or {}).get("_id"),
                 "author": author_name(deck), "created": deck.get("created"),
                 "rank": event_name(deck)},
        "cards_missing": need_by_rarity,
        "cp_cost": cp_cost,
        "cp_have": cp_have,
        "shortfall": shortfall,
        "spare": spare,
        "shortfall_after_dismantle": after_dismantle,
        "complete": not any(shortfall.values()),
        "unmatched_missing": unmatched,
        "limit_problems": limit_problems(totals),
        "banlist_checked": banlist() is not None,
        "rows": rows,
    }


def deck_requirements(collection, mdm_decks=(), include_own=True, used_by=None):
    """Copies of each card (game id) that your decks need: the most any one deck uses, across your own
    in-game decks (those whose card lists have been read) and the given masterduelmeta decks.
    mdm_decks items are decks or (label, deck) pairs. If used_by is a dict it is filled with
    {cid: [(deck label, copies), ...]}. Returns (need {cid: copies}, own decks without card lists [names])."""
    need, unknown = {}, []

    def add(label, counts):
        for cid, n in counts.items():
            n = min(n, MAX_COPIES)
            need[cid] = max(need.get(cid, 0), n)
            if used_by is not None:
                used_by.setdefault(cid, []).append((label, n))

    if include_own:
        for d in ((collection or {}).get("decks") or {}).values():
            if not d.get("cards"):
                unknown.append(d.get("name") or "Deck")
                continue
            if d.get("outdated"):
                unknown.append((d.get("name") or "Deck") + " (edited since its list was read)")
            counts = {}
            for ids in d["cards"].values():
                for cid in ids:
                    counts[str(cid)] = counts.get(str(cid), 0) + 1
            add("My deck: " + (d.get("name") or "Deck"), counts)
    db = card_db()
    for item in mdm_decks:
        label, deck = item if isinstance(item, tuple) else ((item.get("deckType") or {}).get("name") or "Deck", item)
        counts = {}
        for sec in ("main", "extra", "side"):
            for e in deck.get(sec) or []:
                info = db.get(((e.get("card") or {}).get("name") or "").lower())
                if info:
                    counts[info["id"]] = counts.get(info["id"], 0) + e.get("amount", 1)
        add(label, counts)
    return need, unknown


def dismantle_report(collection, include_own=True):
    """Every card you own: copies by finish, the most any of your decks needs, and how many copies
    are safe to dismantle (plainest finishes first) without leaving any of those decks short."""
    import store  # local import: store imports engine
    value = {"basic": 10, "glossy": 15, "royal": 30}
    labelled = [("Saved: " + (sd.get("name") or "Deck") + (f" ({sd['author']})" if sd.get("author") else ""), sd["deck"])
                for sd in store.saved_decks()]
    used_by = {}
    need, unknown = deck_requirements(collection, labelled, include_own, used_by)
    db = card_db()
    rows, totals = [], {r: {"cp": 0, "copies": 0} for r in RARITIES}
    for cid, c in ((collection or {}).get("cards") or {}).items():
        if not c.get("total"):
            continue
        r = c.get("rarity")
        name = _by_id.get(cid, f"Unknown card {cid}")
        info = db.get(name.lower()) or {}
        prize = c.get("prize_basic", 0) + c.get("prize_glossy", 0) + c.get("prize_royal", 0)
        keep_left = max(0, need.get(cid, 0) - prize)
        dis, cp = {}, 0
        for fin in ("royal", "glossy", "basic"):
            n = c.get(fin, 0)
            kept = min(n, keep_left)
            keep_left -= kept
            if n - kept:
                dis[fin] = n - kept
                cp += (n - kept) * value[fin]
        n_dis = sum(dis.values())
        if r in totals and n_dis:
            totals[r]["cp"] += cp
            totals[r]["copies"] += n_dis
        rows.append({"id": cid, "name": name, "rarity": r, "image": info.get("image"),
                     "basic": c.get("basic", 0), "glossy": c.get("glossy", 0), "royal": c.get("royal", 0),
                     "prize": prize, "total": c.get("total", 0), "need": need.get(cid, 0),
                     "used_by": [{"deck": lbl, "copies": n} for lbl, n in sorted(used_by.get(cid, []), key=lambda x: -x[1])],
                     "dismantle": n_dis, "dismantle_finish": dis, "cp": cp})
    order = {r: i for i, r in enumerate(RARITIES)}
    rows.sort(key=lambda x: (order.get(x["rarity"], 9), -x["cp"], x["name"]))
    own = (collection or {}).get("decks") or {}
    return {"rows": rows, "totals": totals, "unchecked_decks": unknown if include_own else [],
            "saved_count": len(labelled), "own_checked": sum(1 for d in own.values() if d.get("cards")) if include_own else 0,
            "include_own": include_own}


def spare_cp(collection, mdm_decks=()):
    """CP you could get by dismantling copies that none of your decks need, so dismantling them can't leave
    any deck invalid. A card's 'needed' count is the most any one of your in-game decks or the given
    masterduelmeta decks (saved decks, the deck being viewed) uses. Prize copies can't be dismantled, so they
    count towards what you keep. The plainest finishes are dismantled first."""
    value = {"basic": 10, "glossy": 15, "royal": 30}  # matches $.Craft.exchange_rate_list
    need, unknown = deck_requirements(collection, mdm_decks)
    out = {r: {"cp": 0, "copies": 0, "cards": []} for r in RARITIES}
    for cid, c in ((collection or {}).get("cards") or {}).items():
        r = c.get("rarity")
        if r not in out:
            continue
        keep = min(need.get(str(cid), 0), MAX_COPIES)
        prize = c.get("prize_basic", 0) + c.get("prize_glossy", 0) + c.get("prize_royal", 0)
        keep_left = max(0, keep - prize)
        extra_cp, extra_n = 0, 0
        for fin in ("royal", "glossy", "basic"):
            n = c.get(fin, 0)
            kept = min(n, keep_left)
            keep_left -= kept
            dis = n - kept
            if dis:
                extra_cp += dis * value[fin]
                extra_n += dis
        if extra_n:
            out[r]["cp"] += extra_cp
            out[r]["copies"] += extra_n
            out[r]["cards"].append({"id": cid, "name": _by_id.get(cid, f"card {cid}"), "copies": extra_n,
                                    "cp": extra_cp, "in_decks": need.get(str(cid), 0)})
    for r in out:
        out[r]["cards"].sort(key=lambda x: -x["cp"])
    out["unchecked_decks"] = unknown
    return out


def card_by_id(cid):
    """Game card id -> card info (name, rarity, image, text)."""
    card_db()
    name = _by_id.get(str(cid))
    return dict(card_db()[name.lower()], name=name) if name else {"id": str(cid), "name": f"Unknown card {cid}"}


def my_decks(collection):
    """Your decks with card names, plus how many copies you own of each (decks use owned cards)."""
    out = []
    for did, d in ((collection or {}).get("decks") or {}).items():
        entry = {"id": did, "name": d.get("name") or f"Deck {did}", "edited": d.get("edited"),
                 "loaded": bool(d.get("cards")), "from_earlier_read": d.get("from_earlier_read", False),
                 "outdated": d.get("outdated", False), "read_at": d.get("read_at")}
        if d.get("cards"):
            secs = {}
            for sec, ids in d["cards"].items():
                counts = {}
                for cid in ids:
                    counts[str(cid)] = counts.get(str(cid), 0) + 1
                secs[sec] = [{"id": cid, "amount": n, **{k: v for k, v in card_by_id(cid).items()
                                                         if k in ("name", "md_rarity", "image", "desc")}}
                             for cid, n in counts.items()]
                for c in secs[sec]:
                    c["limit"] = copy_limit(c["name"])
            entry["cards"] = secs
            entry["size"] = {sec: sum(c["amount"] for c in v) for sec, v in secs.items()}
            entry["status"], entry["analysis"] = my_deck_status(collection, entry)
        out.append(entry)
    out.sort(key=lambda d: -(d.get("edited") or 0))
    return out


def my_deck_as_mdm(entry):
    """One of your in-game decks in masterduelmeta's deck shape, so the cost tools can use it."""
    fake = {sec: [{"card": {"name": c["name"], "rarity": c.get("md_rarity")}, "amount": c["amount"]}
                  for c in entry["cards"].get(sec) or []] for sec in ("main", "extra", "side")}
    fake["deckType"] = {"name": entry["name"]}
    fake["author"] = "You"
    return fake


def my_deck_status(collection, entry):
    """Is one of your in-game decks legal, which cards you don't own yet, and what finishing it costs.
    Master Duel lets you save decks with cards you don't own or the wrong number of cards."""
    size = entry["size"]
    problems = []
    main, extra, side = size.get("main", 0), size.get("extra", 0), size.get("side", 0)
    if main < 40:
        problems.append(f"Main deck has {main} cards; it needs at least 40 ({40 - main} more).")
    elif main > 60:
        problems.append(f"Main deck has {main} cards; the most allowed is 60.")
    if extra > 15:
        problems.append(f"Extra deck has {extra} cards; the most allowed is 15.")
    if side > 15:
        problems.append(f"Side deck has {side} cards; the most allowed is 15.")
    a = analyse(my_deck_as_mdm(entry), collection)
    problems += a["limit_problems"]
    a["deck"]["rank"] = "your in-game deck"
    missing_total = sum(a["cards_missing"].values()) + a.get("unmatched_missing", 0)
    if missing_total:
        problems.append(f"{missing_total} card(s) in it you don't own yet.")
    status = {"valid": not problems, "problems": problems, "cards_missing": a["cards_missing"],
              "missing_total": missing_total, "shortfall": a["shortfall"], "can_finish_now": a["complete"],
              "banlist_checked": a["banlist_checked"]}
    return status, a


def ydk(cards_by_section, title="Deck"):
    """YDK text (the common deck file format) from {"main": [names...], "extra": [...], "side": [...]}."""
    db = card_db()
    lines, missing = [f"#created by Master Duel Deck Tool ({title})"], []
    for sec, header in (("main", "#main"), ("extra", "#extra"), ("side", "!side")):
        lines.append(header)
        for name in cards_by_section.get(sec, []):
            info = db.get(name.lower())
            if info and info.get("passcode"):
                lines.append(str(info["passcode"]))
            else:
                missing.append(name)
    return "\n".join(lines) + "\n", missing


def deck_names(deck):
    """masterduelmeta deck -> {"main": [name per copy], ...}"""
    return {sec: [e["card"]["name"] for e in deck.get(sec) or [] for _ in range(e["amount"])]
            for sec in ("main", "extra", "side")}
