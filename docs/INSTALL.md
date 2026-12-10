# Install your radio

## 1. Prepare an ordinary copy

Close the runtime first. Copy your complete extracted Xbox game directory to a new folder. Use a normal copy, not hard links, junctions or symlinks. You will need substantial free disk space: audio.rpf in the tested build was about 28.5 GB, and preparation, installation and the first backup can require several copies of it.

The folder you launch must contain game_scarlett_master.exe. Installation changes only audio.rpf and, if requested, data/ttdb/ui/ttdb_ui.ttpf inside this copy.

## 2. Install tools

Install Python 3.12+ and FFmpeg with libopus. Confirm:

    python --version
    ffmpeg -version

Get a SixNG version that supports audio, audio-meta, names, audio-export and ttpf. The local experiments used SixNG v0.12.0. Use its --help if the syntax differs. Obtain SixNG through its project's official distribution and keep the same version for an index and its consuming commands.

In PowerShell, set your own paths:

    $game = 'D:\Games\MyXboxCopy'
    $work = 'D:\RadioWork'
    $sixng = 'D:\Tools\sixng.exe'

Build indexes from the exact game copy you intend to patch:

    & $sixng --game $game --work $work index common
    & $sixng --game $game --work $work index audio
    & $sixng --game $game --work $work audio audio --limit 0
    & $sixng --game $game --work $work audio-meta audio --out 'D:\RadioScan'
    & $sixng --game $game --work $work names

Audio scanning and name recovery can take several minutes. Read the JSON result for errors, because some versions return a zero process exit code with an error object.

## 3. Prepare the music

Run from this repository:

    python tools/prepare_radio.py --game 'D:\Games\MyXboxCopy' --work 'D:\RadioWork' --station flash_fm --track 'D:\Music\MyTrack.mp3' --ffmpeg 'D:\Tools\ffmpeg.exe' --out 'D:\RadioOutput\Flash'

For Radio La Ola, use radio_la_ola. The destination must be a NEW folder outside the game.

The script prepares compatible named banks, validates packet boundaries and writes a new audio.rpf and manifest.json. The source archive stays available. Every matched song receives your chosen audio. Audio loops to fill the original bank's duration; an individual song can restart or end at the original track boundary. DJ speech is retained.

To prepare a second station, first install the first output into your game COPY, rebuild indexes if the archive changed, then prepare the second station from that copy. Preparing both outputs from the original and installing them successively would overwrite the first replacement.

## 4. Install or restore

    python tools/install.py --game-copy 'D:\Games\MyXboxCopy' --prepared 'D:\RadioOutput\Flash\audio.rpf'

The installer keeps the first archive as audio.rpf.before-radio.bak, stages and hashes the new file, then replaces the active archive. A later installation retains that first backup. Close the game throughout installation.

Restore with:

    python tools/install.py --game-copy 'D:\Games\MyXboxCopy' --restore audio

Both restore and installation require temporary free space for a full archive.

## 5. Add a logo

This helper supports a 256×256, single-mip, BC1_UNORM or BC7_UNORM texture using S4K tiling and a zlib-backed chunk. Unsupported textures fail validation. Check the slot's dxgi_format in ui.json: 71 is BC1, 98 is BC7.

List textures:

    & $sixng --game $game --work $work ttpf 'data/ttdb/ui/ttdb_ui.ttpf' | Set-Content -Encoding utf8 'D:\RadioWork\ui.json'

Find the correct logo by exporting candidate hashes and viewing them. The experimental build used Flash FM hash 3deba55f48dff63c and Radio La Ola hash 126e65a7c5022869. Treat these as examples, verify the images on your build.

    & $sixng --game $game --work $work ttpf 'data/ttdb/ui/ttdb_ui.ttpf' --hash 3deba55f48dff63c --out 'D:\RadioWork\Preview'

Install Pillow. Copy tools/tile_logo.rs and SixNG's crates/sixng-core/src/gfx10.rs into a separate work folder. Run the following from that work folder. The supplied helper reads logo.dds and writes logo.tiled.

    python -m pip install Pillow
    python -c "from PIL import Image,ImageOps; ImageOps.fit(Image.open('my-logo.png').convert('RGB'),(256,256),Image.Resampling.LANCZOS).save('logo.dds',pixel_format='DXT1')"
    rustc -Awarnings tile_logo.rs -o tile_logo.exe

For a BC7 slot (dxgi_format 98) make logo.dds with the repository's BC7 helper instead of the Pillow line, then run tile_logo.exe the same way:

    python path\to\repository\tools\logo_bc7.py my-logo.png logo.dds
    .\tile_logo.exe

Back in the repository:

    python tools/prepare_logo.py --store 'D:\Games\MyXboxCopy\data\ttdb\ui\ttdb_ui.ttpf' --index 'D:\RadioWork\ui.json' --hash 3deba55f48dff63c --tiled 'D:\RadioWork\logo.tiled' --out 'D:\RadioOutput\Logo\data\ttdb\ui\ttdb_ui.ttpf'

Round-trip the prepared store with SixNG before installing:

    & $sixng --game 'D:\RadioOutput\Logo' ttpf 'data/ttdb/ui/ttdb_ui.ttpf' --hash 3deba55f48dff63c --out 'D:\RadioWork\LogoCheck'
    python tools/install.py --game-copy 'D:\Games\MyXboxCopy' --prepared 'D:\RadioOutput\Logo\data\ttdb\ui\ttdb_ui.ttpf'

Restore the logo store with --restore logo. Updating the logo does not update station names, track titles or artist names.

## 6. Launch with your runtime

Select MyXboxCopy/game_scarlett_master.exe in the runtime you already use. No fork source modifications are needed. Do not select your original dump by mistake.

For Vertex, where these CLI options are supported:

    & 'C:\Path\To\Vertex.exe' --game 'D:\Games\MyXboxCopy\game_scarlett_master.exe' --data-dir 'D:\RadioTestData' --no-save --start

For another fork, inspect its --help and select the modified game folder through its normal launcher. This project cannot guarantee every fork supports the build or the audio codec.

Open the radio selector in a car, choose the modified station and listen. Test several track changes, another vehicle and a fresh launch. Verify both logo and audio. Keep a note of any original song that still plays.

## 7. Change song titles and artists

Export the radio text table with SixNG and find the label hashes of the titles and artists you want to change (the song's original title and artist text identify them):

    & $sixng --game $game --work $work text data --only 1c1c010 -o 'D:\RadioWork\Text'

Write a JSON file of label hash -> new text, for example:

    {"316a03ca": "Battle", "7de99b44": "Dance With the Dead"}

Each track has its own title label (joaat of `<track id>s`) and artist label (`<track id>a`). Then prepare and install:

    python tools/prepare_text.py --game $game --work $work --resource 1c1c010 --labels 'D:\RadioWork\labels.json' --out 'D:\RadioOutput\Text'
    python tools/install.py --game-copy 'D:\Games\MyXboxCopy' --prepared 'D:\RadioOutput\Text\data.rpf'

The same tool works for other text tables (pass their id as --resource). Install the optional `deflate` package (`python -m pip install deflate`): it packs like the game. If a chunk does not fit, shorten some names; a table stored as one big chunk (such as station names) accepts only text of the same length or shorter. Restore with --restore text.

## 8. Replace whole stations in one run

tools/replace_stations.py does steps 3, 5 and 7 for many stations at once, from one config file. Every song gets its own bank and plays once to its end, hidden banks are filled too, the DJ waits for the real song end, song titles and artists (from file tags, else file names) and station names go into data.rpf, and logos are replaced. Add the data index and the logo index to your work folder first:

    & $sixng --game $game --work $work index data
    & $sixng --game $game --work $work ttpf 'data/ttdb/ui/ttdb_ui.ttpf' | Set-Content -Encoding utf8 'D:\RadioWork\ui.json'
    python -m pip install deflate

Write the config (format in `python tools/replace_stations.py --help`), check the plan, then build:

    python tools/replace_stations.py --config 'D:\RadioWork\stations.json' --plan-only
    python tools/replace_stations.py --config 'D:\RadioWork\stations.json'

Check, then install audio/audio.rpf, text/data.rpf and logo/data/ttdb/ui/ttdb_ui.ttpf from the output folder with install.py, one at a time. Build every time from the unmodified copy, with all stations in one config. The single tools (build_stations.py, patch_song_lengths.py, song_labels.py, build_logos.py) also run alone; each has --help. An agent skill for the whole job is in .claude/skills/replace-radio-stations/SKILL.md.

Other radio mods: Runtime radio mods that work by fingerprints of the original audio (for example GTA6 Custom Radio with `game_sound=1`, whose Custom station reuses Back Country Radio's songs and DJ) do not recognize a replaced station's new audio. If Back Country Radio (`back_country_radio`) is replaced, such a mod can play the replaced songs on its own station instead of the user's music. Leave that station unchanged, or set `game_sound=0` in that mod.

## Optional: replace hidden music banks

Some songs have no known bank name and keep playing the original. Export the audio metadata once, then find the hidden banks and pass them to prepare_radio.py:

    & $sixng --game $game --work $work audio-meta audio -o 'D:\RadioWork\AudioMeta'
    python tools/find_hidden_banks.py --game $game --work $work --out 'D:\RadioWork\hidden.json' flash_fm
    python tools/prepare_radio.py --game $game --work $work --station flash_fm --track 'D:\Music\my-song.mp3' --ffmpeg 'D:\Tools\ffmpeg.exe' --extra 'D:\RadioWork\hidden.json' --out 'D:\RadioOutput\FlashFM'

The sound metadata offset (default b02000) is the schema 166 file in the audio-meta index.jsonl; pass it with --meta if your build differs.
