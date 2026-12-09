"""Write each new song's length into the sound metadata of a prepared audio.rpf.

The game plans DJ links and ads from a length in milliseconds kept per sound in
the sound metadata file (audio.rpf, schema 166; the same file that
find_hidden_banks.py reads). The length is a u32 12 bytes before the u32 joaat
of the bank name (for a hidden bank, its hash). A song longer than its slot's
original song needs its new length there, or the DJ talks over its end.

Rules measured in game: the metadata is stored as zlib chunks; each changed
chunk is recompressed and must fit before the next chunk's original start
(chunk starts never move; zero padding after a smaller chunk is fine). The game
compresses with libdeflate level 12: install the `deflate` package for the same
result. If a chunk is still too big, the new lengths in it are rounded up
(a little silence at the song end) until it fits; otherwise nothing is written.

Works in place on the audio.rpf that build_stations.py wrote (a new file, never
the game's own). The SixNG index of the unmodified game gives the chunk
positions: build_stations.py changes only music banks, so they are the same.

  python patch_song_lengths.py --archive <NEW folder>/audio.rpf --work <SixNG work>
      --manifest <NEW folder>/manifest.json [--all] [--dry-run]
"""
import argparse
import json
import struct
import zlib
from pathlib import Path

try:
    import deflate
except ImportError:  # zlib level 9 is a little larger than the game's libdeflate 12
    deflate = None

META_SCHEMA = 0x045A88EA


def joaat(text):
    h = 0
    for c in text.lower().encode():
        h = (h + c) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF


def compress(data):
    return deflate.zlib_compress(data, 12) if deflate else zlib.compress(data, 9)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--archive", type=Path, required=True, help="audio.rpf written by build_stations.py")
    ap.add_argument("--work", type=Path, required=True, help="SixNG work folder of the unmodified game")
    ap.add_argument("--manifest", type=Path, required=True, help="manifest.json written by build_stations.py")
    ap.add_argument("--meta", default="b02000", help="offset of the sound metadata file in audio.rpf "
                    "(default b02000, measured build; see find_hidden_banks.py --meta)")
    ap.add_argument("--all", action="store_true", help="also set lengths of songs shorter than their slot")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    index = json.loads((a.work / "index/audio.json").read_text(encoding="utf-8"))
    entry = [e for e in index["entries"] if e["id"] == "audio.rpf@" + a.meta.lower().removeprefix("0x")]
    if len(entry) != 1:
        raise ValueError("sound metadata entry not in the SixNG index; see --meta")
    streams = entry[0]["streams"]

    parts, raw = [], bytearray()
    with a.archive.open("rb") as f:
        for off, csize, usize in streams:
            f.seek(off)
            data = f.read(csize)
            piece = data if csize == usize else zlib.decompress(data)
            if len(piece) != usize:
                raise ValueError("SixNG index does not match this audio.rpf")
            parts.append((off, csize, usize, len(raw)))
            raw += piece
    original = bytes(raw)
    if struct.unpack_from("<I", raw, 8)[0] != META_SCHEMA:
        raise ValueError("not a sound metadata file; see --meta")

    manifest = json.loads(a.manifest.read_text(encoding="utf-8"))
    patches, skipped = [], []
    for b in manifest["banks"]:
        if not a.all and b["new_s"] <= b["slot_s"] + 0.05:
            continue
        key = int(b["hash"], 16) if "hash" in b else joaat(b["name"])
        needle, hits = struct.pack("<I", key), []
        i = raw.find(needle)
        while i >= 0:
            if i >= 12 and abs(struct.unpack_from("<I", raw, i - 12)[0] - b["slot_s"] * 1000) < 60:
                hits.append(i - 12)
            i = raw.find(needle, i + 1)
        if not hits:
            skipped.append(b["name"])
            continue
        for at in hits:
            ms = int(round(b["new_s"] * 1000))
            struct.pack_into("<I", raw, at, ms)
            patches.append((at, ms))

    writes = []
    for k, (off, csize, usize, start) in enumerate(parts):
        piece = bytes(raw[start:start + usize])
        if piece == original[start:start + usize]:
            continue
        limit = (streams[k + 1][0] if k + 1 < len(streams) else off + csize) - off
        if csize == usize:  # stored chunk
            enc = piece
        else:
            enc = compress(piece)
            for step in (16, 64, 256, 1024, 4096):
                if len(enc) <= limit:
                    break
                buf = bytearray(piece)
                for at, ms in patches:
                    if start <= at < start + usize:
                        struct.pack_into("<I", buf, at - start, -(-ms // step) * step)
                piece = bytes(buf)
                raw[start:start + usize] = piece
                enc = compress(piece)
                print(f"chunk {k}: lengths rounded up to {step} ms -> {len(enc)} of {limit} bytes")
            if zlib.decompress(enc) != piece:
                raise ValueError("internal check failed")
        if len(enc) > limit:
            raise ValueError(f"chunk {k}: {len(enc)} bytes > space {limit}; nothing written"
                             + ("" if deflate else " (pip install deflate packs like the game)"))
        writes.append((off, enc + bytes(limit - len(enc))))
    print(f"lengths patched {len(patches)}, chunks recompressed {len(writes)}, not found {len(skipped)}")
    for name in skipped:
        print("  not found (keeps the old length):", name)
    if a.dry_run or not writes:
        return
    with a.archive.open("r+b") as f:
        for off, data in writes:
            f.seek(off)
            f.write(data)
        f.flush()
        check = bytearray()
        for k, (off, csize, usize, start) in enumerate(parts):
            f.seek(off)
            d = f.read(csize if csize == usize else (streams[k + 1][0] if k + 1 < len(streams) else off + csize) - off)
            check += d if csize == usize else zlib.decompressobj().decompress(d)
    if bytes(check) != bytes(raw):
        raise ValueError("written metadata did not verify")
    print("written")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"Song length patch failed: {error}")
