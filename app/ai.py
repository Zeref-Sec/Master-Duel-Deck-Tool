"""AI explainer using Google's Gemini API free tier (standard library only).

Setup: get a free API key at https://aistudio.google.com/apikey and paste it into the
Ask AI tab (saved locally in config.json), or set the GEMINI_API_KEY environment variable.
Note: on Google's free tier, prompts and answers may be used by Google to improve its products.
"""
import json
import os
import urllib.error
import urllib.request

import engine
import learn

CONFIG_PATH = os.path.join(engine.ROOT, "config.json")
DEFAULT_MODEL = "gemini-3.8-flash"
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

RULES = """You are a patient Yu-Gi-Oh! Master Duel coach helping a player learn a deck (often a returning player who has been away from the game).

How to answer:
- Work from the decklist, the card texts and the deck guide provided. Card text is the source of truth; if the guide and the card text disagree, follow the card text and say so.
- When asked about a hand, give a concrete line step by step: number each action, name the exact card and effect used, and say what it searches, summons or sends. Track once-per-turn limits and summoning locks.
- Say what the end board is and which disruptions it gives.
- Point out where common hand traps (Ash Blossom, Maxx "C", Nibiru, Infinite Impermanence, Droll & Lock Bird, Ghost Ogre and the like) hurt the line most, and what to do if you get hit.
- Only use cards that are in the decklist or the player's hand. If a hand cannot do much, say so honestly and give the best fallback.
- If you are unsure about a ruling, say that you are unsure instead of guessing.
- Write in plain English for someone still learning. Keep it tight: no long preamble.
- This is advice for the player to carry out themselves. Never offer to play or automate the game."""


def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1)


def save_api_key(key):
    cfg = load_config()
    if key and key.strip():
        cfg["gemini_api_key"] = key.strip()
    else:
        cfg.pop("gemini_api_key", None)
    _save_config(cfg)


def save_model(model):
    cfg = load_config()
    cfg["gemini_model"] = model.strip() or DEFAULT_MODEL
    _save_config(cfg)


def _key():
    return os.environ.get("GEMINI_API_KEY") or load_config().get("gemini_api_key")


def status():
    cfg, key = load_config(), _key()
    return {"configured": bool(key),
            "source": "environment variable" if os.environ.get("GEMINI_API_KEY") else ("config.json" if key else None),
            "key_hint": ("…" + key[-4:]) if key else None,
            "model": cfg.get("gemini_model", DEFAULT_MODEL)}


def test_key(key=None):
    """Check a key (the given one, or the saved one) by listing the models it can use."""
    key = (key or "").strip() or _key()
    if not key:
        return {"ok": False, "error": "No key to test."}
    req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000",
                                 headers={"x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            pass
        return {"ok": False, "error": f"Google rejected the key ({e.code}): {detail}"}
    except urllib.error.URLError as e:
        return {"ok": False, "error": f"Couldn't reach Google: {e.reason}"}
    models = sorted(m["name"].split("/", 1)[-1] for m in data.get("models", [])
                    if "generateContent" in (m.get("supportedGenerationMethods") or [])
                    and m["name"].split("/", 1)[-1].startswith("gemini"))
    current = load_config().get("gemini_model", DEFAULT_MODEL)
    return {"ok": True, "models": models, "model_available": current in models, "model": current}


def deck_context(cards, type_id):
    """cards: list of (section, name, amount)."""
    db = engine.card_db()
    lines, seen = [], set()
    for section in ("main", "extra", "side"):
        sec = [(n, a) for s, n, a in cards if s == section]
        if sec:
            lines.append(f"\n### {section.title()} deck")
            lines += [f"- {n} x{a}" for n, a in sec]
    lines.append("\n### Card texts")
    for _, name, _ in cards:
        if name in seen:
            continue
        seen.add(name)
        lines.append(f"\n[{name}]\n" + (db.get(name.lower()) or {}).get("desc", "(text not found)"))
    g = learn.guide(type_id) if type_id else None
    if g:
        lines.append(f"\n### Deck guide: {g['title']} (masterduelmeta.com)\n" + learn.guide_text(g))
    else:
        lines.append("\n(No written guide is available for this deck; rely on the card texts.)")
    return "\n".join(lines)


def explain(deck_name, cards, type_id, hand, going, question):
    cfg = load_config()
    key = _key()
    if not key:
        raise RuntimeError("No Gemini API key yet. Get a free one at aistudio.google.com/apikey "
                           "and paste it into AI settings (top right).")
    model = cfg.get("gemini_model", DEFAULT_MODEL)
    ask = []
    if hand:
        ask.append("My opening hand: " + ", ".join(hand) + ".")
    if going:
        ask.append(f"I am going {going}.")
    ask.append((question or "").strip() or "What is the best line with this hand, and what should I watch out for?")

    body = {
        "systemInstruction": {"parts": [{"text": RULES}]},
        "contents": [{"role": "user", "parts": [
            {"text": f"## Deck: {deck_name}\n{deck_context(cards, type_id)}"},
            {"text": "\n".join(ask)},
        ]}],
        "generationConfig": {"thinkingConfig": {"thinkingLevel": "high"}, "maxOutputTokens": 16000},
    }
    req = urllib.request.Request(API.format(model=model), data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            pass
        if e.code in (400, 403) and "key" in detail.lower():
            raise RuntimeError("Gemini rejected the API key. Check it at aistudio.google.com/apikey.")
        if e.code == 429:
            raise RuntimeError("Gemini free-tier limit reached. Wait a minute (or until tomorrow for the daily limit).")
        if e.code == 404:
            raise RuntimeError(f"Gemini model '{model}' not found. Pick another model in AI settings (top right).")
        raise RuntimeError(f"Gemini error {e.code}: {detail}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Couldn't reach Gemini: {e.reason}")

    cands = data.get("candidates") or []
    if not cands:
        reason = (data.get("promptFeedback") or {}).get("blockReason", "no answer returned")
        raise RuntimeError(f"Gemini didn't answer ({reason}). Try rephrasing.")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if not text:
        raise RuntimeError(f"Gemini returned an empty answer ({cands[0].get('finishReason')}).")
    u = data.get("usageMetadata") or {}
    return {"answer": text, "model": data.get("modelVersion", model),
            "usage": {"input": u.get("promptTokenCount", 0), "cached": u.get("cachedContentTokenCount", 0),
                      "output": u.get("candidatesTokenCount", 0)}}
