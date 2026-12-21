<p align="center"><img src="app/icon.png" width="128" alt="Master Duel Deck Tool icon"></p>

# Master Duel Deck Tool

A deck-building helper for **Yu-Gi-Oh! Master Duel** on Windows. It reads your card collection straight from the
running game, compares it with top decks from [masterduelmeta.com](https://www.masterduelmeta.com), and tells you:

- what each deck costs you in Crafting Points (CP), after the cards you already own;
- whether each deck is legal on the current Master Duel banlist (Forbidden, Limited and Semi-Limited cards);
- which cards you can safely dismantle without breaking any of your decks;
- which packs and Structure Decks to spend your gems on;
- how a deck plays, from masterduelmeta guides and a free AI coach.

<p align="center"><img src="docs/images/deck-cost.png" width="900" alt="Cost of a masterduelmeta deck compared with your collection"></p>

Everything runs on your PC in your web browser. The tool never plays, clicks or automates anything in the game.

> Unofficial fan project. Not affiliated with or endorsed by Konami. Yu-Gi-Oh! and Master Duel are trademarks of
> their owners. Deck, guide and card data come from masterduelmeta.com and ygoprodeck.com.

---

## Contents
1. [Quick start](#quick-start)
2. [Is it safe?](#is-it-safe)
3. [The screens](#the-screens)
4. [First-time setup](#first-time-setup)
5. [How the numbers are worked out](#how-the-numbers-are-worked-out)
6. [Files and folders](#files-and-folders)
7. [Running from source and building the .exe](#running-from-source-and-building-the-exe)
8. [Troubleshooting](#troubleshooting)
9. [What goes online](#what-goes-online)
10. [Known limits](#known-limits)

---

## Quick start

**Needs:** Windows 10 or 11, and Master Duel on Steam.

1. Download **MasterDuelDeckTool.exe** from the [Releases](../../releases) page and put it in a folder of its own,
   for example `Documents\MasterDuelTool`. The tool keeps its data in that folder.
2. Start **Master Duel** and log in.
3. Double-click **MasterDuelDeckTool.exe**. A small console window opens, and your browser opens
   <http://127.0.0.1:8765>. Leave the console window open while you use the tool; close it to quit.
4. Press **Read collection from game** at the top. After about 5 seconds your gems, CP and cards appear.
5. Pick a deck from the **Meta** list on the left, or paste a masterduelmeta top-deck link into the box and
   press **Go**.

The first start downloads the card database (about 25 MB), so it takes a little longer.

---

## Is it safe?

- **Read-only.** The collection reader opens the game with read-only permission and only *reads* its memory. It
  never writes to the game, never injects code, and never talks to Konami's servers.
- **No automation.** The tool never plays, duels, opens packs or crafts for you. All advice is for you to act on
  in the game yourself.
- **Still, use it at your own risk.** Reading another program's memory may be against Master Duel's terms of
  service, even when nothing is changed.

---

## The screens

### Top bar
- **Wallet**: your free and paid gems and your N / R / SR / UR CP from the last read.
- **Dismantle**: the dismantle page (see below).
- **AI settings**: add, test, change or remove your Gemini key, and pick the model.
- **Read collection from game**: reads your collection, CP, gems and decks again.

### Left column tabs
| Tab | What it shows |
|---|---|
| **Meta** | Deck types ranked by masterduelmeta's tournament power. 📖 marks types with a written guide. Pick one to see its recent top decks. |
| **Guides** | Every deck type with a written masterduelmeta guide. |
| **My decks** | Your in-game decks. Each says "✓ Ready to duel", or what is wrong with it and how much CP it needs. |
| **Saved** | Decks you're aiming for, each with progress, plus the **🧭 Farming plan** for all of them together. |

### A masterduelmeta deck
- **☆ Save deck**: add it to Saved.
- **Export ▾**: open it on masterduelmeta, download a `.ydk` file, or copy the card list.
  *To get it into Master Duel:* on masterduelmeta use **Share → to Master Duel**. This needs your Konami card
  database account linked to Master Duel; then use "Copy from Linked Decklist" in the game.
- **Cost**: what you own, what's missing, the CP it costs per rarity, your shortfall, and whether dismantling
  spare cards would cover it.
- **Banlist**: limited cards carry a **Forbidden**, **Limited 1** or **Limited 2** tag, and a red banner lists any card
  the deck runs too many of, which can happen with lists made before a banlist update.
- **Farming plan**: what to open, buy, craft and dismantle to finish this one deck.
- **Learn the deck**: core and flex cards from masterduelmeta's usage stats, and the written guide with combo
  lines. Hover a card to read its text.
- **Ask AI**: build an opening hand, choose going first or second, ask a question, and get a step-by-step line
  from Google Gemini. Every question and answer is kept under that deck.

<p align="center"><img src="docs/images/ask-ai.png" width="900" alt="Ask AI tab with the hand builder and earlier questions"></p>

### One of your in-game decks
- A banner says whether the deck is legal and complete: 40 to 60 main deck cards, at most 15 Extra and 15 Side,
  no card over its banlist limit (Forbidden 0, Limited 1, Semi-Limited 2, all others 3), and no cards you don't own. Master Duel lets you save decks that break these rules.
- **Deck list**: cards you're missing are outlined in red, and limited cards carry their banlist tag.
- **Cost to finish**: CP needed to craft the missing cards.
- **Matching guides**: the masterduelmeta deck types closest to your deck, with their guides.
- **Ask AI**: like above, for your own list.

<p align="center"><img src="docs/images/my-deck.png" width="900" alt="An in-game deck with missing cards outlined in red"></p>

<p align="center"><img src="docs/images/banlist-check.png" width="900" alt="Banlist check on an in-game deck, listing cards over their limit"></p>

### Farming plan
For one deck (its **Farming plan** tab), or for every saved deck plus your incomplete in-game decks (top of the
**Saved** tab):
- **What to do**: the plan in plain words, starting with a warning if a deck has cards over their banlist limit.
- **Structure Decks**: those on sale, with what the 1st, 2nd and 3rd copy (500 gems each) would add, and a
  verdict: *worth it*, *maybe* or *low value*.
- **Packs**: Secret and Selection packs ranked by how many of your missing SR and UR cards they hold, with end
  dates.
- **Craft only**: cards in no pack you can open now.
- **Spare copies** you could dismantle.

<p align="center"><img src="docs/images/farming-plan.png" width="900" alt="Farming plan with advice and pack recommendations"></p>

### Dismantle page
Every card you own, with: copies by finish, prize copies, the most copies any of your decks needs, which decks
use it, how many copies are **safe to dismantle**, and the CP you'd get back. You can filter by rarity, search,
show only cards with spares, and choose whether your in-game decks are protected as well as your saved decks.

<p align="center"><img src="docs/images/dismantle.png" width="900" alt="Dismantle page showing how many copies are safe to dismantle"></p>

*The banlist check and farming plan screenshots use a made-up sample collection. The others were taken before the
banlist check was added, so they don't show its tags.*

---

## First-time setup

### Let the tool see your in-game decks
The game only loads a deck's card list once you open that deck. So, once per deck:
1. In Master Duel, open the deck in the **Deck Editor**.
2. Press **Read collection from game**.

The tool keeps that list from then on. If you later edit the deck in the game, it's marked in red as
"edited since saved" until you open it once more.

### Turn on Ask AI (free)
1. Get a free key at <https://aistudio.google.com/apikey> (any Google account).
2. In the tool press **AI settings**, paste the key, and press **Test & save**.

<p align="center"><img src="docs/images/ai-settings.png" width="480" alt="AI settings panel with a working key and the model picker"></p>

The key is stored only in `config.json` next to the tool. On Google's free tier, Google may use your questions to
improve its products, so don't type anything private.

---

## How the numbers are worked out

| Topic | Rule used |
|---|---|
| Crafting | 30 CP of the card's rarity per copy, read from the game's own crafting table. |
| Dismantling | 10 CP for a basic copy, 15 glossy, 30 royal. Prize copies (event and reward cards) can't be dismantled. |
| Owned copies | Shared across a deck: a card in both the main and side deck isn't counted twice. |
| Safe to dismantle | Copies you own, minus the most copies that any one of your saved decks, your read in-game decks, or the deck you're viewing uses. Prize copies count towards what you keep. The plainest finishes go first. |
| Combined farming plan | A card needed by several decks counts once, at its highest copy count. |
| Banlist | Master Duel's own list (not the TCG or OCG one), from masterduelmeta, refreshed daily. Copies are counted across main, extra and side. Offline, the last downloaded list is used; if there is none, the tool says the banlist wasn't checked. |
| Packs | Konami's published odds: 8 cards per pack, about 2 URs and 6 to 7 SRs per 1,000 gems. Only 10-pack purchases include the SR and UR guarantees. These are averages, not promises. |
| Structure Decks | 500 gems, fixed contents, up to 3 copies each. A copy is *worth it* if it gives at least 1 UR, or 3 SRs, that you need. |

---

## Files and folders

```
MasterDuelDeckTool.exe   the program (from Releases, or built with Build EXE.bat)
Start Deck Tool.bat      runs it from source instead (needs Python)
Build EXE.bat            builds the .exe
app\                     the web app: server, cost engine, farming advisor, AI helper, page, icon
reader\                  the read-only collection reader
config.json              your Gemini key and model (created when you save a key)
data\                    downloaded card data, your saved decks and AI history (created on first run)
output\                  collection.json (your last read) and deck_lists.json (your in-game deck lists)
```

**Keep the .exe in the same folder as these.** Your saved decks, AI history and deck lists live in `data` and
`output`, so back those folders up if you move to a new PC.

---

## Running from source and building the .exe

**Needs:** [Python 3.10 or newer](https://www.python.org/downloads/windows/) with the `py` launcher. The tool uses
only Python's standard library.

- **Run from source:** double-click **Start Deck Tool.bat** (it runs `py -3 app\app.py`).
- **Build the .exe:** double-click **Build EXE.bat**. It installs [PyInstaller](https://pyinstaller.org) and writes
  `MasterDuelDeckTool.exe` into the folder. The `build` folder it leaves behind can be deleted.

How it fits together:
- `reader\md_reader.py` finds Master Duel's in-memory copy of your account data (the game's `ClientWork` store) and
  writes `output\collection.json`. It only uses `OpenProcess` with read rights and `ReadProcessMemory`.
- `app\app.py` is a small local web server on `127.0.0.1:8765` that serves `app\index.html`.
- `app\engine.py` (costs, decks, spares), `app\farming.py` (packs, Structure Decks, gem advice), `app\learn.py`
  (guides and core cards), `app\ai.py` (Gemini) and `app\store.py` (saved decks and AI history).

---

## Troubleshooting

| Problem | What to do |
|---|---|
| "Master Duel is not running." | Start the game and log in, then press Read collection again. |
| The browser shows an old version, or "port 8765 is in use" | Close every tool console window and start it again. A new copy also asks an old one to close. If it still fails, restart your PC. |
| A deck in My decks says "Not saved yet" | Open it once in the in-game Deck Editor, then press Read collection. |
| "Deck not found" for a masterduelmeta link | Paste the full link of a single top deck (the page that shows one player's list). |
| Ask AI errors | Open AI settings and press Test saved key. Free-tier limits reset over time; a "busy" or 429 error means try again later. |
| Windows SmartScreen or antivirus warns about the .exe | The .exe isn't code-signed. Choose "More info → Run anyway" if you trust the download, or build it yourself from source. |
| Pack lists look out of date | Card data refreshes daily. Delete the `data\mdm_*` files to force a refresh. |
| Read collection fails after a game update | The reader may need adjusting for the new game version. Please open an issue with the error text. |

---

## What goes online

| Site | Why |
|---|---|
| masterduelmeta.com | Deck types, top decks, guides, the banlist, pack and Structure Deck contents. |
| db.ygoprodeck.com | Card names, texts and images, to match game card IDs to names. |
| generativelanguage.googleapis.com | Only when you use Ask AI: your question, the hand and the deck list. |

Your collection, gems and decks stay on your PC. The only thing sent anywhere is what Ask AI needs to answer.

---

## Known limits

- The banlist check covers the standard Master Duel list. Events with their own card restrictions aren't checked.
- The banlist check was added after v1.0.0. A v1.0.0 `.exe` doesn't have it: use a newer release, run from source,
  or rebuild with **Build EXE.bat**.
- Costs, farming and dismantling use each deck list as written, including copies over the banlist limit.
- Pack advice uses masterduelmeta's list of where each card can be found, so a brand-new pack may be missing
  for a day or two.
- After a big game update the reader may need adjusting.
