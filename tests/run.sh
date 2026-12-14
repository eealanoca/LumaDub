#!/bin/sh
# Run the pipeline and offscreen UI tests on two short clips.
set -eu
export APPIMAGELAUNCHER_DISABLE=1
cd "$(dirname "$0")/.."
base="$PWD"
export TMPDIR="$base/.lumadub/tmp"
mkdir -p "$TMPDIR"
work=$(mktemp -d "$base/.lumadub/test-XXXXXX")
export LUMADUB_ROOT="$work" HOME="$work" XDG_CACHE_HOME="$work/.cache"
export XDG_CONFIG_HOME="$work/.config" XDG_DATA_HOME="$work/.local/share"
export QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1
export XDG_RUNTIME_DIR="$work"
export TMPDIR="$work"
if [ "$#" -ne 2 ]; then
    echo 'Pass two video files.' >&2
    exit 2
fi
A="$base/.lumadub/build/LumaDub.AppDir"
if [ ! -f "$A/AppRun" ]; then
    (cd "$work" && "$base/LumaDub-x86_64.AppImage" --appimage-extract >/dev/null)
    A="$work/squashfs-root"
fi
export PYTHONHOME="$A/usr" PYTHONPATH="$A/usr/lumadub/src" LUMADUB_MODELS="$A/usr/lumadub/models"
export LD_LIBRARY_PATH="$A/usr/lib:$A/usr/lib/python3.12/site-packages/PyQt5/Qt5/lib"
export QT_PLUGIN_PATH="$A/usr/lib/python3.12/site-packages/PyQt5/Qt5/plugins"
export PATH="$A/usr/bin:$PATH"
export PYTHONNOUSERSITE=1 HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=2
"$A/usr/bin/python3.12" -B "$base/tests/test_pipeline.py"
mkdir "$work/inputs"
ffmpeg -nostdin -v error -i "$1" -t 36 -map 0:v:0 -map 0:a:0 -c copy "$work/inputs/Video 1.mp4"
ffmpeg -nostdin -v error -i "$2" -t 45 -map 0:v:0 -map 0:a:0 -c copy "$work/inputs/Video 2.mp4"
printf '%s\n' "$work"
"$A/usr/bin/python3.12" -B "$base/tests/test_ui.py" "$work"/inputs/*.mp4
