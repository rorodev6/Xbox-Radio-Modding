# Xbox Radio Workshop
### Your music. Your artwork. A local Xbox build.

A community toolkit by **Roro** for replacing existing radio music and station artwork in a locally supplied Xbox game build.

**[Start here](docs/INSTALL.md)** · **[How it works](docs/FORMAT.md)** · **[Troubleshooting](docs/TROUBLESHOOTING.md)** · **[Save guide](docs/SAVES.md)** · **[Agent instructions](AGENT.MD)**

---

## What you can make

| Component | Method | Status |
|---|---|---|
| Music | Re-encode your audio into an existing interleaved Opus bank | Tested locally with Flash FM and Radio La Ola |
| Station logo | Replace one BC1 texture inside the UI texture store | Portrait and single artwork tested locally |
| Track and artist text | Separate localized text resources | Research only; installer does not change text |
| Station name | Separate localized station label | Research only; installer does not change text |

The tools modify **game archives only**. Launch the resulting game folder with a compatible runtime or fork of your choice. No patched engine executable or custom audio player is installed.

Runtime compatibility depends on support for that Xbox build and its original audio codec. Local radio playback validation was performed with **Vertex**. Other forks have not been independently validated by this project.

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
