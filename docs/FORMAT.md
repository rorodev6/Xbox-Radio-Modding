# Format notes

## Audio

The game uses ADAT audio banks inside audio.rpf. A named radio container is associated with its bank through the audio metadata and name dictionary. The local tables include music in core.radiostation.flash_fm, its unlockables group and core.radiostation.radio_la_ola.

The supported music layout is interleaved Opus with one stereo substream. It uses 512 KiB music blocks containing a table of 2 KiB packet blocks. The writer preserves bank length, stream IDs, declared durations, format chunks and archive positions. It balances encoded packets between the existing packet blocks and rebuilds their sample-offset table. FFmpeg encodes stereo 48 kHz, 20 ms frames, constant bitrate up to 96 kb/s, reduced when required by the original capacity.

Source MP3 encoding is not preserved bit-for-bit. The new Opus data is lossy. The original slot's duration remains authoritative.

The reference encoder was adapted from the local Roro prototype, following SixNG's audio layout reader. Validation checks container shape, packet framing, stereo flags, sample counts, output lengths and hashes.

## UI textures

The logo lives in a separate RDS5 texture store, data/ttdb/ui/ttdb_ui.ttpf. ETPF lists a texture hash, dimensions, format and virtual address. RDS5 maps virtual chunks to physical archive offsets.

Most station logos are 256×256 BC1_UNORM (32 KiB). Some are BC7_UNORM (64 KiB): on the measured build Stockyard FM (105acb2a26a0e144) and Vice City FM (c176ec7c3d4760fc). Both use S4K tiling; SixNG's gfx10 layout with 8 or 16 bytes per block gives the order (checked against a probe texture decoded by SixNG). The logo tool replaces tiled BC1 or BC7 bytes inside a supported zlib chunk, recompresses it and shifts subsequent physical offsets. It preserves the virtual locations and texture identity. Round-trip decode the generated file with SixNG to confirm the portrait or artwork before installation.

## Text

The station name, current song title and artist shown under the selector belong to localized text tables, not to the audio packet or PNG. Prior experiments located these labels but did not complete a reliable general-purpose text writer. The tools intentionally expose no title-renaming feature.

## Integrity

An audio output preserves bytes outside the selected bank ranges. The installer stores the first original archive, verifies its copy and swaps the prepared archive into place. It cannot prove a game is closed on every runtime. Close it yourself before installation.

These tools support the measured layout, not arbitrary future revisions. Index your own build and verify all outputs. In-game success for one song does not establish full station coverage.

## Toolkit checks

The published tools were checked with Python compilation and CLI help. Named-bank discovery returned 59 Flash FM entries on the local index. The generalized encoder prepared a silent replacement for a real local bank with preserved format and length. Staged installation and restoration passed on synthetic archives. The generic logo writer follows the locally round-trip-validated prototype; users must round-trip each generated store before installation. No complete gameplay run was performed with a newly prepared public-tool output.
