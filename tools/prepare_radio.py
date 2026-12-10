"""Build radio audio patches from your own Xbox archive and SixNG indexes."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

import opus_bank

def sha(data):
    return hashlib.sha256(data).hexdigest()

def tracks(work, station, extra=None):
    names = json.loads((work / "names/names.json").read_text())["names"]
    containers = json.loads((work / "index/audio_containers_audio.json").read_text())
    with gzip.open(work / "index/audio_audio.json.gz", "rt") as file:
        banks = {row["off"]: row for row in json.load(file)["banks"]}
    pattern = re.compile(r"core\.radiostation\." + re.escape(station) + r"(?:_unlockables)?/(?!djspeech$)[a-z0-9_]+", re.I)
    found = {}
    for address, hashes in containers.items():
        for key in hashes:
            for name, _ in names.get(key, []):
                if pattern.fullmatch(name):
                    bank = banks[int(address, 16)]
                    streams = [stream for stream in bank["streams"] if stream[5] != 0]
                    if len(streams) == 1 and streams[0][3:6] == [11, 1, 2]:
                        found[int(address, 16)] = (name, bank, streams[0])
    # hidden banks from find_hidden_banks.py: same checks as named banks
    for key in (station, station + "_unlockables"):
        for row in (extra or {}).get(key, []):
            bank = banks.get(row["offset"])
            if bank is None:
                raise ValueError(f"Hidden bank {row['hash']}: not in the index of this build.")
            streams = [stream for stream in bank["streams"] if stream[5] != 0]
            if len(streams) == 1 and streams[0][3:6] == [11, 1, 2] and row["offset"] not in found:
                found[row["offset"]] = (f"core.radiostation.{key}/#{row['hash']}", bank, streams[0])
    if not found:
        raise ValueError("No compatible named music banks found. Build all indexes first.")
    return found

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True, help="Your unmodified Xbox game folder")
    parser.add_argument("--work", type=Path, required=True, help="SixNG work folder")
    parser.add_argument("--station", required=True, help="Internal ID, e.g. flash_fm or radio_la_ola")
    parser.add_argument("--track", type=Path, required=True)
    parser.add_argument("--ffmpeg", required=True, help="ffmpeg executable with libopus")
    parser.add_argument("--out", type=Path, required=True, help="NEW output folder")
    parser.add_argument("--extra", type=Path, help="JSON from find_hidden_banks.py: also replace hidden banks")
    args = parser.parse_args()
    if sys.flags.optimize:
        raise ValueError("Run Python normally, without -O. Format checks must remain enabled.")
    game = args.game.resolve(strict=True)
    track = args.track.resolve(strict=True)
    work = args.work.resolve(strict=True)
    out = args.out.resolve()
    if not re.fullmatch(r"[a-z0-9_]+", args.station):
        raise ValueError("Station ID must use lowercase letters, digits and underscores.")
    if out == game or out.is_relative_to(game) or game.is_relative_to(out):
        raise ValueError("Choose an output folder outside the game folder.")
    source = game / "audio.rpf"
    if not source.is_file() or out.exists():
        raise ValueError("audio.rpf must exist and output must be a NEW folder.")
    extra = json.loads(args.extra.read_text(encoding="utf-8")) if args.extra else None
    selected = tracks(work, args.station, extra)
    rows = []
    opus_bank.ffmpeg = args.ffmpeg
    opus_bank.track = track
    longest = max(stream[1] / 48000 for _, _, stream in selected.values())
    opus_bank.max_seconds = max(480, int(longest) + 60)
    # Prepare and validate every bank before creating the final archive.
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="radio-stage-", dir=out.parent) as temp:
        stage = Path(temp)
        with source.open("rb") as file:
            for offset, (name, bank, stream) in sorted(selected.items()):
                data_offset, data_size = stream[6:8]
                file.seek(offset)
                original = file.read(bank["size"])
                if len(original) != bank["size"] or original[:4] != b"ADAT":
                    raise ValueError(f"{name}: index does not match this game archive.")
                if data_offset + data_size != len(original):
                    raise ValueError(f"{name}: unsupported bank tail.")
                replacement = opus_bank.prepare(original, data_offset, len(original))
                if len(replacement) != len(original):
                    raise ValueError("Bank size changed.")
                path = stage / f"{offset:x}.bank"
                path.write_bytes(replacement)
                rows.append(dict(offset=offset, size=len(original), name=name,
                                 original=sha(original), replacement=sha(replacement)))
                print(f"Prepared {len(rows)}/{len(selected)}: {name}", flush=True)
        result = stage / "audio.rpf"
        shutil.copyfile(source, result)
        with result.open("r+b") as file:
            for row in rows:
                file.seek(row["offset"])
                if sha(file.read(row["size"])) != row["original"]:
                    raise ValueError("Input changed during preparation.")
                file.seek(row["offset"])
                file.write((stage / f'{row["offset"]:x}.bank').read_bytes())
            file.flush()
            os.fsync(file.fileno())
            for row in rows:
                file.seek(row["offset"])
                if sha(file.read(row["size"])) != row["replacement"]:
                    raise ValueError("Written bank did not verify.")
        out.mkdir()
        os.replace(result, out / "audio.rpf")
        (out / "manifest.json").write_text(json.dumps({
            "station": args.station, "source_size": source.stat().st_size,
            "track_sha256": sha(track.read_bytes()), "banks": rows,
            "coverage": ("Named and hidden banks from --extra." if extra else "Named banks only.")
                        + " Unresolved tracks and DJ speech are not replaced."
        }, indent=2), encoding="utf-8")
    print(f"Ready: {out / 'audio.rpf'}")
    print("Read docs/INSTALL.md before installing. Coverage must be checked in game.")

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, AssertionError, KeyError) as error:
        raise SystemExit(f"Radio preparation failed: {error or 'unsupported archive layout'}")
