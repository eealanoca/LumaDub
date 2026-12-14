"""Interface preferences and optional Spanish translations."""

import json
from pathlib import Path
import os
import re

PREF = (
    Path(os.environ.get("LUMADUB_ROOT", Path(__file__).resolve().parents[2])) / ".lumadub" / "language"
)
LANGUAGES = ("en", "es")


def preference():
    try:
        value = PREF.read_text(encoding="ascii").strip()
        if value in LANGUAGES:
            return value
    except (OSError, UnicodeError):
        pass
    return "en"


current = preference()


def switch(code, save=False):
    global current
    if code not in LANGUAGES:
        raise ValueError(code)
    current = code
    if save:
        PREF.parent.mkdir(exist_ok=True, parents=True)
        temp = PREF.with_suffix(f".{os.getpid()}.tmp")
        temp.write_text(code + "\n", encoding="ascii")
        temp.replace(PREF)


ABOUT = "LumaDub 1.4.0  ·  Local dubbing\n\nCreate a Spanish MP3 track from English audio or video. Voice A is a single synthetic voice for all speakers.\n\nSelect the document icon to review the script. To resume a job, select the video and start it again.\n\nEach project is saved next to the app. EN and ES change the interface language. The audio is always in Spanish."
SPANISH = json.loads(Path(__file__).with_name("es.json").read_text(encoding="utf-8"))
ENGLISH = {value: key for key, value in SPANISH.items()}


def tr(key, *args):
    value = SPANISH.get(key, key) if current == "es" else ENGLISH.get(key, key)
    return value.format(*args) if args else value


def error(message):
    text = str(message)
    catalog = SPANISH if current == "es" else ENGLISH
    for template, translated in catalog.items():
        if "{}" in template:
            pattern = "(.+?)".join(re.escape(part) for part in template.split("{}"))
            match = re.fullmatch(pattern, text)
            if match:
                return translated.format(*match.groups())
    return tr(text)
