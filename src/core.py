import storage
from pathlib import Path
import os, sys, subprocess as sp, re, csv, json, hashlib, time, math
import numpy as np
from i18n import tr

ROOT = Path(__file__).resolve().parent
MODELS = Path(os.environ.get("LUMADUB_MODELS", ROOT.parent / "models"))
FF = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error"]


def length(video):
    import av

    with av.open(str(video)) as c:
        if not c.streams.audio:
            raise ValueError("This file has no audio track.")
        if not c.duration:
            raise ValueError("Could not read the video duration.")
        return c.duration / av.time_base


def writejson(path, data):
    tmp = path.with_suffix(".json.part")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    tmp.replace(path)


def report(stage, done, total, msg=""):
    print(json.dumps([tr(stage), done, total, msg], ensure_ascii=False), flush=True)


def merge_blocks(accumulated, tokens, split):
    """Merge overlapping recognition windows at a single word boundary."""
    if not accumulated:
        return list(tokens)
    if not tokens:
        return [p for p in accumulated if (p[0] + p[1]) / 2 < split]

    def key(w):
        return re.sub(r"[^\w]", "", w[2]).casefold()

    def center(w):
        return (w[0] + w[1]) / 2

    # The same term may fall on opposite sides of a cut on two passes.
    # Prefer an anchor with context over a single short match.
    anchors = []
    for i in range(len(accumulated) - 1, -1, -1):
        a = center(accumulated[i])
        if a < split - 2.4:
            break
        token = key(accumulated[i])
        if not token or a > split + 2.4:
            continue
        for j, w in enumerate(tokens):
            b = center(w)
            if b > split + 2.4:
                break
            if abs(a - b) > 0.8 or token != key(w):
                continue
            support = sum(
                0 <= i + d < len(accumulated)
                and 0 <= j + d < len(tokens)
                and key(accumulated[i + d]) == key(tokens[j + d])
                for d in (-1, 1)
            )
            if not support and abs(a - b) > 0.3:
                continue
            cost = abs((a + b) / 2 - split) + 2 * abs(a - b) - 0.7 * support
            anchors.append((cost, i, j))
    if anchors:
        _, i, j = min(anchors)
        return accumulated[: i + 1] + tokens[j + 1 :]
    return [p for p in accumulated if center(p) < split] + [p for p in tokens if center(p) >= split]


def normalize_words(tokens, duration_s):
    """Keep zero-duration text by attaching it to the adjacent segment."""
    normalized = []
    pending = []
    for a, b, text, prob in tokens:
        if not text.strip() or b < 0 or a > duration_s:
            continue
        a, b = max(0.0, a), min(duration_s, b)
        if normalized:
            a = max(a, normalized[-1][1])
        if b <= a:
            pending.append((a, text, prob))
            continue
        if pending:
            prefix = "".join(w for _, w, _ in pending)
            confidence = min(c for _, _, c in pending)
            if normalized and (a - pending[-1][0] > 0.6 or not re.search(r"\w", prefix)):
                normalized[-1][2] += prefix
                normalized[-1][3] = min(confidence, normalized[-1][3])
            else:
                text = prefix + text
                prob = min(prob, confidence)
            pending.clear()
        normalized.append([a, b, text, prob])
    if pending and normalized:
        normalized[-1][2] += "".join(w for _, w, _ in pending)
        normalized[-1][3] = min(normalized[-1][3], *(c for _, _, c in pending))
    return normalized


def transcribe(video, folder, duration_s, threads=3):
    from faster_whisper import WhisperModel, BatchedInferencePipeline

    files = folder / "asr"
    files.mkdir(exist_ok=True, parents=True)
    model = None
    transcript = []
    for t in range(0, math.ceil(duration_s), 150):
        p = files / f"{t:05d}.json"
        if not p.exists():
            if model is None:
                model = WhisperModel(
                    str(MODELS / "whisper"),
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=threads,
                    local_files_only=True,
                )
                asr = BatchedInferencePipeline(model=model)
            start = max(0, t - 3)
            end = min(t + 153, duration_s)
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
            x = np.frombuffer(sp.check_output(cmd), np.float32)
            chunks, _ = asr.transcribe(
                x,
                language="en",
                batch_size=5,
                beam_size=2,
                word_timestamps=True,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 550, "speech_pad_ms": 250},
                condition_on_previous_text=False,
            )
            words = [
                [
                    round(start + w.start, 3),
                    round(start + w.end, 3),
                    w.word,
                    round(w.probability, 3),
                ]
                for s in chunks
                for w in s.words
            ]
            writejson(p, words)
        words = json.loads(p.read_text())
        transcript = merge_blocks(transcript, words, t)
        report("Transcribing", min(t + 150, duration_s), duration_s, str(t))
    return normalize_words(transcript, duration_s)


def pronunciation(text):
    from quality import IDENTIFIERS

    for term, spoken in IDENTIFIERS.items():
        text = re.sub(r"\b" + re.escape(term) + r"\b", spoken, text, flags=re.I)
    text = re.sub(
        r"\bln\s*\(\s*(1\s*/\s*)?p\s*\)",
        lambda m: "logaritmo natural de " + ("uno sobre " if m[1] else "") + "pe",
        text,
        flags=re.I,
    )
    text = re.sub(r"\bk[- ](?:efectiv[oa]|effective)\b", "ka efectivo", text, flags=re.I)
    text = re.sub(r"(?<!\w)[−-]\s*(?=\d)", "menos ", text)
    text = re.sub(r"\bGWd/tHM\b", "gigavatios día por tonelada de metal pesado", text)
    for orig, new in [
        ("MobaXterm", "Móba equis term"),
        ("ReactorModelling", "Riáctor Módelling"),
        ("Perusall", "Perúsal"),
        ("Student", "Stúdent"),
        ("cas.inp", "cas punto i ene pe"),
        ("cas.cax", "cas punto cax"),
        ("cas.out", "cas punto aut"),
        ("cas.log", "cas punto log"),
        ("Fuel Depletion", "Fiul Diplíshon"),
        ("Depletion", "Diplíshon"),
        ("CASMO-4", "Cásmo cuatro"),
        ("CASMO", "Cásmo"),
        ("OpenMC", "Óupen eme ce"),
        ("MCNP", "eme ce ene pe"),
        ("Serpent", "Sérpent"),
        ("ASCII", "ásqui"),
        ("2D", "dos dimensiones"),
        ("SIMULATE-3", "Símuleit tres"),
        ("SIMULATE", "Símuleit"),
        ("MATLAB", "Mátlab"),
        ("Grader", "Gréider"),
        ("Studsvik", "Stúdsvik"),
        ("Chalmers", "Chálmers"),
        ("Bateman", "Béitman"),
        ("buckling", "báclin"),
        ("Fourier", "Furié"),
        ("Neumann", "Nóiman"),
        ("PWR", "pe doble u erre"),
        ("BWR", "be doble u erre"),
        ("MTC", "eme te ce"),
        ("PDF", "pe de efe"),
        ("ppm", "partes por millón"),
        ("pcm", "pe ce eme"),
        ("Moodle", "Múdel"),
        ("Python", "Páiton"),
        ("Windows", "Uíndous"),
        ("Linux", "Línux"),
        ("Crank-Nicolson", "Cránc Nícolson"),
        ("Taylor", "Téilor"),
        ("Euler", "Óiler"),
        ("Fick", "Fik"),
        ("Legendre", "Leyándr"),
        ("Krylov", "Krílov"),
        ("GMRES", "ge eme res"),
        ("SPN", "ese pe ene"),
        ("PN", "pe ene"),
        ("SN", "ese ene"),
        ("P1", "pe uno"),
        ("SP1", "ese pe uno"),
        ("3D", "tres dimensiones"),
        ("1D", "una dimensión"),
    ]:
        text = re.sub(r"\b" + re.escape(orig) + r"\b", new, text)
    return text.strip()


class ReviewRequired(ValueError):
    """The script is available, but a language switch needs confirmation."""


LANGUAGE_HOLD = "Confirm language"
REVIEW_MESSAGE = (
    "Open the script and edit or confirm the language switch at {} before generating audio."
)


def read_script(p, *, check_through=None):
    with p.open(encoding="utf-8-sig", newline="") as f:
        rows = list(storage.records(f))
    r = []
    for i, x in enumerate(rows):
        a, b = float(x["start_s"]), float(x["end_s"])
        if (
            check_through is not None
            and b <= check_through
            and LANGUAGE_HOLD in x.get("review", "").split(", ")
        ):
            start = int(a)
            stamp = f"{start//3600}:{start//60%60:02}:{start%60:02}"
            raise ReviewRequired(tr(REVIEW_MESSAGE, stamp))
        s = x["spanish"].strip()
        if not s:
            raise ValueError(tr("Enter a translation for row {}.", i + 1))
        if not 0 <= a < b or not math.isfinite(b) or r and a <= r[-1][0]:
            raise ValueError(f"Check the timing of row {i+2} in {p.name}.")
        r.append((a, b, s))
    if not r:
        raise ValueError("The script is empty.")
    return r


def clip_path(base, t, s, rev=0):
    key = hashlib.sha256(f"A_v1|{t}|{pronunciation(s)}|{rev}".encode("utf8")).hexdigest()[:24]
    return storage.compatible_path(base, "voice", "voz") / f"{key}.wav"


def valid_wav(p):
    """A partial or corrupt file must not block the queue."""
    import wave

    if not p.is_file():
        return False
    try:
        with wave.open(str(p), "rb") as f:
            n = f.getnframes()
            if f.getparams()[:3] != (1, 2, 44100) or n < 1000:
                return False
            samples = np.frombuffer(f.readframes(n), dtype="<i2")
            return len(samples) == n and (samples.max() > 64 or samples.min() < -64)
    except (OSError, EOFError, wave.Error):
        return False


def load_voice(threads):
    from supertonic import TTS
    from supertonic.core import Style

    d = MODELS / "super"
    if not d.exists():
        d = MODELS / "voces2/super"
    m = TTS(model_dir=d, auto_download=False, intra_op_num_threads=threads, inter_op_num_threads=1)
    x = m.get_voice_style("M1")
    z = m.get_voice_style("M3")
    return m, Style(0.76 * x.ttl + 0.24 * z.ttl, 0.68 * x.dp + 0.32 * z.dp)


def generate(engine, base, t, s, rev=0):
    import wave

    m, style = engine
    p = clip_path(base, t, s, rev)
    np.random.seed((int(t * 10) + 23322 + rev * 1777) % 65536)
    txt = pronunciation(s)
    y, d = m.synthesize(text=txt, voice_style=style, lang="es", total_steps=10, speed=0.915)
    y = y.ravel()
    if not np.isfinite(y).all() or len(y) < 8000 or np.max(abs(y)) < 0.0001:
        raise ValueError(f"Empty audio at {t} seconds.")
    peak = np.max(abs(y))
    inds = np.flatnonzero(abs(y) > 0.009 * peak)
    y = y[max(0, inds[0] - 1560) : inds[-1] + 2520].copy()
    ramp = np.linspace(0, 1, min(144, len(y) // 2))
    y[: len(ramp)] *= ramp
    y[-len(ramp) :] *= ramp[::-1]
    y *= min(0.86 / peak, 0.10 / np.sqrt(np.mean(y**2)))
    tmp = p.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as f:
        f.setparams((1, 2, m.sample_rate, 0, "NONE", ""))
        f.writeframes(np.round(y * 32767).astype("<i2").tobytes())
    tmp.replace(p)
    return len(y) / m.sample_rate


_engine = None


def synthesize_one(args):
    global _engine
    base, threads, (t, b, s) = args
    if _engine is None:
        _engine = load_voice(threads)
    return t, generate(_engine, base, t, s)


def narrate(base, script, num=3, threads=1, check_audio=True):
    from concurrent.futures import ProcessPoolExecutor, as_completed
    import multiprocessing as mp

    (storage.compatible_path(base, "voice", "voz")).mkdir(exist_ok=True, parents=True)
    missing = [f for f in script if not valid_wav(clip_path(base, f[0], f[2]))]
    # Resume the outstanding speech checks after an interruption.
    control = storage.compatible_path(base, "pending_voice.json", "voz_pendiente.json")
    pending = set(json.loads(control.read_text())) if check_audio and control.is_file() else set()
    if check_audio and missing:
        pending.update(clip_path(base, t, s).name for t, b, s in missing)
        writejson(control, sorted(pending))
    report("Synthesizing", len(script) - len(missing), len(script))
    with ProcessPoolExecutor(max_workers=num, mp_context=mp.get_context("spawn")) as pool:
        futures = [pool.submit(synthesize_one, (base, threads, f)) for f in missing]
        for i, f in enumerate(as_completed(futures)):
            t, d = f.result()
            report(
                "Synthesizing", 1 + i + len(script) - len(missing), len(script), f"{t} · {d:.2f}"
            )
    if pending:
        from speech_review import review

        review(base, [f for f in script if clip_path(base, f[0], f[2]).name in pending], num)
        control.unlink(missing_ok=True)
