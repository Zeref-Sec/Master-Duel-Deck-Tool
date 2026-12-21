"""
Master Duel Deck Tool - local web app.

Run:  py -3 app\\app.py      then open http://127.0.0.1:8765 (opens automatically)
Everything runs on your PC. The collection comes from reader\\md_reader.py (read-only).
"""
import json
import os
import sys
import threading
import traceback
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine  # noqa: E402
import learn  # noqa: E402
import store  # noqa: E402
import farming  # noqa: E402

HOST, PORT = "127.0.0.1", 8765
VERSION = 6
INDEX = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "index.html")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json", filename=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path == "/":
                with open(INDEX, "rb") as f:
                    return self._send(200, f.read(), "text/html")
            if u.path == "/api/version":
                return self._send(200, {"version": VERSION})
            if u.path == "/api/collection":
                c = engine.load_collection()
                return self._send(200, c and {k: v for k, v in c.items() if k != "cards"} or {})
            if u.path == "/api/decktypes":
                return self._send(200, engine.deck_types())
            if u.path == "/api/decks":
                return self._send(200, engine.top_decks(q["type"]))
            if u.path == "/api/analyse":
                saved = store.saved_deck(q["url"]) or store.saved_deck(engine.norm_url(q["url"]))
                try:
                    deck = engine.deck_by_url(q["url"])
                except Exception:
                    if not saved:
                        raise
                    deck = saved["deck"]  # offline: use the copy saved with the deck
                a = engine.analyse(deck, engine.load_collection())
                a["saved"] = bool(saved)
                return self._send(200, a)
            if u.path == "/api/saved":
                c = engine.load_collection()
                out = []
                for d in store.saved_decks():
                    a = engine.analyse(d["deck"], c)
                    out.append({k: d[k] for k in ("url", "name", "author", "event", "saved_at")} |
                               {"cards_missing": a["cards_missing"], "shortfall": a["shortfall"], "complete": a["complete"],
                                "limit_problems": a["limit_problems"]})
                return self._send(200, out)
            if u.path == "/api/dismantle":
                return self._send(200, engine.dismantle_report(engine.load_collection(), q.get("own", "1") != "0"))
            if u.path == "/api/farming":
                deck = None
                if q.get("url"):
                    saved = store.saved_deck(q["url"]) or store.saved_deck(engine.norm_url(q["url"]))
                    try:
                        deck = engine.deck_by_url(q["url"])
                    except Exception:
                        if not saved:
                            raise
                        deck = saved["deck"]
                return self._send(200, farming.plan(engine.load_collection(), deck))
            if u.path == "/api/ai_history":
                return self._send(200, store.history(q.get("key")))
            if u.path == "/api/ydk":
                if q.get("mydeck"):
                    d = next(x for x in engine.my_decks(engine.load_collection()) if x["id"] == q["mydeck"])
                    names = {sec: [c["name"] for c in lst for _ in range(c["amount"])] for sec, lst in d["cards"].items()}
                    title = d["name"]
                else:
                    saved = store.saved_deck(q["url"])
                    try:
                        deck = engine.deck_by_url(q["url"])
                    except Exception:
                        if not saved:
                            raise
                        deck = saved["deck"]
                    names, title = engine.deck_names(deck), (deck.get("deckType") or {}).get("name", "Deck")
                text, missing = engine.ydk(names, title)
                safe = "".join(ch for ch in title if ch.isalnum() or ch in " -_").strip() or "deck"
                return self._send(200, text.encode("utf-8"), "text/plain", filename=safe + ".ydk")
            if u.path == "/api/mydecks":
                return self._send(200, engine.my_decks(engine.load_collection()))
            if u.path == "/api/match":
                deck = next((d for d in engine.my_decks(engine.load_collection()) if d["id"] == q["id"]), None)
                if not deck or not deck.get("cards"):
                    return self._send(200, [])
                ids = [c["id"] for sec in deck["cards"].values() for c in sec]
                return self._send(200, learn.match_deck(ids))
            if u.path == "/api/ai_status":
                import ai
                return self._send(200, ai.status())
            if u.path == "/api/guides":
                return self._send(200, learn.all_guides())
            if u.path == "/api/learn":
                return self._send(200, {"stats": learn.deck_type_stats(q["type"], engine.load_collection()),
                                        "guide": learn.guide(q["type"])})
            self._send(404, {"error": "not found"})
        except Exception as e:  # report errors to the page
            traceback.print_exc()
            self._send(500, {"error": str(e)})

    def do_POST(self):
        if self.path == "/api/shutdown":  # lets a newer copy of the tool replace this one
            self._send(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if self.path == "/api/refresh":
            try:
                c = engine.refresh_collection()
                return self._send(200, {k: v for k, v in c.items() if k != "cards"})
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if self.path in ("/api/saved", "/api/ai_history_delete"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n) or b"{}")
                if self.path == "/api/ai_history_delete":
                    store.delete_history(body["id"])
                    return self._send(200, {"ok": True})
                if body.get("remove"):
                    store.unsave_deck(body["url"])
                    return self._send(200, {"saved": False})
                store.save_deck(body["url"])
                return self._send(200, {"saved": True})
            except Exception as e:
                traceback.print_exc()
                return self._send(500, {"error": str(e)})
        if self.path in ("/api/ai_key", "/api/ai_test", "/api/ai_model"):
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
            import ai
            if self.path == "/api/ai_test":
                return self._send(200, ai.test_key(body.get("key")))
            if self.path == "/api/ai_model":
                ai.save_model(body.get("model", ""))
            else:
                ai.save_api_key(body.get("key", ""))
            return self._send(200, ai.status())
        if self.path == "/api/ask":
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n) or b"{}")
                import ai
                key = ("my:" + body["mydeck"]) if body.get("mydeck") else engine.norm_url(body.get("url", ""))
                if body.get("mydeck"):  # one of your own decks
                    deck = next(d for d in engine.my_decks(engine.load_collection()) if d["id"] == body["mydeck"])
                    cards = [(sec, c["name"], c["amount"]) for sec, lst in deck["cards"].items() for c in lst]
                    name, type_id = deck["name"], body.get("type_id")
                else:  # a masterduelmeta deck
                    saved = store.saved_deck(key)
                    try:
                        deck = engine.deck_by_url(body["url"])
                    except Exception:
                        if not saved:
                            raise
                        deck = saved["deck"]
                    cards = [(sec, e["card"]["name"], e["amount"]) for sec in ("main", "extra", "side")
                             for e in deck.get(sec) or []]
                    name, type_id = (deck.get("deckType") or {}).get("name", "Deck"), (deck.get("deckType") or {}).get("_id")
                r = ai.explain(name, cards, type_id, body.get("hand") or [],
                               body.get("going") or "", body.get("question") or "")
                h = store.add_history({"key": key, "deck_name": name, "hand": body.get("hand") or [],
                                       "going": body.get("going") or "", "question": body.get("question") or "",
                                       "answer": r["answer"], "model": r["model"]})
                return self._send(200, dict(r, history=h))
            except Exception as e:
                traceback.print_exc()
                return self._send(500, {"error": str(e)})
        self._send(404, {"error": "not found"})


class ExclusiveServer(ThreadingHTTPServer):
    """Refuses to share the port with another copy (SO_REUSEADDR off, exclusive on Windows)."""
    # Windows: SO_REUSEADDR lets two servers share a port, so turn it off there.
    # Elsewhere keep it, or a quick restart fails while the old socket sits in TIME_WAIT.
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        import socket
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    print("Loading card database (first run downloads ~25 MB)...", flush=True)
    engine.card_db()
    import time
    import urllib.request
    # Ask any older copy still running to close first. On Windows a second server
    # can bind the same port alongside the old one, so we can't rely on bind errors.
    try:
        urllib.request.urlopen(urllib.request.Request(f"http://{HOST}:{PORT}/api/shutdown", data=b"{}"), timeout=3)
        print("Closed an older copy of the tool that was still running.", flush=True)
        time.sleep(1.5)
    except Exception:
        pass
    srv = None
    for attempt in range(6):
        try:
            srv = ExclusiveServer((HOST, PORT), Handler)
            break
        except OSError:
            time.sleep(1)
    if srv is None:
        print(f"Port {PORT} is still in use by an older copy of the tool. Close it (or restart your PC) and try again.")
        input("Press Enter to exit")
        return
    url = f"http://{HOST}:{PORT}/"
    print(f"Master Duel Deck Tool running at {url}  (Ctrl+C to stop)", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    if "--read-collection" in sys.argv:  # the .exe runs itself with this switch to read the game
        sys.path.insert(0, os.path.join(engine.ROOT, "reader"))
        import md_reader
        sys.argv = [sys.argv[0]] + [a for a in sys.argv[1:] if a != "--read-collection"]
        md_reader.main()
    else:
        main()
