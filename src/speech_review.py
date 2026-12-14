"""Review new recordings against the script and retry accidental repetitions."""

import difflib
import json
import re
import unicodedata
import wave

import numpy as np

from core import (
    writejson,
    MODELS,
    generate,
    load_voice,
    report,
    pronunciation,
    clip_path,
    valid_wav,
)


def tokens(text):
    s = unicodedata.normalize("NFKD", text.casefold())
    return re.findall("[a-z0-9]+", "".join(c for c in s if not unicodedata.combining(c)))


def repetition(expected, heard):
    """Require an extra repeated phrase to preserve deliberate emphasis in the script."""
    a, b = tokens(expected), tokens(heard)
    if not a or not b:
        return False
    for op, i, j, k, l in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "insert" or l - k > 5:
            continue
        extra = b[k:l]
        if len(extra) == 1 and (len(extra[0]) < 3 or extra[0].isdigit()):
            continue
        if extra == b[l : l + len(extra)] or (k >= len(extra) and extra == b[k - len(extra) : k]):
            return True
        # A false start may differ slightly from the next word.
        if (
            len(extra) == 2
            and l + 1 < len(b)
            and b[k] == b[l]
            and len(b[k + 1]) >= 4
            and b[k + 1][:3] == b[l + 1][:3]
        ):
            return True
        if (
            len(extra) >= 2
            and k
            and l < len(b)
            and b[k - 1] == b[l - 1]
            and len(b[k]) >= 4
            and b[k][:3] == b[l][:3]
        ):
            return True
    return False


def stutter(expected, heard):
    """Ignore different word boundaries. Look for an extra syllable or a fused pair."""

    # A double vowel at a morpheme boundary is often spelled as one by ASR.
    def joined(words):
        return re.sub(r"([aeiou])\1", r"\1", "".join(words))

    a, b = tokens(expected), tokens(heard)
    if not a or not b:
        return False
    for op, i, j, k, l in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "replace":
            continue
        source, actual = joined(a[i:j]), joined(b[k:l])
        # e.g. "primero tenemos" -> "primemos". Require both outer edges.
        if (
            j - i == 2
            and l - k == 1
            and min(map(len, a[i:j])) >= 4
            and len(actual) >= 7
            and len(source) - len(actual) >= 3
            and any(
                source.startswith(actual[:cut]) and source.endswith(actual[cut:])
                for cut in range(3, len(actual) - 2)
            )
        ):
            return True
        width = len(actual) - len(source)
        if 2 <= width <= 5 and len(source) >= 6:
            for start in range(len(actual) - 2 * width + 1):
                if (
                    actual[start : start + width] == actual[start + width : start + 2 * width]
                    and actual[:start] + actual[start + width :] == source
                ):
                    return True
    return False


def new_digits(expected, original, candidate):
    """Reject a replacement take if it introduces an unsupported spoken digit."""
    equivalents = (
        "cero",
        "uno",
        "dos",
        "tres",
        "cuatro",
        "cinco",
        "seis",
        "siete",
        "ocho",
        "nueve",
    )

    def digits(text):
        return {
            str(equivalents.index(w)) if w in equivalents else w
            for w in tokens(text)
            if w.isdigit() or w in equivalents
        }

    return digits(candidate) - digits(expected) - digits(original)


def speech_issue(expected, heard):
    if not tokens(heard):
        return "Unrecognized speech"
    if repetition(expected, heard) or stutter(expected, heard):
        return "Check speech"
    # A missing negation matters even in an otherwise very similar take.
    before, after = tokens(expected), tokens(heard)
    if any(before.count(w) != after.count(w) for w in ("no", "nunca", "sin")):
        return "Check spoken negation"
    return ""


def read_review(base):
    path = base / "speech_review.json"
    if path.exists():
        with path.open(encoding="utf8") as stream:
            return json.load(stream)
    return {}


def load_samples(path):
    with wave.open(str(path), "rb") as f:
        y = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2")
        step = f.getframerate() / 16000
    return np.interp(np.arange(0, len(y), step), np.arange(len(y)), y).astype("f") / 32768


def recognize(model, groups):
    clips, parts, pos = [], [], 0
    pause = np.zeros(3200, dtype="f")
    for group in groups:
        begin = pos
        for _, _, _, y in group:
            parts.extend([pause, y])
            pos += len(pause) + len(y)
        parts.append(pause)
        pos += len(pause)
        clips.append(dict(start=begin / 16000, end=pos / 16000))
    seg, _ = model.transcribe(
        np.concatenate(parts),
        language="es",
        batch_size=6,
        clip_timestamps=clips,
        beam_size=1,
        without_timestamps=True,
        condition_on_previous_text=False,
    )
    outputs = list(seg)
    for c in clips:
        yield " ".join(
            s.text.strip() for s in outputs if c["start"] - 0.002 <= s.start < c["end"] - 0.002
        )


def batches(base, segments, notes):
    # Bound memory usage for long recordings.
    batch, group, n = [], [], 0
    for t, b, s in segments:
        path = clip_path(base, t, s)
        notes.pop(path.name, None)
        with wave.open(str(path), "rb") as wav:
            if wav.getnframes() > 29 * wav.getframerate():
                notes[path.name] = {"start_s": t, "issue": "Long take", "resolved": False}
                continue
        y = load_samples(path)
        if group and n + len(y) + 6400 > 28 * 16000:
            batch.append(group)
            group, n = [], 0
        if len(batch) == 6:
            yield batch
            batch = []
        group.append((t, b, s, y))
        n += len(y) + 3200
    if group:
        batch.append(group)
    if batch:
        yield batch


def review(base, segments, threads=3):
    """Confirm each phrase before replacing its WAV. Leave the script intact."""
    if not segments:
        return []
    from faster_whisper import WhisperModel, BatchedInferencePipeline

    engine = None
    model = BatchedInferencePipeline(
        model=WhisperModel(
            str(MODELS / "multi"),
            device="cpu",
            compute_type="int8",
            cpu_threads=min(threads, 4),
            local_files_only=True,
        )
    )
    notes = read_review(base)
    changes = []
    n = 0
    report("Checking speech", n, len(segments))
    for batch in batches(base, segments, notes):
        for group, text in zip(batch, recognize(model, batch)):
            n += len(group)
            if not speech_issue(" ".join(pronunciation(f[2]) for f in group), text):
                continue
            isolated = list(recognize(model, [[f] for f in group])) if len(group) > 1 else [text]
            for (t, b, s, y), transcript in zip(group, isolated):
                target = pronunciation(s)
                issue = speech_issue(target, transcript)
                if not issue:
                    continue

                def similarity(x):
                    return difflib.SequenceMatcher(
                        None, tokens(target), tokens(x), autojunk=False
                    ).ratio()

                entry = {"start_s": t, "issue": issue, "heard": transcript, "resolved": False}
                notes[clip_path(base, t, s).name] = entry
                if engine is None:
                    engine = load_voice(min(threads, 2))
                # Keep the voice and text but change the synthesis seed.
                for rev in (1, 2, 3, 4):
                    generate(engine, base, t, s, rev=rev)
                    alternative = clip_path(base, t, s, rev)
                    if valid_wav(alternative):
                        z = load_samples(alternative)
                        if (
                            0.75 * len(y)
                            <= len(z)
                            <= max(1.06 * len(y), min(1.15 * len(y), (b - t) * 16000))
                        ):
                            new = next(recognize(model, [[(t, b, s, z)]]))
                            if (
                                not speech_issue(target, new)
                                and not new_digits(target, transcript, new)
                                and similarity(new) >= 0.85
                                and similarity(new) > similarity(transcript)
                            ):
                                alternative.replace(clip_path(base, t, s))
                                entry.update(resolved=True, replacement=new)
                                changes.append(t)
                                break
                    alternative.unlink(missing_ok=True)
        report("Checking speech", n, len(segments))
    writejson(base / "speech_review.json", notes)
    if n < len(segments):
        report("Checking speech", len(segments), len(segments))
    return changes
