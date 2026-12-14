# LumaDub

Create a synchronized Spanish narration track from an English video or audio recording. LumaDub runs on a Linux CPU and keeps all processing on your computer. The portable AppImage includes the speech, translation and synthesis models.

[Download LumaDub for Linux x86-64](https://github.com/eealanoca/LumaDub/releases/latest) · [Components and licenses](COMPONENTS.md)

![LumaDub showing two completed dubbing jobs](docs/interface.png)

## Run the app

1. Download `LumaDub-x86_64.AppImage` and `SHA256SUMS` from the same release. Save both files together in a writable folder.
2. Open a terminal in that folder and run the commands below. If the checksum check fails, download the files again before launching.
3. Use **Add videos** or drop files onto the window. Select one or more files and choose a mode.

```sh
sha256sum -c SHA256SUMS
chmod +x LumaDub-x86_64.AppImage
./LumaDub-x86_64.AppImage
```

Use an x86-64 Linux desktop with X11 or XWayland. If FUSE is unavailable, run `./LumaDub-x86_64.AppImage --appimage-extract-and-run`. Extraction requires about 1.7 GiB of temporary space. Allow additional space for source media, speech clips and audio exports.

## Choose a workflow

| Mode | What you get |
| --- | --- |
| **45 s preview** | A short voice sample in the Preview folder. |
| **Script only** | A timestamped transcript, editable Spanish text and review notes. |
| **Full dub** | A verified mono MP3 at 48 kHz and 192 kb/s. |

For technical recordings, run **Script only** first. Click the document icon, check the transcript and double-click the Spanish text to edit it. Save your changes, then run **Full dub**. Unchanged clips are reused. Stop a job at any point and run it again to resume.

The interface starts in English. **EN** and **ES** switch the interface language without changing the generated audio. Voice A is synthetic and narrates all speakers. The exported MP3 contains narration only. LumaDub leaves the original video intact.

## Find your files

LumaDub creates one folder per recording next to the AppImage. Files selected from elsewhere are copied into that folder. Removing an item from the queue leaves the files on disk.

| File | Purpose |
| --- | --- |
| `Script.tsv` | Source text, Spanish translation, timestamps and review flags |
| `Video - Spanish A.mp3` | Complete Spanish track for the recording named Video |
| `Timings.tsv` | Actual start, end and speed of each phrase |
| `Control.json` | Duration, levels, overlaps, silent phrases and checksums |
| `.lumadub/` | Cached work for resuming and editing |

Existing projects can retain their earlier filenames. Review names, numbers, equations and language changes against the original. Speech recognition can miss words and brief language switches. The audio checks verify timing and signal integrity, but they cannot establish translation accuracy.

## Command line

```sh
./LumaDub-x86_64.AppImage --diagnostics
./LumaDub-x86_64.AppImage --process --mode preview "Video.mp4"
./LumaDub-x86_64.AppImage --process --mode script "Video.mp4"
./LumaDub-x86_64.AppImage --process --mode full --workers 3 "Video.mp4"
./LumaDub-x86_64.AppImage --verify "Video/Video.mp4"
```

Use `--regenerate` with `--process` to repeat the mix and checks. Use `--workers 1` to reduce memory use. Verification decodes the complete MP3 without replacing it.

## Development

The source tree contains the Python code, tests and interface resources. The release supplies the prebuilt Python runtime, native libraries, fonts and model weights. To rebuild, place a release AppImage in the repository root. Use Python 3.12 and `mksquashfs` with Zstandard support.

```sh
python3 build.py --prepare
sh tests/run.sh "/path/to/first.mp4" "/path/to/second.mp4"
python3 build.py
```

The test runner uses short excerpts from two local recordings in an isolated folder under `.lumadub/`. It checks the interface, queue, translation, synthesis, editing and MP3 verification. Run `--prepare` again after source changes to refresh the staged app. The final build replaces the AppImage in the repository root. Keep personal projects outside the checkout.
