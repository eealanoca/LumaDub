"""Check uncertain speech and short exchanges with the multilingual model."""

import subprocess

import numpy as np

from core import FF, MODELS, report


def uncertain(group):
    confidence = [p for _, _, w, p in group if any(c.isalnum() for c in w)]
    if len(confidence) < 2:
        return False
    average = sum(confidence) / len(confidence)
    return average < 0.48 or (average < 0.68 and sum(p < 0.45 for p in confidence) >= 3)


def exchanges(groups):
    """Collect short turns separated by pauses without feeding silence to Whisper."""
    run = []
    seconds = 0
    for i, group in enumerate(groups):
        start, end = group[0][0], group[-1][1]
        span = end - start + 1.15
        if run and (end - start > 5 or seconds + span > 28 or start - groups[i - 1][-1][1] > 40):
            if len(run) >= 3 and any(uncertain(groups[j]) for j in run):
                yield run
            run, seconds = [], 0
        if end - start <= 5:
            run.append(i)
            seconds += span
    if len(run) >= 3 and any(uncertain(groups[j]) for j in run):
        yield run


def check_language(video, groups, duration_s, threads):
    """Return {row: requires_confirmation}. Never guess the meaning of a switch."""
    windows = []
    for i, group in enumerate(groups):
        if not uncertain(group):
            continue
        a, b = group[0][0], group[-1][1]
        if (
            windows
            and i == windows[-1][-1] + 1
            and a - groups[i - 1][-1][1] <= 3
            and b - groups[windows[-1][0]][0][0] <= 23
        ):
            windows[-1].append(i)
        else:
            windows.append([i])
    if not windows:
        return {}
    from faster_whisper import WhisperModel

    detector = WhisperModel(
        str(MODELS / "multi"),
        device="cpu",
        compute_type="int8",
        cpu_threads=min(3, threads),
        local_files_only=True,
    )

    def excerpt(first, last):
        start = max(0, groups[first][0][0] - 0.45)
        end = min(duration_s, groups[last][-1][1] + 0.7)
        if first:
            start = max(start, groups[first - 1][-1][1])
        if last + 1 < len(groups):
            end = min(end, groups[last + 1][0][0])
        cmd = FF + [
            "-ss",
            str(start),
            "-i",
            video,
            "-t",
            str(end - start),
            "-vn",
            "-ar",
            "16000",
            "-ac",
            "1",
            "-f",
            "f32le",
            "-",
        ]
        return np.frombuffer(subprocess.check_output(cmd), dtype="<f4")

    turns = list(exchanges(groups))
    changes = {}
    total = len(windows) + len(turns)
    for j, indices in enumerate(windows + turns):
        combined = j >= len(windows)
        audio = (
            np.concatenate([excerpt(i, i) for i in indices])
            if combined
            else excerpt(indices[0], indices[-1])
        )
        if len(audio) >= 16000:
            lang, prob, options = detector.detect_language(audio=audio)
            en = dict(options).get("en", 0)
            strong = lang != "en" and prob >= 0.75 and en < 0.1 and len(audio) >= 6 * 16000
            if strong or (not combined and lang != "en" and prob >= 0.25 and en < 0.2):
                for i in indices:
                    changes[i] = strong or changes.get(i, False)
        report("Checking language", j + 1, total)

    # A longer, independently suspicious turn can belong to the same exchange.
    confirmed = {i for i in changes if changes[i]}
    for i in changes:
        if i - 1 in confirmed and groups[i][0][0] - groups[i - 1][-1][1] <= 5:
            changes[i] = True
        if i + 1 in confirmed and groups[i + 1][0][0] - groups[i][-1][1] <= 5:
            changes[i] = True
    return changes
