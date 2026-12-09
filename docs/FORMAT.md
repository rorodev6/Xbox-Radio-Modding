# Format notes

## Audio

The game uses ADAT audio banks inside audio.rpf. A named radio container is associated with its bank through the audio metadata and name dictionary. The local tables include music in core.radiostation.flash_fm, its unlockables group and core.radiostation.radio_la_ola.

The supported music layout is interleaved Opus with one stereo substream. It uses 512 KiB music blocks containing a table of 2 KiB packet blocks. The writer preserves bank length, stream IDs, declared durations, format chunks and archive positions. It balances encoded packets between the existing packet blocks and rebuilds their sample-offset table. FFmpeg encodes stereo 48 kHz, 20 ms frames, constant bitrate up to 96 kb/s, reduced when required by the original capacity.

Not every music bank has a known name. On the measured build about a quarter of the song banks are missing from the name dictionary, so name-based discovery skips them and their original songs keep playing (for Flash FM: 59 named banks, 24 hidden). The sound metadata file (audio.rpf@b02000, schema 166) holds one record per song, marked by the bytes 02 23 b4 02 00 24 b4 02 00 08 0b 00. The u32 10 bytes before the marker is the joaat hash of the bank name, the u32 22 bytes before it is the song length in milliseconds. Records of one station are stored together, sorted by the hidden name, and banks in audio.rpf are sorted by name as well; tools/find_hidden_banks.py uses this to assign each unnamed record to its station.

A hidden name can often be recovered: it is `core.radiostation.<station>/<slug>`, where the slug is the lowercase song title with words joined by `_` (sometimes artist and title). Hashing slugs of the known track titles finds most of them.

The game plans DJ links and adverts from the length in the song record, not from the bank. A replacement longer than the original slot needs a new value there, or the DJ talks over its end. The toolkit keeps the original slot duration, so this does not apply to its output.

Source MP3 encoding is not preserved bit-for-bit. The new Opus data is lossy. The original slot's duration remains authoritative.

The reference encoder was adapted from the local Roro prototype, following SixNG's audio layout reader. Validation checks container shape, packet framing, stereo flags, sample counts, output lengths and hashes.

## UI textures

The logo lives in a separate RDS5 texture store, data/ttdb/ui/ttdb_ui.ttpf. ETPF lists a texture hash, dimensions, format and virtual address. RDS5 maps virtual chunks to physical archive offsets.

The logo tool replaces tiled BC1 bytes inside a supported zlib chunk, recompresses it and shifts subsequent physical offsets. It preserves the virtual locations and texture identity. Round-trip decode the generated file with SixNG to confirm the portrait or artwork before installation.

## Text

The station name, current song title and artist shown under the selector belong to localized text tables, not to the audio packet or PNG. Prior experiments located these labels but did not complete a reliable general-purpose text writer. The tools intentionally expose no title-renaming feature.

## Integrity

An audio output preserves bytes outside the selected bank ranges. The installer stores the first original archive, verifies its copy and swaps the prepared archive into place. It cannot prove a game is closed on every runtime. Close it yourself before installation.

These tools support the measured layout, not arbitrary future revisions. Index your own build and verify all outputs. In-game success for one song does not establish full station coverage.

## Toolkit checks

The published tools were checked with Python compilation and CLI help. Named-bank discovery returned 59 Flash FM entries on the local index. The generalized encoder prepared a silent replacement for a real local bank with preserved format and length. Staged installation and restoration passed on synthetic archives. The generic logo writer follows the locally round-trip-validated prototype; users must round-trip each generated store before installation. No complete gameplay run was performed with a newly prepared public-tool output.
