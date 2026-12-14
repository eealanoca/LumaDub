"""Align segments, equalize voice A and verify the decoded MP3."""

import subprocess as sp
import storage
from pathlib import Path
import csv, wave, math, hashlib
import numpy as np
from core import FF, clip_path, report, writejson

R = 48000
SPEED = 44894 / 44100


# Balanced voice profile
def filters():
    g = [
        1.898102,
        0.710309,
        1.102709,
        4.24794,
        -4.47829,
        -2.29522,
        3.87327,
        -3.74016,
        -0.0417,
        0.13927,
        0.53919,
        -4.35899,
        -2.31429,
        -0.88088,
        -1.53218,
        4.42760,
        4.42613,
        -0.8449,
        -0.8779,
    ]
    freq = np.array(
        [
            80,
            160,
            230,
            310,
            400,
            550,
            700,
            900,
            1100,
            1350,
            1600,
            1900,
            2200,
            2600,
            3000,
            3500,
            4200,
            5100,
            6000,
            7100,
        ]
    )
    bands = np.sqrt(freq[1:] * freq[:-1])
    db = 0.68 * np.convolve(np.pad(g, 1, mode="edge"), [0.20, 0.60, 0.20], mode="valid")
    db = np.clip(db, -3.4, 3.4)
    gain = np.interp(
        np.fft.rfftfreq(2048, 1 / R), [0, *bands, 9200, 13000, 24000], [db[0], *db, db[-1] * 0.7, 0, 0]
    )
    return (
        np.fft.fftshift(np.fft.irfft(10 ** (gain / 20)))[1024 - 384 : 1024 + 385] * np.hanning(769)
    ).astype("f")


H = filters()


def duration(p):
    with wave.open(str(p), "rb") as f:
        return f.getnframes() / f.getframerate() / SPEED


def plan(base, phrases, duration_s):
    t, b = np.array([(x, y) for x, y, s in phrases]).T
    if np.any(t >= duration_s) or b[-1] > duration_s + 0.15:
        raise ValueError("Some script timestamps fall outside the video.")
    d = np.array([duration(clip_path(base, x, s)) for x, y, s in phrases])
    # Use the local pause if recognition ends too early.
    # Respect the next speaker's start.
    latest_end = np.r_[t[1:], duration_s]
    b = b + np.minimum(
        np.minimum(np.maximum(0, latest_end - b - 0.08), 2.2), np.maximum(0, d + 0.39 - (b - t))
    )
    # Share small timing adjustments locally to avoid accumulating drift.
    a = t.copy().astype(float)
    sup = np.minimum(t + 0.78, b - 0.03)
    inf = np.maximum(t - 0.82, 0.0)
    limit = np.minimum(b + 0.68, duration_s)
    for i in range(80):
        margin = np.minimum(np.r_[a[1:], duration_s], limit) - a
        missing = np.maximum(0, d / 1.13 + 0.22 - margin)
        force = np.r_[0, missing[:-1] * (a[1:] <= limit[:-1])] - missing
        a = np.clip(a + 0.30 * force + 0.018 * (t - a), inf, sup)
    for i, (x, y, s) in enumerate(phrases):
        following = a[i + 1] if i + 1 < len(a) else duration_s
        space = min(following, limit[i]) - a[i]
        if space < 0.21:
            raise ValueError(f"Merge short phrases near {x:.2f} s in the script.")
        target = max(
            min(b[i], following) - a[i] - 0.40, space - 0.28 if d[i] / 1.22 > space - 0.28 else 0, 0.05
        )
        target = min(target, space - 0.10)
        v = np.clip(d[i] / target, 0.895, 1.22)
        v = max(v, d[i] / max(space - 0.16, space * 0.76))
        if abs(v - 1) < 0.01 and d[i] < space - 0.1:
            v = 1
        yield x, y, s, float(a[i]), float(min(following, limit[i])), float(v), float(d[i])


def fit_clip(base, row):
    x, y, s, a, b, v, d = row
    p = clip_path(base, x, s)
    limit = round((b - a) * R) - round(min(0.072, (b - a) * 0.12) * R)
    for attempt in range(4):
        af = "asetrate=44894,aresample=48000,highpass=f=60"
        k = v
        while k > 2:
            af += ",atempo=2"
            k /= 2
        if k != 1:
            af += f",atempo={k:.7f}"
        out = sp.check_output(FF + ["-i", p, "-af", af, "-ar", str(R), "-ac", "1", "-f", "f32le", "-"])
        q = np.frombuffer(out, dtype="<f4")
        if len(q) <= limit:
            break
        v *= len(q) / limit * 1.025
    if not 100 < len(q) <= limit:
        raise ValueError(f"Check the text length at {x:.2f} s.")
    q = np.convolve(q, H, mode="same")
    q *= 0.085 / max(0.001, np.sqrt(np.mean(q**2)))
    n = min(150, len(q) // 4)
    r = np.linspace(0, 1, n, dtype="f")
    q[:n] *= r
    q[-n:] *= r[::-1]
    delay = max(
        0,
        min(
            0.32,
            (min(max(y, x + len(q) / R), b) - a - len(q) / R) * 0.5,
            x + 0.84 - a,
            (limit - len(q)) / R,
        ),
    )
    return round((a + delay) * R), q, v


def read_timings(path, script):
    with path.open(encoding="utf-8-sig", newline="") as f:
        table = list(storage.records(f))
    if len(table) != len(script):
        raise ValueError("The timing table does not match the script.")
    marks = []
    last = 0
    for r, (x, y, text) in zip(table, script):
        begin, end = [round(float(r[k]) * R) for k in ("start_s", "end_s")]
        v = float(r["speed"])
        if not (
            x == float(r["reference_s"])
            and y == float(r["reference_end_s"])
            and text == r["spanish"]
            and last <= begin < end
            and math.isfinite(v)
            and v > 0
        ):
            raise ValueError("The timing table does not match the script.")
        marks.append((x, y, begin, end, v, text))
        last = end
    return marks


def verify(mp3, duration_s, marks):
    import av

    with av.open(str(mp3)) as media:
        stream = media.streams.audio[0]
        if (
            stream.sample_rate != R
            or stream.channels != 1
            or not stream.codec_context.name.startswith("mp3")
        ):
            raise ValueError("Unexpected MP3 format.")
    errors = []
    levels = []
    pos = 0
    peak = 0
    with sp.Popen(FF + ["-xerror", "-i", mp3, "-f", "s16le", "-"], stdout=sp.PIPE) as proc:

        def audio(n):
            nonlocal pos, peak
            power = 0
            while n:
                count = min(n, R * 12)
                v = np.frombuffer(proc.stdout.read(count * 2), dtype="<i2")
                if len(v) != count:
                    raise ValueError("Incomplete MP3.")
                peak = max(peak, int(v.max()), -int(v.min()))
                power += np.sum(v.astype("f") ** 2, dtype=np.float64)
                pos += count
                n -= count
            return power

        for i, (x, y, begin, end, tempo, s) in enumerate(marks):
            if not pos <= begin < end:
                raise ValueError(f"Overlap at {x} s.")
            audio(begin - pos)
            energy = audio(end - begin) / (end - begin)
            if energy < 100:
                raise ValueError(f"Missing audio at {x} s.")
            levels.append(10 * math.log10(energy / (32768**2)))
            errors.append(abs(begin / R - x))
            if i % 18 == 0:
                report("Verifying", i, len(marks))
        audio(max(0, round(duration_s * R) - pos))
        pos += len(proc.stdout.read()) // 2
    if proc.returncode or abs(pos / R - duration_s) > 0.002 or peak >= 32767 or max(errors) > 1:
        raise ValueError(f"Check failed. {pos} samples, peak {peak}, start offset {max(errors):.3f} s.")
    with mp3.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return dict(
        voice="A · Balanced",
        format="MP3 mono, 48 kHz, 192 kb/s",
        video_s=duration_s,
        decoded_audio_s=round(pos / R, 6),
        difference_ms=round(1000 * (pos / R - duration_s), 4),
        phrases=len(marks),
        overlaps=0,
        silent_phrases=0,
        offset_s=dict(
            zip(["median", "p95", "max"], np.round(np.percentile(errors, [50, 95, 100]), 4).tolist())
        ),
        peak_dBFS=round(20 * math.log10(peak / 32768), 2),
        phrase_rms_dBFS=np.round(np.percentile(levels, [0, 50, 100]), 2).tolist(),
        max_speed=round(max(x[4] for x in marks), 3),
        above_1_25=sum(1 for x in marks if x[4] > 1.25),
        sha256=digest,
    )


def mix(base, phrases, duration_s, dest, script, signature=None):
    signature = signature or hashlib.sha256(script.read_bytes()).hexdigest()
    rows = list(plan(base, phrases, duration_s))
    temp_file = base / "mix.part.mp3"
    marks = []
    cmd = FF + [
        "-y",
        "-f",
        "f32le",
        "-ar",
        str(R),
        "-ac",
        "1",
        "-i",
        "-",
        "-af",
        "loudnorm=I=-18:TP=-2:LRA=8,aresample=48000,apad,atrim=end_sample="
        + str(round(duration_s * R)),
        "-ar",
        str(R),
        "-ac",
        "1",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "192k",
        "-metadata",
        "language=spa",
        "-metadata",
        "title=" + dest.stem,
        temp_file,
    ]
    report("Syncing", 0, len(rows))
    with sp.Popen(cmd, stdin=sp.PIPE) as proc:
        pos = 0

        def silence(n):
            if n < 0:
                raise ValueError("The script contains overlapping timestamps.")
            while n > 0:
                m = min(n, 10 * R)
                proc.stdin.write(bytes(4 * m))
                n -= m

        for i, row in enumerate(rows):
            x, y, s = row[:3]
            begin, q, v = fit_clip(base, row)
            silence(begin - pos)
            proc.stdin.write(q.astype("<f4", copy=False).tobytes())
            pos = begin + len(q)
            marks.append((x, y, begin, pos, v, s))
            report("Syncing", i + 1, len(rows))
        silence(round(R * duration_s) - pos)
    if proc.returncode:
        raise ValueError("FFmpeg could not encode the audio.")
    result = verify(temp_file, duration_s, marks)
    result["script_sha256"] = signature
    with (base / "timings.part").open("w", encoding="utf8", newline="") as f:
        table = csv.writer(f, delimiter="\t")
        table.writerow(["reference_s", "reference_end_s", "start_s", "end_s", "speed", "spanish"])
        for x, y, begin, end, v, s in marks:
            table.writerow([x, y, round(begin / R, 5), round(end / R, 5), round(v, 4), s])
    result["timings_sha256"] = hashlib.sha256((base / "timings.part").read_bytes()).hexdigest()
    if hashlib.sha256(script.read_bytes()).hexdigest() != signature:
        raise ValueError("The script has changed. Regenerate the audio to include your edits.")
    temp_file.replace(dest)
    (base / "timings.part").replace(storage.timing_path(dest.parent))
    writejson(dest.parent / "Control.json", result)
    report("Verifying", len(rows), len(rows))
    return result
