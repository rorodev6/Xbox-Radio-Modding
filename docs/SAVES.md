# Save backup and import

The radio archive patch does not require a particular save. A car-accessible save simply makes testing easier.

1. Close the game.
2. Identify the runtime's actual data folder in its settings or startup log.
3. Back up the entire title directory before changing it.
4. Extract the save ZIP into a temporary directory.
5. Find the saves directory inside the extracted title directory.
6. Replace the test profile's saves directory with that directory. Avoid nesting an extra title ID or parent folder.
7. Launch, confirm the expected progress, enter a car and test the station.

The title ID in the local experiments was 7952987A. Common paths from those experiments were:
- Vertex default: %LOCALAPPDATA%\Vertex\App\data\7952987A\saves
- Amd Roro Victory default: %LOCALAPPDATA%\victory\data\7952987A\saves
- Scarlett launcher default: %LOCALAPPDATA%\victory-scarlett\data\7952987A\saves
- A custom --data-dir changes the path. The runtime log is the authoritative reference.

The Mandy ZIP previously used was arranged as:
Mandy Save/victory/data/7952987A/saves/0009000000000001/00000000-0000-0000-0000-00007952987a/

The folders under that path included Player, SARC and profile settings records. Copy the complete saves directory as a unit. The ZIP also contained storage/settings/settings.xml, which can overwrite graphics preferences. Import that only if needed and after a backup.

A save named Mandy does not install a character model or a radio. Game archive modifications are separate. No save is shipped in this repository.
