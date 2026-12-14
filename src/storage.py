"""Write English filenames for new work and read earlier projects in place."""

import csv
import json
from i18n import ENGLISH

OLD_KEYS = {
    "inicio_s": "start_s",
    "fin_s": "end_s",
    "espanol": "spanish",
    "revisar": "review",
    "referencia_s": "reference_s",
    "fin_ref_s": "reference_end_s",
    "velocidad": "speed",
    "guion_sha256": "script_sha256",
    "tiempos_sha256": "timings_sha256",
    "frases": "phrases",
    "solapamientos": "overlaps",
    "frases_sin_audio": "silent_phrases",
    "diferencia_ms": "difference_ms",
    "nombre": "name",
}


def compatible_path(folder, name, old):
    path = folder / name
    earlier = folder / old
    if not path.exists() and earlier.exists():
        return earlier
    return path


def script_path(folder):
    return compatible_path(folder, "Script.tsv", "Guion.tsv")


def timing_path(folder):
    return compatible_path(folder, "Timings.tsv", "Tiempos.tsv")


def preview_dir(folder):
    return compatible_path(folder, "Preview", "Muestra")


def track_path(folder):
    return compatible_path(folder, folder.name + " - Spanish A.mp3", folder.name + " - Español A.mp3")


def preview_track(folder):
    return compatible_path(preview_dir(folder), "Preview A.mp3", "Muestra A.mp3")


def normalize(record):
    return {OLD_KEYS.get(k, k): v for k, v in record.items()}


def read_metadata(path):
    record = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise ValueError("Invalid project metadata.")
    return normalize(record)


def records(stream):
    for row in csv.DictReader(stream, delimiter="\t"):
        data = normalize(row)
        if data.get("review"):
            data["review"] = ", ".join(ENGLISH.get(s, s) for s in data["review"].split(", "))
        yield data
