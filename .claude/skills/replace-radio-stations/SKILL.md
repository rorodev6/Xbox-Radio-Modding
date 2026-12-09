---
name: replace-radio-stations
description: Replace in-game radio stations of the Xbox build with the user's own playlists (one folder of songs per station) - audio, real song lengths, song/artist names, station names and logos - using this repository's tools, then check and install. Use when the user wants to put their music on a station, plan how playlists fit, rename stations or songs, change station logos, or undo a replacement.
---

# Replace radio stations

All tools are in `tools/` of this repository. They read an unmodified game copy and write NEW output folders; only `install.py` changes the game copy, and it keeps a first backup of every file. Read `docs/FORMAT.md` for the formats and `docs/INSTALL.md` for manual steps.

## What to ask the user (once)

- Path of the game copy (folder with `audio.rpf`, `data.rpf`, `data/ttdb/ui/ttdb_ui.ttpf`), FFmpeg (with libopus) and SixNG.
- For each station to replace: its internal id (table below) and the folder of songs. Optional: a new station name and a logo image (any size; it is fitted to a square).
- Nothing else is needed: song titles and artists come from the files' tags, else from the file names.

Internal station ids on the measured build: `african`, `back_country_radio`, `circoloco`, `cocoteo_fm`, `dirty_south_classics`, `emotion`, `flash_fm`, `gloriana_blues_radio`, `haitian_mixtape_hidden`, `honey_fm`, `kaleidoscope_fm`, `leonida_jazz_radio`, `radio_la_ola`, `radio_on_u_hidden`, `stockyard_fm`, `symphony_fm`, `the_chamber`, `v_rock`, `vcrr`, `vice_city_fm`, `wwfm_hidden`. On another build, list them from the SixNG names (`core.radiostation.<id>/...`).

## One-time setup

1. `python -m pip install pillow deflate` (`deflate` packs like the game; without it some text and length patches do not fit).
2. SixNG indexes of the game copy, in one work folder (each can take minutes; read the JSON output for an error object, the exit code can be 0):
   `index common`, `index audio`, `audio audio --limit 0`, `audio-meta audio --out <scan folder>`, `names`, `index data`, and for logos `ttpf data/ttdb/ui/ttdb_ui.ttpf` saved as `ui.json` (UTF-8).
3. For logos: compile the tiler once. Copy `tools/tile_logo.rs` and SixNG's `crates/sixng-core/src/gfx10.rs` into an empty folder and run `rustc -Awarnings tile_logo.rs -o tile_logo.exe` there.
4. Find each station's logo texture: `python tools/build_logos.py candidates --index ui.json` prints a `sixng ttpf ... --hash ...` command; run it, then `python tools/build_logos.py sheet --decoded <its out folder> --out sheet.png` and look at the sheet. The current display name of a station is the text on its logo / in the game's radio wheel.

## Run

Write a config file (format in `tools/replace_stations.py --help`): game, work, ffmpeg, out (a NEW folder), fill (`repeat` or `keep`), ui_index, tiler, and per station `folder`, optional `name` + `current_name`, optional `logo` + `logo_hash`.

1. `python tools/replace_stations.py --config stations.json --plan-only` and show the user `out/plan/plan.json` per station: slots, songs, and per slot `ends`, `ends (lower bitrate)` or `faded at slot end`. Fewer songs than slots: `repeat` reuses songs, `keep` leaves original songs in the rest. Let the user change folders, then plan again.
2. `python tools/replace_stations.py --config stations.json` runs everything (steps in its docstring) and writes `out/audio/audio.rpf`, `out/text/data.rpf`, `out/logo/data/ttdb/ui/ttdb_ui.ttpf`, `out/labels.json`.
3. Read its output and tell the user:
   - banks with no name match (`original name shows`): those songs play the new audio with the old title;
   - shortened song names (`shortened:`);
   - station names: the station-name table has no spare space. A longer name is never written; a shorter one is written only if the table still compresses into its chunk (`Tables not written` lists failures). Offer another name of the same length or shorter, or the generated `station_names.luau` for runtimes with VISE;
   - songs `faded at slot end`.

## Check before installing

- Text: `sixng text data --game <out>/text --work <a NEW work folder> --only <table id>` (index the output copy in its own work folder first, or reuse the old index only because chunk starts never move). New names must be there and all other strings unchanged.
- Logos: `sixng ttpf data/ttdb/ui/ttdb_ui.ttpf --game <out>/logo --work <work> --hash <logo hash> --out <dir>` and look at each image.
- Audio: optional `sixng audio-export` of one changed bank and listen.

## Install, test, undo

- The game must be closed. Once per file: `python tools/install.py --game-copy <game copy> --prepared <file>`.
- Only the game proves a change works. Ask the user to check one station: songs play to their end, the DJ does not talk over the end, names and logo show.
- Undo: `install.py --game-copy <copy> --restore audio|text|logo`.
- To change stations again, build again from the UNMODIFIED copy (or the `.before-radio.bak` files) with all stations in one config. Building from an already patched copy is wrong: indexes no longer match.

## Rules (measured; do not change without an in-game test)

- Chunk starts of a compressed resource never move. Moving one zlib chunk of the radio text table by 16 bytes made the game show no song names at all, also on stations that were not changed. SixNG still read it: a SixNG read is not proof.
- Each song gets its own bank and plays once; the stream length is set to the song length and the sound metadata gets the length in ms (`patch_song_lengths.py`), else the DJ talks over the end.
- Songs longer than their slot are packed at a lower bitrate (down to 48 kbps), then faded; the real encoder can fade a few more songs than the plan predicts.
- About a quarter of song banks have no known name; `find_hidden_banks.py` finds them from the sound metadata and `song_labels.py` recovers most of their names. Listen in game: a found bank can be talk or an ident.
- Every radio text table exists once per language; `song_labels.py` writes all copies.
- A store name like `ttdb_ui.ttpf` exists more than once in the game (pack folders): always give SixNG the full store path.

## Other radio mods

- Runtime radio mods that work by fingerprints of the original audio (for example GTA6 Custom Radio with `game_sound=1`, whose Custom station reuses Back Country Radio's songs and DJ) do not recognize a replaced station's new audio. If Back Country Radio (`back_country_radio`) is replaced, such a mod can play the replaced songs on its own station instead of the user's music. Leave that station unchanged, or set `game_sound=0` in that mod. Ask the user if they use such a mod before replacing `back_country_radio`.

## When something fails

- `index does not match`: the SixNG indexes are from another copy or build; rebuild them from the game copy used as `game`.
- Text `does not fit`: use shorter names, or the run's `--shorten` (already on in `replace_stations.py`).
- `No song records found` / `not a sound metadata file`: another build; find the schema 166 file in the audio-meta `index.jsonl` and pass its offset with `--meta` to `find_hidden_banks.py` and `patch_song_lengths.py`.
