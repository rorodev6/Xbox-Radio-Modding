"""Find a station's music banks that have no known name (they keep the original song).

prepare_radio.py finds banks by name. On the measured build about a quarter
of the song banks have no name in the name dictionary, so they are skipped
and their original songs still play. The sound metadata file lists the song
records of each station together, sorted by their hidden names, and the banks
in audio.rpf are also sorted by name. An unnamed record belongs to a station
when it is inside the station's group of records, or in the run of unnamed
records at the group's edges, and its bank is a stereo Opus music bank of
90 s to 15 min stored between the neighbouring stations' named banks. A bank
claimed by two stations goes to the nearer one by address.

Output: JSON {station: [{hash, offset, seconds}]} for prepare_radio.py --extra.
Listen to the result in game: a few found banks may be talk or idents.
"""
import argparse
import gzip
import json
import re
import struct
import zlib
from pathlib import Path

SIG = bytes.fromhex("0223b4020024b40200080b00")  # song record marker; bank hash at -10
MIN_S, MAX_S = 90, 900


def sound_metadata(game, work, meta_id):
    """Decode the sound metadata file using the SixNG index."""
    index = json.loads((work / "index/audio.json").read_text(encoding="utf-8"))
    found = [e for e in index["entries"] if e["id"] == "audio.rpf@" + meta_id.lower().removeprefix("0x")]
    if len(found) != 1:
        raise ValueError("Sound metadata entry not in the SixNG index; see --meta.")
    raw = bytearray()
    with (game / "audio.rpf").open("rb") as f:
        for off, csize, usize in found[0]["streams"]:
            f.seek(off)
            data = f.read(csize)
            piece = data if csize == usize else zlib.decompress(data)
            if len(piece) != usize:
                raise ValueError("SixNG index does not match this audio.rpf.")
            raw += piece
    if struct.unpack_from("<I", raw, 8)[0] != 0x045A88EA:
        raise ValueError("Not an audio metadata file; see --meta.")
    return bytes(raw)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", type=Path, required=True, help="Your unmodified game folder")
    ap.add_argument("--work", type=Path, required=True, help="SixNG work folder")
    ap.add_argument("--out", type=Path, required=True, help="Output JSON")
    ap.add_argument("--meta", default="b02000",
                    help="Offset of the sound metadata file (schema 166) in audio.rpf, from `sixng audio-meta audio`"
                         " index.jsonl (default: b02000, measured build)")
    ap.add_argument("--min-seconds", type=float, default=MIN_S, help=f"shortest song bank (default {MIN_S})")
    ap.add_argument("--max-seconds", type=float, default=MAX_S, help=f"longest song bank (default {MAX_S}); raise it for stations with long mixes")
    ap.add_argument("stations", nargs="+", help="Internal station IDs, e.g. flash_fm")
    a = ap.parse_args()

    raw = sound_metadata(a.game, a.work, a.meta)
    names = json.loads((a.work / "names/names.json").read_text(encoding="utf-8"))["names"]
    containers = json.loads((a.work / "index/audio_containers_audio.json").read_text())
    with gzip.open(a.work / "index/audio_audio.json.gz", "rt") as f:
        banks = {r["off"]: r for r in json.load(f)["banks"]}
    h2a = {h: int(addr, 16) for addr, hs in containers.items() for h in hs}

    def music(h):
        addr = h2a.get(h)
        if addr is None:
            return None
        s = [x for x in banks[addr]["streams"] if x[5] != 0]
        if len(s) == 1 and s[0][3:6] == [11, 1, 2] and a.min_seconds <= s[0][1] / 48000 <= a.max_seconds:
            return addr, s[0][1] / 48000
        return None

    recs = []
    for m in re.finditer(re.escape(SIG), raw):
        h = "%08x" % struct.unpack_from("<I", raw, m.start() - 10)[0]
        n = names.get(h, [["?"]])[0][0]
        mm = re.match(r"core\.radiostation\.([a-z0-9_]+)/(?!djspeech$)", n, re.I)
        recs.append((h, mm.group(1).lower() if mm else None))
    if not recs:
        raise ValueError("No song records found: unsupported metadata layout.")

    rng = {}
    for h, st in recs:
        mu = st and music(h)
        if mu:
            lo, hi = rng.get(st, (mu[0], mu[0]))
            rng[st] = (min(lo, mu[0]), max(hi, mu[0]))

    def free(addr, st):
        lo, hi = rng[st]
        below = max([r[1] for s, r in rng.items() if s != st and r[1] < lo], default=0)
        above = min([r[0] for s, r in rng.items() if s != st and r[0] > hi], default=1 << 62)
        return below < addr < above

    lengths = {}
    for h, st in recs:
        mu = st and music(h)
        if mu:
            lo, hi = lengths.get(st, (mu[1], mu[1]))
            lengths[st] = (min(lo, mu[1]), max(hi, mu[1]))

    def misfit(seconds, st):
        """0 when the bank's length is inside the station's named song lengths (20 % margin)."""
        lo, hi = lengths[st]
        return 0 if lo * 0.8 <= seconds <= hi * 1.2 else 1

    def dist(addr, st):
        lo, hi = rng[st]
        return 0 if lo <= addr <= hi else min(abs(addr - lo), abs(addr - hi))

    # every station takes part in the nearest-station decision
    owner = {}
    for st in sorted(rng):
        idx = [i for i, r in enumerate(recs) if r[1] == st]
        f, l = idx[0], idx[-1]
        while f > 0 and recs[f - 1][1] is None and music(recs[f - 1][0]) and free(music(recs[f - 1][0])[0], st):
            f -= 1
        while l + 1 < len(recs) and recs[l + 1][1] is None and music(recs[l + 1][0]) and free(music(recs[l + 1][0])[0], st):
            l += 1
        for h, o in recs[f:l + 1]:
            mu = music(h)
            # a bank claimed by two stations: the one whose song lengths fit it, then the nearer one
            if o is None and mu and (h not in owner or (misfit(mu[1], st), dist(mu[0], st))
                                     < (misfit(mu[1], owner[h][0]), dist(mu[0], owner[h][0]))):
                owner[h] = (st, {"hash": h, "offset": mu[0], "seconds": round(mu[1], 2)})
    wanted = [s for b in a.stations for s in (b, b + "_unlockables") if s in rng]
    out = {st: sorted((x for o, x in owner.values() if o == st), key=lambda x: x["offset"]) for st in wanted}
    for st, v in out.items():
        print(f"{st:28} hidden music banks {len(v):3}")
    a.out.write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"Hidden bank search failed: {error}")
