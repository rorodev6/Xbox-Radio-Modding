# Troubleshooting

| Symptom | Check |
|---|---|
| Original songs still play | Confirm the loaded game folder, match the exact song's audio reads to the manifest, check unlockable or unnamed banks. |
| Logo changes but title does not | Expected. The title is in a separate localized text table. |
| Track changes too soon | The original bank duration was retained. |
| A song loops | The replacement loops to fill the original bank. |
| No matching music banks | Rebuild audio, audio-meta and names indexes from the selected build. |
| Assertion or unsupported layout | Keep the failed output separate. Investigate the changed layout before proceeding. |
| Crash after install | Restore the archive, reproduce with the same save and runtime settings, compare logs. A warning alone does not establish the cause. |
| File is in use | Close the game and retry installation. |
| Poor FPS during tracing | Trace only while diagnosing, then relaunch without tracing. |

## Read tracing

Some compatible forks, including the tested Vertex version, support VICTORY_DSTORAGE_LOG. It records file IDs and requests with archive offsets. VICTORY_READ_LOG=1 can also log ordinary archive reads in versions that implement it.

For Vertex, pass environment overrides through --env:

    --env "VICTORY_DSTORAGE_LOG=D:\RadioWork\streaming.tsv"

Return to a station that still plays an original song, note the title and time, and compare the latest audio.rpf reads against the bank offsets in manifest.json.

The stream log format used in the experiments:
- F records associate an internal file handle with a path.
- R records contain queue, sequence, file handle, source offset, source length, destination length, options, timestamps and result.
- Times are milliseconds since the Unix epoch.

A modified audio.rpf on disk is insufficient proof. Confirm that the runtime reads the modified folder and that the selected track's bank is inside the patched ranges. A station can contain additional banks whose names the index does not recover. Do not replace every unknown music bank in the archive; that can affect other stations, missions and cutscenes.

## Reporting an issue

Include tool versions, game archive sizes, station ID, displayed song and artist, replacement duration, error message and whether restoration fixes it. Provide relevant manifest entries and redacted trace excerpts. Avoid uploading game archives, saves, copyrighted media, personal paths or credentials.
