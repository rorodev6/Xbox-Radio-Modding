"""Make the text labels for replaced stations: song titles, artists and station names.

Input is the manifest.json of build_stations.py (each replaced bank with the new
song's artist and title). Output is a labels file for prepare_text.py:
{"tables": {table id: {label hash: text}}, "report": [...]}.

How songs are named in game (measured): every radio track has an id n; its
title label is joaat("<n>s") and its artist label joaat("<n>a"), in one text
table of data.rpf that exists once per language. The tool finds every copy of
that table by those labels and writes the new names into all of them.

A bank is matched to its track id by name: the bank leaf ("dancewiththedead")
against the game's title text, also without parentheses, with the artist, and
by all words; ties go to the id nearest the station's other ids. Hidden banks
(name "#hash" from find_hidden_banks.py) get their names back by hashing
"core.radiostation.<station>/<slug>" for slugs of every known title.

Station names: pass --station-name "Current display name=New name". Every label
whose text is exactly the current name is changed. On the measured build the
station-name table has no spare space: a new name must not be longer than the
old one, and even a shorter one fits only when the table still compresses into
its chunk (prepare_text.py reports it). --luau also writes all station names as
a VISE script, for runtimes that offer VISE::_SET_TEXT_LABEL.

  python song_labels.py --game <unmodified game> --work <SixNG work>
      --manifest <build>/manifest.json --out labels.json
      [--station-name "Flash FM=My Station" ...] [--luau station_names.luau]
"""
import argparse
import json
import re
import struct
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_text  # noqa: E402


def joaat(text):
    h = 0
    for c in text.lower().encode() if isinstance(text, str) else text:
        h = (h + c) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF


def fold(text):
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()


def norm(text):
    return re.sub(r"[^a-z0-9]", "", fold(text).replace("&", "and"))


def slugs(text):
    t = fold(text).replace("&", " and ").replace("'", "").replace("’", "")
    variants = {t, re.sub(r"\(.*?\)|\[.*?\]", " ", t), t.split(" - ")[0], t.split(" feat")[0], t.split(" ft.")[0]}
    out = set()
    for v in variants:
        w = re.findall(r"[a-z0-9]+", v)
        for n in range(1, len(w) + 1):
            out.add("_".join(w[:n]))
            out.add("".join(w[:n]))
    return out


def segment_slugs(artist, title, station):
    """Slugs built like long bank names: [station_]artist_<segment>[_<segment>], each
    segment a few leading words of a title part, joined or with underscores, e.g.
    "symphonyfm_mahler_symphonyno6_allegroenergico" for "Symphony No. 6 ...: I. Allegro energico"."""
    parts = [re.findall(r"[a-z0-9]+", x) for x in re.split(r"[,:;()\"\-\u2013]| in [a-g](?: flat| sharp)? (?:major|minor)",
                                                         fold(title).replace("'", "").replace("-flat", " flat"))]
    segs = []
    for w in parts:
        if not w:
            continue
        segs.append(w)
        if len(w) > 1 and re.fullmatch(r"[ivx]+", w[0]):
            segs.append(w[1:])  # without the movement number
    forms = []
    for w in segs[:8]:
        f = set()
        for n in range(1, min(len(w), 6) + 1):
            f.add("".join(w[:n]))
            f.add("_".join(w[:n]))
        forms.append(sorted(f))
    words = re.findall(r"[a-z0-9]+", fold(artist).replace("'", ""))
    artists = {words[-1], "_".join(words), "".join(words)} if words else {""}
    titles = {x for f in forms for x in f}
    for i in range(len(forms)):
        for j in range(i + 1, len(forms)):
            titles.update(x + sep + y for x in forms[i] for y in forms[j] for sep in ("_", ""))
    out = set()
    for ar in artists:
        for t in titles:
            core = (ar + "_" + t) if ar else t
            out.add(core)
            out.add(station + "_" + core)
    return out


def text_tables(game, work):
    """Yield (table id, streams, first decompressed chunk) for every 0x7a text resource."""
    index = json.loads((work / "index/data.json").read_text(encoding="utf-8"))
    with (game / "data.rpf").open("rb") as f:
        for e in index["entries"]:
            if e.get("sub") != "7a" or not e.get("streams"):
                continue
            off, csize, usize = e["streams"][0]
            f.seek(off)
            data = f.read(csize)
            try:
                head = data if csize == usize else prepare_text.zlib.decompressobj().decompress(data)
            except prepare_text.zlib.error:
                continue
            if head[0x10:0x15] == b"0DRPz":
                yield e["id"].split("@", 1)[1], e["streams"], head


def full_table(game, streams):
    with (game / "data.rpf").open("rb") as f:
        raw, _ = prepare_text.read_table(f, streams)
    roff, sref, strs, where, bl = prepare_text.parse(raw)
    return {h: strs[i].decode("utf-8", "replace") for h, i in where.items()}


def map_labels(raw):
    """Label hashes of a table's hash map (from its first chunk)."""
    try:
        bl = prepare_text.blocks(raw)
    except ValueError:
        return set()
    out = set()
    for h, at, size in bl:
        if h == prepare_text.HASH_MAP and at is not None and at + size <= len(raw):
            for o in range(at, at + size, 16):
                key, zero, v = struct.unpack_from("<IIQ", raw, o)
                if key and not zero and v & 0xFFFFFF == 1:
                    out.add(key)
    return out


def lua_str(text):
    out = []
    for b in text.encode("utf-8"):
        out.append("\\" + chr(b) if chr(b) in '\\"' else chr(b) if 32 <= b < 127 else f"\\{b}")
    return '"' + "".join(out) + '"'


def write_luau(path, labels):
    lines = ["--!strict", "-- Generated by song_labels.py: new station names, set at run time.",
             "local LABELS: {{number | string}} = {"]
    lines += [f"    {{0x{h}, {lua_str(t)}}}," for h, t in sorted(labels.items())]
    lines += ["}", "if not vise.native.available() then return end",
              "local done: {[number]: boolean} = {}", "local left, since = #LABELS, 10.0",
              "vise.on_tick(function(dt: number)",
              "    if left == 0 then return end", "    since += dt", "    if since < 2.0 then return end", "    since = 0",
              "    for i, entry in LABELS do", "        if not done[i] then",
              "            local text = entry[2] :: string", "            local b = buffer.create(#text + 1)",
              "            buffer.writestring(b, 0, text)",
              "            local ok, shown = pcall(vise.native.call, \"VISE::_SET_TEXT_LABEL\", \"u32,buf->b\", entry[1] :: number, b)",
              "            if not ok then left = 0 return end",
              "            if shown then done[i] = true left -= 1 end", "        end", "    end", "end)", ""]
    Path(path).write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", type=Path, required=True, help="Your unmodified game folder (contains data.rpf)")
    ap.add_argument("--work", type=Path, required=True, help="SixNG work folder with index/data.json")
    ap.add_argument("--manifest", type=Path, required=True, help="manifest.json of build_stations.py")
    ap.add_argument("--out", type=Path, required=True, help="labels JSON for prepare_text.py")
    ap.add_argument("--station-name", action="append", default=[], metavar="OLD=NEW",
                    help="current station display name = new name (repeat)")
    ap.add_argument("--hidden-track", action="append", default=[], metavar="BANK=ID",
                    help="track id for a hidden bank whose name cannot be recovered, e.g. core.radiostation.x/#1a2b3c4d=1306"
                         " (find the id by its original title: the title label is joaat('<id>s'))")
    ap.add_argument("--hidden-name", action="append", default=[], metavar="BANK=NAME",
                    help="name for a hidden bank the tool cannot recover, e.g. core.radiostation.x/#1a2b3c4d=core.radiostation.x/song")
    ap.add_argument("--luau", type=Path, help="write station names that do not fit as a VISE script")
    ap.add_argument("--max-track-id", type=int, default=100000)
    a = ap.parse_args()

    manifest = json.loads(a.manifest.read_text(encoding="utf-8"))
    banks = manifest["banks"]
    title_of = {joaat(f"{n}s"): n for n in range(a.max_track_id)}
    report = []

    # 1. every copy of the radio text table, and its strings (first copy)
    tables, wanted_names = [], {old for old, _, new in (s.partition("=") for s in a.station_name)}
    name_hits = defaultdict(dict)
    print("scanning text tables ...", flush=True)
    for rid, streams, head in text_tables(a.game, a.work):
        if len(map_labels(head).intersection(title_of)) >= 50:
            tables.append((rid, streams))
        if wanted_names and any(n.encode("utf-8") + b"\0" in head or n.encode("utf-8") in head for n in wanted_names) \
                or (wanted_names and len(streams) > 1):
            try:
                strings = full_table(a.game, streams)
            except ValueError:
                continue
            for h, t in strings.items():
                if t in wanted_names:
                    name_hits[rid][f"{h:08x}"] = t
    if not tables:
        raise ValueError("no radio text table found (labels '<id>s'); check the SixNG index")
    strings = full_table(a.game, tables[0][1])
    ids = {}
    for h, text in strings.items():
        n = title_of.get(h)
        if n is not None:
            ah = joaat(f"{n}a")
            ids[n] = dict(title=f"{h:08x}", title_text=text, artist=f"{ah:08x}" if ah in strings else None,
                          artist_text=strings.get(ah, ""))
    print(f"radio table copies: {', '.join(r for r, _ in tables)}; {len(ids)} tracks")

    # 3. bank -> track id
    by_title = defaultdict(list)
    for n, v in ids.items():
        t, ar = v["title_text"], v["artist_text"]
        for k in {norm(t), norm(re.sub(r"\(.*?\)|\[.*?\]", " ", t)), norm(t.split(" - ")[0]), norm(ar + t), norm(t + ar)} - {""}:
            if n not in by_title[k]:
                by_title[k].append(n)

    seg_cache = {}

    def seg(n, st):
        if (n, st) not in seg_cache:
            seg_cache[n, st] = segment_slugs(ids[n]["artist_text"], ids[n]["title_text"], st.replace("_", ""))
        return seg_cache[n, st]

    # 2. recover hidden bank names
    renamed = dict(h.split("=", 1) for h in a.hidden_name)
    from_track = {}  # recovered bank name -> track id it was built from
    for h in a.hidden_track:
        bank, _, tid = h.partition("=")
        from_track[bank] = int(tid)
    targets = {int(b["name"].rsplit("#", 1)[1], 16): b["name"] for b in banks if "/#" in b["name"]}
    if targets:
        prefixes = {b["name"].rsplit("/", 1)[0] for b in banks}
        candidates = defaultdict(set)
        for n, v in ids.items():
            artist = list(slugs(v["artist_text"]))[:40]
            for s in slugs(v["title_text"]):
                candidates[s].add(n)
                for x in artist:
                    candidates[x + "_" + s].add(n)
                    candidates[s + "_" + x].add(n)
        for pre in prefixes:
            for s, tids in candidates.items():
                h = joaat(pre + "/" + s)
                if h in targets and targets[h] not in renamed:
                    renamed[targets[h]] = pre + "/" + s
                    if len(tids) == 1:
                        from_track[pre + "/" + s] = next(iter(tids))
        # second pass, only near each station's own track ids: long "station_artist_work_part" names
        for pre in prefixes:
            st = pre.rsplit(".", 1)[1].removesuffix("_unlockables")
            if not any(t.startswith(pre + "/#") and t not in renamed for t in targets.values()):
                continue
            own = [c[0] for c in (by_title.get(norm(b["name"].rsplit("/", 1)[1]), []) for b in banks
                                  if b["name"].startswith(pre.rsplit("_unlockables", 1)[0]) and "/#" not in b["name"]) if len(c) == 1]
            window = range(min(own) - 40, max(own) + 41) if own else sorted(ids)  # no anchor: every track
            for n in window:
                if n not in ids:
                    continue
                for slug in seg(n, st):
                    h = joaat(pre + "/" + slug)
                    if h in targets and targets[h] not in renamed:
                        renamed[targets[h]] = pre + "/" + slug
                        from_track[pre + "/" + slug] = n
        print(f"hidden banks: {len(targets)}, names recovered {sum(1 for t in targets.values() if t in renamed)}")

    def station_of(b):
        return b["station"].removesuffix("_unlockables")

    def leaf(b):
        return renamed.get(b["name"], b["name"]).rsplit("/", 1)[1]

    near = defaultdict(list)
    for b in banks:
        c = by_title.get(norm(leaf(b)), [])
        if len(c) == 1:
            near[station_of(b)].append(c[0])

    labels, owner = {}, {}
    for b in banks:
        st, lf = station_of(b), leaf(b)
        if lf.startswith("#") and b["name"] not in from_track:
            report.append(f"{b['name']}: hidden name not recovered (use --hidden-name) -> original name shows")
            continue
        mid = sorted(near[st])[len(near[st]) // 2] if near[st] else None
        key = norm(lf)
        full = renamed.get(b["name"], b["name"])
        c = [from_track[full]] if full in from_track else by_title.get(key, [])
        if not c and mid is not None and len(key) >= 4:
            c = [n for n, v in ids.items() if abs(n - mid) < 300 and len(norm(v["title_text"])) >= 4
                 and (norm(v["title_text"]).startswith(key) or key.startswith(norm(v["title_text"])))]
        if not c:
            words = [w for w in lf.split("_") if w and w != st.replace("_", "")]
            if words:
                c = [n for n, v in ids.items() if all(w in norm(v["artist_text"] + v["title_text"]) for w in words)
                     and (mid is None or abs(n - mid) < 300)]
        if not c:
            # long "station_artist_work_part" names
            window = range(min(near[st]) - 40, max(near[st]) + 41) if near[st] else sorted(ids)
            c = [n for n in window if n in ids and lf in seg(n, st)]
        if len(c) > 1 and mid is not None:
            c = [min(c, key=lambda n: abs(n - mid))]
        if len(c) != 1:
            report.append(f"{st}/{lf}: no single track id ({len(c)} candidates) -> original name shows")
            continue
        n = c[0]
        if n in owner:
            report.append(f"{st}/{lf}: same track id as {owner[n]} -> shows that song's name")
            continue
        owner[n] = f"{st}/{lf}"
        if b.get("title"):
            labels[ids[n]["title"]] = b["title"]
        if ids[n]["artist"] and b.get("artist"):
            labels[ids[n]["artist"]] = b["artist"]

    out = {"tables": {rid: dict(labels) for rid, _ in tables}, "report": report}

    # 4. station names
    luau = {}
    for spec in a.station_name:
        old, _, new = spec.partition("=")
        found = [(rid, h) for rid, hs in name_hits.items() for h, t in hs.items() if t == old]
        if not found:
            report.append(f"station name {old!r}: no label has this exact text")
            continue
        for rid, h in found:
            luau[h] = new  # the script sets every station name (also those data.rpf may not fit)
            if len(new.encode("utf-8")) <= len(old.encode("utf-8")):
                out["tables"].setdefault(rid, {})[h] = new
        if len(new.encode("utf-8")) > len(old.encode("utf-8")):
            report.append(f"station name {new!r} is longer than {old!r}: not written to data.rpf"
                          + (" (in the VISE script)" if a.luau else "; use a shorter name or --luau"))
    if a.luau and luau:
        write_luau(a.luau, luau)

    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    for r in report:
        print(" ", r)
    print(f"{len(owner)} of {len(banks)} replaced banks named; {len(labels)} labels x {len(tables)} table copies -> {a.out}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"Song label preparation failed: {error}")
