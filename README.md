# Xbox Radio Workshop
### Your music. Your artwork. A local Xbox build.

A community toolkit by **Roro** for replacing existing radio music and station artwork in a locally supplied Xbox game build.

**[Start here](docs/INSTALL.md)** · **[How it works](docs/FORMAT.md)** · **[Troubleshooting](docs/TROUBLESHOOTING.md)** · **[Save guide](docs/SAVES.md)** · **[Agent instructions](AGENT.MD)**

---

## What you can make

| Component | Method | Status |
|---|---|---|
| Music | Re-encode your audio into an existing interleaved Opus bank | Tested locally with Flash FM and Radio La Ola |
| Station logo | Replace one BC1 or BC7 texture inside the UI texture store | BC1 and BC7 logos tested locally |
| Track and artist text | Replace strings in a localized text table of data.rpf | Radio table tested in game on one Xbox build (830 strings) |
| Station name | Same text tables (song_labels.py) | Only names of the same length or shorter fit |
| Whole stations | One song per bank, real song lengths, names and logos from one config (replace_stations.py) | Audio, lengths, song names and logos tested in game on one Xbox build |

The tools modify **game archives only**. Launch the resulting game folder with a compatible runtime or fork of your choice. No patched engine executable or custom audio player is installed.

Runtime compatibility depends on support for that Xbox build and its original audio codec. Local radio playback validation was performed with **Vertex**. Other forks have not been independently validated by this project.


## Exactly which game files do I replace?

Let **GAME_COPY** mean the extracted Xbox game folder containing **game_scarlett_master.exe**. Select that same executable in your launcher after installing.

| What you change | File you supply | Generated archive to install | Exact destination relative to GAME_COPY |
|---|---|---|---|
| Station music | Your MP3 or other FFmpeg-readable audio | audio.rpf from prepare_radio.py | **audio.rpf** |
| Station logo | Your PNG, converted to tiled BC1 | ttdb_ui.ttpf from prepare_logo.py | **data/ttdb/ui/ttdb_ui.ttpf** |
| Station name | Separate localized text labels | No supported output yet | Located in **data.rpf**; no text installer is provided |
| Song title and artist | JSON of label hash -> new text | data.rpf from prepare_text.py | **data.rpf** |

**The PNG is an input to the texture tool.** Convert it into the existing texture slot, then install the generated **ttdb_ui.ttpf** archive. Copying a PNG into the game directory will not replace the icon. Likewise, the MP3 must be encoded into the music banks before installing **audio.rpf**.

The resulting folder should look like this:

    GAME_COPY/
      game_scarlett_master.exe
      audio.rpf                         <- generated music archive
      data.rpf                          <- existing localized text archive
      data/
        ttdb/
          ui/
            ttdb_ui.ttpf                 <- generated logo texture store

Install the two prepared files while the game is closed:

    python tools/install.py --game-copy 'D:\Games\MyXboxCopy' --prepared 'D:\RadioOutput\Flash\audio.rpf'
    python tools/install.py --game-copy 'D:\Games\MyXboxCopy' --prepared 'D:\RadioOutput\Logo\data\ttdb\ui\ttdb_ui.ttpf'

The installer keeps **audio.rpf.before-radio.bak** next to audio.rpf and **ttdb_ui.ttpf.before-radio.bak** next to the UI store. Keep those backups for restoration.

### Logo slots from the validated local build

| Station shown in the selector | Internal audio station ID | UI texture hash |
|---|---|---|
| Flash FM | flash_fm | **3deba55f48dff63c** |
| Radio La Ola | radio_la_ola | **126e65a7c5022869** |

Both tested logo slots were **256×256, BC1_UNORM, one mip, S4K**, inside **data/ttdb/ui/ttdb_ui.ttpf**. Export the candidate hash with SixNG and view it before replacement. Verify the same properties in your build.

For a second logo, start from the **already modified** UI store and generate a new output file. For a second station, prepare from the **already modified** audio archive. Otherwise the second installation can undo the first one.

See [the full PNG conversion and audio preparation commands](docs/INSTALL.md).

## Honest coverage

The first Flash FM experiment replaced 59 named music banks. Custom radio playback and the portrait were confirmed in game. Later tests showed some original songs still playing. **59 patched banks does not mean complete station coverage.** Unknown container hashes, different music variants, and DJ speech must be traced individually.

The toolkit starts with named music banks discovered from your own files. It reports its exact coverage in a manifest.

## Requirements

- Windows, Python 3.12+, FFmpeg with libopus.
- A locally supplied extracted Xbox game build and enough storage for a separate copy and archive backups.
- SixNG for discovery and round-trip decoding. See the installation guide for the version-dependent commands.
- Logo preparation additionally needs Pillow, Rust and SixNG's matching gfx10.rs source.

No music, artwork, game archives, saves, executable, decoder binary or prebuilt patch is included. Supply your own files and distribute only content you have permission to share.

## Quick workflow

1. Close the game and duplicate the complete extracted game folder.
2. Build audio indexes from that copy with SixNG.
3. Prepare one station with tools/prepare_radio.py.
4. Install the archive with tools/install.py.
5. Point your chosen launcher at the copy's game_scarlett_master.exe.
6. Select the station in the car and validate several songs and transitions.

All commands and recovery steps are in **[the installation guide](docs/INSTALL.md)**.

## Credits and license

Audio and texture research used SixNG and local VIctory modding experiments. The logo helper compiles against the SixNG source you supply. Preserve its license and attribution when redistributing derived work.

This repository's code is provided under GPL-3.0, see [LICENSE](LICENSE). Third-party media and game assets retain their owners' rights. This is an independent community project.
