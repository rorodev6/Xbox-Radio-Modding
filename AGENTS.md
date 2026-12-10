# Agent instructions

## Scope

Build and maintain a radio archive modification toolkit. Outputs must work through the runtime's existing game-path selection. Do not require patches to the runtime or fork executable.

## Required workflow

- Read README.md and docs/FORMAT.md before editing.
- Work from a user-supplied extracted build. Keep the original read-only.
- Use ordinary game copies. Never write through hard links, junctions or symlinks.
- Prepare all banks and validate them before installing an archive.
- Verify backup and output hashes. Preserve the first backup.
- Change one component at a time: audio, logo, or text.
- Use indexes from the exact build. Reject unknown layouts.
- Keep checks enabled; run Python without -O.
- Respect existing game saves and graphics settings.
- Verify the launcher uses the modified game path.
- Distinguish archive validation, successful decoding and actual playback.
- Report unresolved tracks explicitly. Named-bank coverage is incomplete.
- Re-export a prepared logo and inspect it before installing.
- Test station changes and a fresh launch. Do not call a mod complete from the title screen.
- Keep attribution and compatible license notices for copied research code.

## Publication

Commit only tools, documentation and tests with synthetic data. Never include a game executable, archive, texture, save, music file, artwork, proprietary SDK, token, personal path or streaming trace.

## Skill

To replace stations for a user, follow .claude/skills/replace-radio-stations/SKILL.md.

## Checks

python -m py_compile tools/prepare_radio.py tools/opus_bank.py tools/prepare_logo.py tools/install.py tools/prepare_text.py tools/logo_bc7.py tools/find_hidden_banks.py tools/build_stations.py tools/patch_song_lengths.py tools/song_labels.py tools/build_logos.py tools/replace_stations.py
python tools/prepare_radio.py --help
python tools/prepare_logo.py --help
python tools/install.py --help
python tools/prepare_text.py --help

Use a synthetic archive or a temporary user-supplied local copy for functional validation. Do not download songs for tests. Keep test outputs outside the repository.

## Known unfinished work

Song titles and artists are patched by tools/prepare_text.py. Station names can only be replaced by text of the same length or shorter (their table has no spare space). Name-based discovery misses hidden banks; tools/find_hidden_banks.py finds them from the sound metadata. Listen in game: a found bank can be talk or an ident.


## Exact archive targets and PNG workflow

Interpret GAME_COPY as the selected extracted Xbox game folder containing game_scarlett_master.exe.

- Music input is a user-supplied audio file. Prepare interleaved Opus banks with tools/prepare_radio.py and install its audio.rpf to GAME_COPY/audio.rpf.
- Logo input is a user-supplied PNG. Convert it to a 256×256 BC1 DDS with Pillow, tile it with tools/tile_logo.rs and the matching external SixNG gfx10.rs, then use tools/prepare_logo.py to produce a new ttdb_ui.ttpf.
- Install that generated store to GAME_COPY/data/ttdb/ui/ttdb_ui.ttpf. Do not copy the PNG or DDS into the game and claim installation.
- Flash FM's measured logo hash is 3deba55f48dff63c. Radio La Ola's is 126e65a7c5022869. Verify by export and visual inspection before writing. Both measured slots use one mip and S4K BC1_UNORM.
- Retain the output from the first station when preparing the next station. Apply additional logos to the current modified UI store to preserve earlier artwork.
- Station names, artists and track titles live in localized text tables in GAME_COPY/data.rpf. tools/prepare_text.py replaces song titles and artists in the radio text table; never move a zlib chunk of a text resource. Preserve the first backup at GAME_COPY/data.rpf.before-radio.bak.
- Preserve the first backups at GAME_COPY/audio.rpf.before-radio.bak and GAME_COPY/data/ttdb/ui/ttdb_ui.ttpf.before-radio.bak.
- Launch the executable from GAME_COPY using the user's chosen compatible runtime. Do not overwrite any runtime executable or modify fork source to install these archives.
- Record the chosen station, actual target paths, logo hash and bank manifest. In the final report distinguish on-disk verification, round-trip decode and in-game validation.

The complete step-by-step commands are in docs/INSTALL.md.
