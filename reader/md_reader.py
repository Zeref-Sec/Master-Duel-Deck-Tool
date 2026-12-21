"""
Master Duel collection reader (read-only).

Reads the game's in-memory "ClientWork" data store (YgomSystem.Utility.ClientWork.s_data),
which holds the JSON the server sent at login: your cards ($.Cards.have), items/craft
points/gems ($.Item.have), card rarities ($.Master.CardRare), and more.

Safety: this only opens the process with PROCESS_QUERY_INFORMATION | PROCESS_VM_READ and
calls ReadProcessMemory. It never writes to, injects into, or controls the game.

Usage (Windows, game running and logged in, past the title screen):
    python md_reader.py [--out DIR] [--full]
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import struct
import sys
import time

PROCESS_NAME = "masterduel.exe"
CLASS_NAME = b"ClientWork"
CLASS_NAMESPACE = "YgomSystem.Utility"
S_DATA_OFFSET = 0x8          # ClientWork.s_data inside static fields (from Cpp2IL dump)

# IL2CPP object layouts (64-bit)
OBJ_KLASS = 0x0
STR_LEN, STR_CHARS = 0x10, 0x14
ARR_LEN, ARR_DATA = 0x18, 0x20
DICT_ENTRIES, DICT_COUNT = 0x18, 0x20
ENTRY_SIZE, ENTRY_HASH, ENTRY_KEY, ENTRY_VALUE = 0x18, 0x0, 0x8, 0x10
LIST_ITEMS, LIST_SIZE = 0x10, 0x18
BOX_VALUE = 0x10
KLASS_NAME, KLASS_NS = 0x10, 0x18

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
MEM_COMMIT = 0x1000
PAGE_GUARD = 0x100
PAGE_NOACCESS = 0x01
READABLE = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}  # RO, RW, WC, XR, XRW, XWC
TH32CS_SNAPPROCESS = 0x2


class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD),
                ("RegionSize", ctypes.c_size_t), ("State", wt.DWORD),
                ("Protect", wt.DWORD), ("Type", wt.DWORD)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wt.DWORD),
                ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_size_t)]
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MEMORY_BASIC_INFORMATION),
                               ctypes.c_size_t]
k32.VirtualQueryEx.restype = ctypes.c_size_t
k32.CreateToolhelp32Snapshot.restype = wt.HANDLE


def find_pid(name):
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(entry)
    try:
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() == name:
                return entry.th32ProcessID
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return None


class Mem:
    def __init__(self, pid):
        self.h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
        if not self.h:
            raise OSError(f"OpenProcess failed (error {ctypes.get_last_error()})")
        self._klass_names = {}

    def read(self, addr, size):
        buf = ctypes.create_string_buffer(size)
        n = ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, size, ctypes.byref(n)):
            raise OSError(f"read failed at {addr:#x}")
        return buf.raw[:n.value]

    def u64(self, a): return struct.unpack("<Q", self.read(a, 8))[0]
    def i32(self, a): return struct.unpack("<i", self.read(a, 4))[0]

    def cstr(self, a, maxlen=128):
        b = self.read(a, maxlen)
        return b.split(b"\0", 1)[0].decode("utf-8", "replace")

    def regions(self):
        addr, mbi = 0, MEMORY_BASIC_INFORMATION()
        while k32.VirtualQueryEx(self.h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base, size = mbi.BaseAddress or 0, mbi.RegionSize
            if (mbi.State == MEM_COMMIT and not (mbi.Protect & PAGE_GUARD)
                    and (mbi.Protect & 0xFF) in READABLE):
                yield base, size
            addr = base + size
            if addr >= 0x7FFFFFFFFFFF:
                break

    def scan(self, needles, chunk=16 * 1024 * 1024, align=1):
        """Yield (needle, address) for every match of any needle in readable memory."""
        overlap = max(len(n) for n in needles) - 1
        for base, size in self.regions():
            off = 0
            while off < size:
                n = min(chunk, size - off)
                try:
                    data = self.read(base + off, n + (overlap if off + n < size else 0))
                except OSError:
                    break
                for nd in needles:
                    i = data.find(nd)
                    while i != -1:
                        if i < n and (base + off + i) % align == 0:
                            yield nd, base + off + i
                        i = data.find(nd, i + 1)
                off += n

    def klass_name(self, obj):
        k = self.u64(obj + OBJ_KLASS)
        if k not in self._klass_names:
            try:
                self._klass_names[k] = self.cstr(self.u64(k + KLASS_NAME))
            except OSError:
                self._klass_names[k] = "?"
        return self._klass_names[k]

    def string(self, obj):
        n = self.i32(obj + STR_LEN)
        if n < 0 or n > 1_000_000:
            raise ValueError("bad string")
        return self.read(obj + STR_CHARS, n * 2).decode("utf-16-le", "replace")


def find_clientwork_static_data(mem, log):
    log("Looking for the ClientWork class name in memory...")
    name_addrs = [a + 1 for _, a in mem.scan([b"\0" + CLASS_NAME + b"\0"])]
    log(f"  {len(name_addrs)} copies of the name found")
    if not name_addrs:
        raise RuntimeError("ClientWork name not found. Is the game fully loaded?")
    needles = [struct.pack("<Q", a) for a in name_addrs]
    log("Looking for the Il2CppClass that points at it...")
    for nd, a in mem.scan(needles, align=8):
        klass = a - KLASS_NAME
        try:
            if mem.cstr(mem.u64(klass + KLASS_NS)) != CLASS_NAMESPACE:
                continue
        except OSError:
            continue
        log(f"  class at {klass:#x}")
        # static_fields offset differs between Unity versions; probe and validate.
        for off in range(0x80, 0x140, 8):
            try:
                sf = mem.u64(klass + off)
                if not sf:
                    continue
                d = mem.u64(sf + S_DATA_OFFSET)
                if d and mem.klass_name(d) == "Dictionary`2":
                    log(f"  static fields at class+{off:#x}, s_data at {d:#x}")
                    return d
            except OSError:
                continue
    raise RuntimeError("ClientWork class found but s_data not located (are you logged in?)")


class Walker:
    def __init__(self, mem, max_depth=40):
        self.mem, self.max_depth = mem, max_depth

    def value(self, obj, depth=0):
        m = self.mem
        if not obj:
            return None
        if depth > self.max_depth:
            return "<max depth>"
        name = m.klass_name(obj)
        if name == "String":
            return m.string(obj)
        if name == "Int64":
            return struct.unpack("<q", m.read(obj + BOX_VALUE, 8))[0]
        if name == "Int32":
            return struct.unpack("<i", m.read(obj + BOX_VALUE, 4))[0]
        if name == "Double":
            return struct.unpack("<d", m.read(obj + BOX_VALUE, 8))[0]
        if name == "Single":
            return struct.unpack("<f", m.read(obj + BOX_VALUE, 4))[0]
        if name == "Boolean":
            return m.read(obj + BOX_VALUE, 1) != b"\0"
        if name == "Dictionary`2":
            return self.dictionary(obj, depth)
        if name == "List`1":
            return self.list(obj, depth)
        return f"<{name}>"

    def dictionary(self, obj, depth):
        m = self.mem
        entries, count = m.u64(obj + DICT_ENTRIES), m.i32(obj + DICT_COUNT)
        out = {}
        if not entries or count <= 0:
            return out
        raw = m.read(entries + ARR_DATA, count * ENTRY_SIZE)
        for i in range(count):
            h, _nx, key, val = struct.unpack_from("<iiQQ", raw, i * ENTRY_SIZE)
            if h < 0 or not key:   # free slot
                continue
            try:
                out[m.string(key)] = self.value(val, depth + 1)
            except (OSError, ValueError) as e:
                out[f"<bad key {key:#x}>"] = str(e)
        return out

    def list(self, obj, depth):
        m = self.mem
        items, size = m.u64(obj + LIST_ITEMS), m.i32(obj + LIST_SIZE)
        if not items or size <= 0:
            return []
        ptrs = struct.unpack(f"<{size}Q", m.read(items + ARR_DATA, size * 8))
        return [self.value(p, depth + 1) for p in ptrs]


RARITY = {1: "N", 2: "R", 3: "SR", 4: "UR"}
# Item IDs in $.Item.have, confirmed against the in-game numbers on 2026-12-19
def _num(v):
    """The server sends some counts (gems) as strings, e.g. "605"."""
    try:
        return int(v)
    except (TypeError, ValueError):
        return v


ITEM_NAMES = {"1": "gems_free", "2": "gems_paid", "3": "cp_n", "4": "cp_r", "5": "cp_sr", "6": "cp_ur"}


def summarize(data):
    """Collection summary. Copy fields per card: n/p1n/p2n = basic/glossy/royal copies,
    p_n/p_p1n/p_p2n = the same finishes received as prizes ("p_" prefix, from the game's
    KEY_PRIZE constant), which are believed to be non-dismantlable. tn = sum of all six."""
    cards_have = (data.get("Cards") or {}).get("have") or {}
    master_rarity = (data.get("Master") or {}).get("CardRare") or {}
    cards = {}
    for cid, v in cards_have.items():
        if not isinstance(v, dict):
            continue
        r = v.get("r") or master_rarity.get(cid)
        cards[cid] = {
            "total": v.get("tn", 0),
            "basic": v.get("n", 0), "glossy": v.get("p1n", 0), "royal": v.get("p2n", 0),
            "prize_basic": v.get("p_n", 0), "prize_glossy": v.get("p_p1n", 0), "prize_royal": v.get("p_p2n", 0),
            "rarity": RARITY.get(r, r),
        }
    items = {k: _num(v) for k, v in ((data.get("Item") or {}).get("have") or {}).items()}
    craft = data.get("Craft") or {}
    decks = summarize_decks(data)
    return {
        "read_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "currencies": dict({name: items.get(k, 0) for k, name in ITEM_NAMES.items()},
                           gems_total=items.get("1", 0) + items.get("2", 0)),
        "items": items,
        "craft_cost": craft.get("generate_rate_list"),        # rarity -> {"1": CP of that rarity per craft}
        "dismantle_value": craft.get("exchange_rate_list"),   # rarity -> {finish: CP returned}
        "card_count_unique": sum(1 for c in cards.values() if c["total"]),
        "card_count_total": sum(c["total"] or 0 for c in cards.values()),
        "cards": cards,
        "decks": decks,
        "duelpass": data.get("Duelpass") if isinstance(data.get("Duelpass"), dict) else None,
    }


def _id_list(v):
    """Card id lists come either as a JSON list or as a dict keyed "1","2",..."""
    if isinstance(v, list):
        return [int(x) for x in v if isinstance(x, (int, float))]
    if isinstance(v, dict):
        return [int(v[k]) for k in sorted(v, key=lambda k: int(k) if str(k).isdigit() else 0)
                if isinstance(v[k], (int, float))]
    return []


def summarize_decks(data):
    """Your decks. Names come from $.Deck.list; card lists ($.DeckList.<id>) are only in memory
    for decks you have opened in the game since logging in."""
    meta = ((data.get("Deck") or {}).get("list")) or {}
    contents = data.get("DeckList") or {}
    out = {}
    for did, d in meta.items():
        if not isinstance(d, dict):
            continue
        c = contents.get(did) if isinstance(contents, dict) else None
        cards = None
        if isinstance(c, dict):
            cards = {sec: _id_list((c.get(key) or {}).get("ids"))
                     for sec, key in (("main", "m"), ("extra", "e"), ("side", "s"))}
        out[str(did)] = {"name": d.get("name"), "edited": d.get("et"), "cards": cards}
    return out


def merge_previous_decks(summary, path):
    """Fill in card lists for decks not opened in the game this session, from earlier reads.

    Every list ever read is kept in deck_lists.json next to collection.json, so a deck only has to be
    opened in the game once. If the deck was edited since its list was read, the old list is still used
    but marked outdated (open that deck once more to refresh it)."""
    archive_path = os.path.join(os.path.dirname(path), "deck_lists.json")
    archive = {}
    for p in (path, archive_path):  # collection.json first, so the archive's entries win
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        decks = data.get("decks") if p == path else data
        for did, o in (decks or {}).items():
            if isinstance(o, dict) and o.get("cards") and not o.get("outdated"):
                archive[did] = {"name": o.get("name"), "edited": o.get("edited"), "cards": o["cards"],
                                "read_at": o.get("read_at") or archive.get(did, {}).get("read_at")}
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    for did, d in summary["decks"].items():
        if d["cards"] is not None:
            d["read_at"] = now
            archive[did] = {"name": d.get("name"), "edited": d.get("edited"), "cards": d["cards"], "read_at": now}
            continue
        o = archive.get(did)
        if o:
            d["cards"] = o["cards"]
            d["from_earlier_read"] = True
            d["read_at"] = o.get("read_at")
            if o.get("edited") != d.get("edited"):
                d["outdated"] = True
    try:
        with open(archive_path, "w", encoding="utf-8") as f:
            json.dump(archive, f, ensure_ascii=False)
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--full", action="store_true", help="also write the whole ClientWork tree")
    args = ap.parse_args()
    log = lambda s: print(s, flush=True)

    pid = find_pid(PROCESS_NAME)
    if not pid:
        sys.exit("Master Duel is not running.")
    log(f"Found {PROCESS_NAME} (pid {pid})")
    mem = Mem(pid)
    t = time.time()
    s_data = find_clientwork_static_data(mem, log)
    w = Walker(mem)
    root = mem.klass_name(s_data) and w.dictionary(s_data, 0)
    log(f"Top-level keys: {sorted(root.keys())}")
    os.makedirs(args.out, exist_ok=True)
    if args.full:
        with open(os.path.join(args.out, "clientwork_full.json"), "w", encoding="utf-8") as f:
            json.dump(root, f, ensure_ascii=False)
    summary = summarize(root)
    path = os.path.join(args.out, "collection.json")
    merge_previous_decks(summary, path)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    log(f"Unique cards: {summary['card_count_unique']}, total copies: {summary['card_count_total']}")
    log(f"Currencies: {summary['currencies']}")
    known = sum(1 for d in summary["decks"].values() if d["cards"])
    stale = sum(1 for d in summary["decks"].values() if d.get("outdated"))
    log(f"Decks: {len(summary['decks'])} ({known} with card lists{', ' + str(stale) + ' edited since last read' if stale else ''})")
    log(f"Wrote {path} in {time.time() - t:.1f}s")


if __name__ == "__main__":
    main()
