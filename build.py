"""Rebuild the Linux x86-64 AppImage in the local build directory."""

from pathlib import Path
import sys, shutil, subprocess as sp, os

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE
B = PROJECT_ROOT / ".lumadub/build"
A = B / "LumaDub.AppDir"
APP = PROJECT_ROOT / "LumaDub-x86_64.AppImage"
os.environ["APPIMAGELAUNCHER_DISABLE"] = "1"
B.mkdir(parents=True, exist_ok=True)
(B / "tmp").mkdir(exist_ok=True)
os.environ["TMPDIR"] = str(B / "tmp")


def copy_file(f, g):
    g = Path(g)
    g.parent.mkdir(parents=True, exist_ok=True)
    if not g.exists() or not Path(f).samefile(g):
        shutil.copy2(f, g)


def prepare():
    if not (A / "usr/lumadub/runtime").exists():
        if APP.exists():
            if (B / "squashfs-root").exists():
                raise ValueError("The build directory already contains an extraction.")
            sp.run([APP, "--appimage-extract"], cwd=B, check=True, stdout=sp.DEVNULL)
            (B / "squashfs-root").rename(A)
        else:
            raise FileNotFoundError(APP)
    package_dir = A / "usr/lumadub"
    for item in ("LEEME.md", "COMPONENTES.md", "VERIFICACION.md"):
        (package_dir / item).unlink(missing_ok=True)
    if (package_dir / "models/traduccion").is_dir():
        (package_dir / "models/traduccion").rename(package_dir / "models/translation")
    old_notice = package_dir / "fonts/LICENCIA"
    if old_notice.is_file():
        old_notice.rename(package_dir / "fonts/LICENSE")
    for previous in (package_dir / "src").glob("*.py"):
        if not (HERE / "src" / previous.name).is_file():
            previous.unlink()
    for module in (HERE / "src").iterdir():
        if module.suffix in (".py", ".json"):
            copy_file(module, package_dir / "src" / module.name)
    for filename in ("README.md", "COMPONENTS.md"):
        copy_file(HERE / filename, package_dir / filename)
    copy_file(HERE / "qtbase_es.qm", A / "usr/lumadub/qtbase_es.qm")
    copy_file(HERE / "LICENSE-QtTranslations", A / "usr/lumadub/LICENSE-QtTranslations")
    copy_file(HERE / "AppRun", A / "AppRun")
    (A / "AppRun").chmod(0o755)
    (A / "lumadub.desktop").write_text(
        "[Desktop Entry]\nName=LumaDub\nComment=Dub English audio and video into Spanish offline\nType=Application\nCategories=AudioVideo;Audio;\nIcon=lumadub\nExec=AppRun %F\nTerminal=false\n"
    )
    for name in ["lumadub.png", ".DirIcon"]:
        copy_file(HERE / "lumadub.png", A / name)


def package():
    # The official runtime provides the ELF header. Append SquashFS after it.
    tmp = B / "LumaDub.new"
    shutil.copyfile(A / "usr/lumadub/runtime", tmp)
    start = tmp.stat().st_size
    sp.run(
        [
            "mksquashfs",
            A,
            tmp,
            "-offset",
            str(start),
            "-noappend",
            "-comp",
            "zstd",
            "-Xcompression-level",
            "4",
            "-no-xattrs",
            "-all-root",
            "-processors",
            "2",
            "-no-progress",
            "-quiet",
        ],
        check=True,
    )
    with tmp.open("r+b") as f:
        f.write((A / "usr/lumadub/runtime").read_bytes())
        f.seek(start)
        if f.read(4) != b"hsqs":
            raise ValueError("Could not create the SquashFS image.")
    tmp.chmod(0o755)
    sp.run([tmp, "--appimage-version"], check=True)
    tmp.replace(APP)
    print(APP, APP.stat().st_size)


if __name__ == "__main__":
    prepare()
    if "--prepare" not in sys.argv:
        package()
