"""LumaDub app and batch entry point."""

import storage
from pathlib import Path
from functools import lru_cache
import os, sys, json, shutil, hashlib, fcntl, argparse, contextlib, time

PROJECT_ROOT = Path(os.environ.get("LUMADUB_ROOT", Path(__file__).resolve().parents[2])).resolve()
EXTENSIONS = {
    ".mp4",
    ".mkv",
    ".mov",
    ".avi",
    ".webm",
    ".m4v",
    ".m4a",
    ".wav",
    ".mp3",
    ".flac",
    ".ts",
    ".mpg",
    ".mpeg",
    ".ogg",
}
MODES = ["full", "preview", "script"]


def discover():
    """Find saved projects and new files next to the application."""
    paths = sorted(
        p for p in PROJECT_ROOT.iterdir() if not p.name.startswith(".") and not p.is_symlink()
    )
    for p in paths:
        if p.is_dir():
            for f in sorted(p.iterdir()):
                if (
                    f.stem == p.name
                    and f.suffix.lower() in EXTENSIONS
                    and f.is_file()
                    and not f.is_symlink()
                ):
                    yield f
    for p in paths:
        if (
            p.suffix.lower() in EXTENSIONS
            and p.is_file()
            and not p.stem.endswith((" - Spanish A", " - Español A"))
        ):
            yield p


def project_dir(video):
    if (
        video.stem in ("", ".", "..")
        or video.stem.startswith(".")
        or video.suffix.lower() not in EXTENSIONS
    ):
        raise ValueError("Choose a supported audio or video file with a visible name.")
    folder = PROJECT_ROOT / video.stem
    if any(
        f.is_symlink()
        for f in (
            folder,
            folder / ".lumadub",
            folder / "Muestra",
            folder / "Preview",
            folder / "Guion.tsv",
            folder / "Script.tsv",
        )
    ) or (folder.exists() and not folder.is_dir()):
        raise ValueError("The project folder already contains a file with this name.")
    if folder.exists() and not (folder / video.name).exists():
        if any(f.name != ".lumadub" for f in folder.iterdir()):
            raise ValueError("The destination folder is in use. Rename this video.")
    return folder


def output_path(p, mode="full"):
    if mode == "script":
        return storage.script_path(p)
    if mode == "preview":
        return storage.preview_track(p)
    return storage.track_path(p)


def status(p, mode):
    media = output_path(p, mode)
    if not media.is_file():
        return ""
    if mode == "script":
        return "Script ready"
    try:
        data = storage.read_metadata(media.parent / "Control.json")
        script = storage.script_path(media.parent)
        if not isinstance(data, dict):
            return "Unverified"
        if data.get("script_sha256") != checksum(script):
            return "Script changed"
        if mode == "preview" and (storage.script_path(p)).is_file():
            source = media.parent / ".lumadub" / "preview.sha256"
            if not source.is_file() or source.read_text() != checksum(storage.script_path(p)):
                return "Script changed"
        timings = storage.timing_path(media.parent)
        if (
            not timings.is_file()
            or data.get("sha256") != checksum(media)
            or data.get("phrases", 0) <= 0
            or data.get("overlaps") != 0
            or data.get("silent_phrases") != 0
            or not abs(data["difference_ms"]) <= 2
            or ("timings_sha256" in data and checksum(timings) != data["timings_sha256"])
        ):
            return "Unverified"
        if "timings_sha256" not in data:
            from mixing import read_timings
            from core import read_script

            read_timings(timings, read_script(script))
        return "Preview ready" if mode == "preview" else "Audio ready"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "Unverified"


def is_ready(p, mode):
    return status(p, mode) in ("Script ready", "Audio ready", "Preview ready")


@contextlib.contextmanager
def project_lock(p):
    base = p / ".lumadub"
    base.mkdir(exist_ok=True, parents=True)
    with (base / "en_uso").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Another window is using this project.")
        yield base


def import_media(video, p, base):
    from core import report

    dest = p / video.name
    stat = video.stat()
    if dest.exists():
        if dest.is_symlink():
            raise ValueError("The destination path is a link.")
        if not video.samefile(dest):
            if stat.st_size != dest.stat().st_size or checksum(video) != checksum(dest):
                raise ValueError("A different video has the same name. Rename the new video.")
    else:
        temp_file = base / "import.part"
        with video.open("rb") as src, temp_file.open("wb") as dst:
            while b := src.read(4 * 1024**2):
                dst.write(b)
                report("Importing", dst.tell(), stat.st_size)
        if temp_file.stat().st_size != stat.st_size:
            raise IOError("Could not finish copying the original.")
        if dest.exists():
            raise ValueError("The destination has changed.")
        temp_file.replace(dest)
    metadata = storage.compatible_path(base, "source.json", "origen.json")
    info = {"name": dest.name, "bytes": dest.stat().st_size, "sha256": checksum(dest)}
    if metadata.exists() and storage.read_metadata(metadata) != info:
        raise ValueError("The original has changed. Use a new name to create a separate project.")
    from core import writejson

    if not metadata.exists():
        writejson(metadata, info)
    return dest


@lru_cache(maxsize=96)
def _checksum(path, identity):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def checksum(path):
    st = path.stat()
    # Same-size edits can share timestamps on coarse filesystems.
    if st.st_size < 1048576 or time.time_ns() - st.st_ctime_ns < 2_000_000_000:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    return _checksum(path, (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))


def verify_project(video, mode):
    """Check an existing export without updating project files."""
    from core import length, read_script
    from mixing import verify, read_timings

    p = project_dir(Path(video).resolve(strict=True))
    dest = output_path(p, mode)
    if mode == "script" or not is_ready(p, mode):
        raise ValueError("Check the MP3, script and verification files.")
    metadata = storage.read_metadata(
        storage.compatible_path(p / ".lumadub", "source.json", "origen.json")
    )
    original = p / metadata["name"]
    if checksum(original) != metadata["sha256"] or checksum(Path(video)) != metadata["sha256"]:
        raise ValueError("The original has changed. Use a new name to create a separate project.")
    d = length(original)
    d = min(45, d) if mode == "preview" else d
    data = storage.read_metadata(dest.parent / "Control.json")
    marks = read_timings(
        storage.timing_path(dest.parent), read_script(storage.script_path(dest.parent))
    )
    result = verify(dest, d, marks)
    if (
        result["sha256"] != data["sha256"]
        or len(marks) != data["phrases"]
        or abs(d - data["video_s"]) > 0.002
    ):
        raise ValueError("Check the MP3, script and verification files.")
    return result


def run_project(video, mode="full", workers=3, force=False):
    from core import transcribe, report, read_script, narrate, length
    from translation import segment, translate, save, check_language
    from mixing import mix

    video = Path(video).expanduser().resolve(strict=True)
    dur = length(video)
    p = project_dir(video)
    with project_lock(p) as base:
        media = import_media(video, p, base)
        dest = output_path(p, mode)
        if is_ready(p, mode) and not force:
            control = dest.parent / "Control.json"
            if mode == "script" or json.loads(control.read_text())["sha256"] == checksum(dest):
                report("Done", 1, 1, str(dest))
                return dest
        if mode == "preview":
            dur = min(45.0, dur)
            base = storage.preview_dir(p) / ".lumadub"
            base.mkdir(parents=True, exist_ok=True)
        script = storage.script_path(dest.parent)
        threads = min(6, max(1, (os.cpu_count() or 4) // 2))
        if mode == "preview" and (storage.script_path(p)).is_file():
            signature = checksum(storage.script_path(p))
            originals = read_script(storage.script_path(p), check_through=dur + 0.001)
            preview = [[t, b, s, "", ""] for t, b, s in originals if b <= dur + 0.001]
            if not preview:
                raise ValueError("No complete phrases in the first 45 seconds.")
            save(preview, script)
            (base / "preview.sha256").write_text(signature)
        if not script.exists():
            report("Transcribing", 0, dur)
            tokens = transcribe(media, base, dur, threads)
            groups = list(segment(tokens))
            changes = check_language(media, groups, dur, threads)
            report("Translating", 0, len(groups))
            rows = translate(groups, base, threads, changes)
            if script.exists():
                raise ValueError("The script changed during translation.")
            save(rows, script)
        data = read_script(script, check_through=None if mode == "script" else float("inf"))
        if mode != "script":
            previous = checksum(script)
            narrate(base, data, num=workers)
            if checksum(script) != previous:
                raise ValueError(
                    "The script has changed. Regenerate the audio to include your edits."
                )
            mix(base, data, dur, dest, script, previous)
        report("Done", 1, 1, str(dest))
        return dest


def main():
    import i18n
    from i18n import tr

    lang = argparse.ArgumentParser(add_help=False)
    lang.add_argument(
        "--lang", choices=i18n.LANGUAGES, default=i18n.current, help=argparse.SUPPRESS
    )
    # Accept old command lines without exposing a second set of options in help.
    legacy = {
        "--idioma": "--lang",
        "--procesar": "--process",
        "--modo": "--mode",
        "--procesos": "--workers",
        "--regenerar": "--regenerate",
        "--diagnostico": "--diagnostics",
        "--verificar": "--verify",
        "--prueba-ui": "--screenshot",
    }
    argv = [legacy.get(a, a) for a in sys.argv[1:]]
    for i, arg in enumerate(argv[:-1]):
        if arg == "--mode":
            argv[i + 1] = {"completo": "full", "guion": "script", "muestra": "preview"}.get(
                argv[i + 1], argv[i + 1]
            )
    i18n.switch(lang.parse_known_args(argv)[0].lang)
    parser = argparse.ArgumentParser(
        prog="LumaDub", description=tr("Dub English audio and video into Spanish with voice A")
    )
    parser.add_argument("videos", nargs="*")
    parser.add_argument(
        "--lang",
        choices=i18n.LANGUAGES,
        default=i18n.current,
        help=tr("Interface language for this session"),
    )
    parser.add_argument("--process", action="store_true", help=tr("Run without opening a window"))
    parser.add_argument(
        "--mode",
        choices=MODES,
        default="full",
        help="Choose a full dub, a short preview or an editable script.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        choices=range(1, 7),
        default=3,
        help="Number of speech synthesis workers.",
    )
    parser.add_argument(
        "--regenerate",
        action="store_true",
        help=tr("Remix and verify using the existing script and cached voice segments"),
    )
    parser.add_argument(
        "--diagnostics", action="store_true", help="Check the bundled models and libraries."
    )
    parser.add_argument(
        "--verify", action="store_true", help=tr("Verify existing audio without changing it")
    )
    parser.add_argument("--screenshot", metavar="PNG", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    PROJECT_ROOT.mkdir(parents=True, exist_ok=True)
    if args.diagnostics:
        from core import MODELS, FF, load_voice
        import av, ctranslate2, supertonic, sentencepiece, faster_whisper, subprocess
        from PyQt5 import QtWidgets

        if not all(
            (MODELS / f / "model.bin").is_file() for f in ["whisper", "multi", "translation"]
        ):
            raise ValueError(tr("Missing models"))
        subprocess.run(FF + ["-version"], stdout=subprocess.DEVNULL, check=True)
        load_voice(1)
        print("LumaDub • " + tr("Models, voice, video and interface available."))
        return 0
    if args.process or args.verify:
        from core import ReviewRequired

        if not args.videos:
            parser.error(tr("Select at least one video."))
        failed = False
        for video in args.videos:
            try:
                if args.verify:
                    print(json.dumps(verify_project(video, args.mode), ensure_ascii=False))
                else:
                    run_project(video, args.mode, args.workers, args.regenerate)
            except ReviewRequired as e:
                print(json.dumps(["Check language", 0, 1, str(e)], ensure_ascii=False), flush=True)
                failed = True
            except Exception as e:
                print(json.dumps(["Error", 0, 1, i18n.error(e)], ensure_ascii=False), flush=True)
                failed = True
        return int(failed)
    from window import launch

    return launch(args)


if __name__ == "__main__":
    sys.exit(main())
