"""Run regression tests for timing, terminology and integrity in an isolated folder."""

from pathlib import Path
import json
import tempfile
import unittest
import wave
from core import normalize_words, merge_blocks, valid_wav, read_script
from translation import correct, save, prepare, uncertain, translate, sentences
from main import status, checksum, output_path
from mixing import read_timings


class Dubbing(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.p = Path(scratch.name)

    def test_overlap(self):
        left = [[149.5, 149.9, " fuel", 0.91], [149.9, 150, " rod", 0.91], [150, 150.5, " cell.", 0.94]]
        right = [
            [149.59, 149.94, " fuel", 0.88],
            [149.94, 150.12, " rod", 0.82],
            [150.12, 150.45, " cell.", 0.92],
            [150.45, 150.9, " Next", 0.9],
        ]
        text = merge_blocks(left, right, 150)
        self.assertEqual("".join(x[2] for x in text), " fuel rod cell. Next")

    def test_zero_duration_word(self):
        pieces = [
            [0, 0, " Not", 0.49],
            [0, 1, " one", 0.95],
            [1, 1, ".", 0.7],
            [2, 3, " Five", 0.9],
            [3, 3, "!", 0.94],
        ]
        normalized = normalize_words(pieces, 3)
        self.assertEqual("".join(x[2] for x in normalized), " Not one. Five!")
        self.assertTrue(all(a < b for a, b, _, _ in normalized))

    def test_glossary(self):
        for source_text, translated, key in [
            ("fuel pins", "alfileres de combustible", "barras de combustible"),
            ("a fission source", "una fuente de fusión", "fisión"),
            ("neutrons from a fusion reaction", "neutrones de una reacción de fusión", "fusión"),
            ("fission and fusion", "fisión y fusión", "fisión y fusión"),
            ("partial cross sections", "secciones transversales parciales", "secciones eficaces"),
            ("MATLAB Grader", "el calificador de MATLAB", "matlab grader"),
            ("pin cell", "celda de lápiz", "celda de una barra"),
            ("control rods", "rutas de control", "barras de control"),
            (
                "cell and fuel assembly",
                "nivel de células y montaje de combustible",
                "nivel de celda y de elemento combustible",
            ),
            ("mean-free path", "camino sin media", "camino libre medio"),
            ("eigenvalue", "valor característico", "valor propio"),
        ]:
            with self.subTest(source_text=source_text):
                self.assertIn(key, correct(translated, prepare(source_text)).casefold())

    def test_technical_context(self):
        self.assertIn("fuel rod", prepare("The shoe pin.", "Inside the fuel assembly."))
        self.assertNotIn("fuel rod", prepare("The shoe pin.", "Repair the sole."))
        self.assertIn("samarium", prepare("Xenon and some ion in nuclear reactors."))
        self.assertIn(
            "precursors of delayed neutrons",
            prepare("The cracker source of delay in the trans via beta."),
        )
        self.assertIn("célula", correct("La célula.", "The cell.").casefold())

    def test_warnings(self):
        group = [[1, 2, " Group", 0.39], [2, 3, " 5", 0.36]]
        self.assertTrue(uncertain(group))
        (self.p / "translations.json").write_text(json.dumps({"Group 5": "Grupo uno"}))
        warning = translate([group], self.p, changes={0})[0][4]
        self.assertIn("Possible language switch", warning)
        self.assertIn("Check numbers", warning)

    def test_sentences(self):
        text = "Dr. Fox uses 2.5. Next question?"
        self.assertEqual(sentences(text), ["Dr. Fox uses 2.5.", "Next question?"])
        # An earlier translation of this whole segment omitted the first sentence.
        data = {
            text: "¿Otra pregunta?",
            "Dr. Fox uses 2.5.": "Fox usa 2.5.",
            "Next question?": "¿Otra pregunta?",
        }
        (self.p / "translations.json").write_text(json.dumps(data))
        result = translate([[[3, 8, text, 0.94]]], self.p)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0][:3], [3, 8, "Fox usa 2.5. ¿Otra pregunta?"])

    def test_cache(self):
        f = self.p / "phrase.wav"
        for preview, valid in [(0, False), (220, True)]:
            with wave.open(str(f), "wb") as wav:
                wav.setparams((1, 2, 44100, 0, "NONE", ""))
                wav.writeframes(preview.to_bytes(2, "little") * 22050)
            self.assertEqual(valid_wav(f), valid)
        f.write_bytes(f.read_bytes()[:-100])
        self.assertFalse(valid_wav(f))

    def test_repeated_speech(self):
        from speech_review import repetition

        self.assertTrue(repetition("que más vamos a usar", "que más más vamos a usar"))
        self.assertTrue(repetition("si están familiarizados", "si estamos si están familiarizados"))
        self.assertFalse(repetition("muy, muy rápido", "muy muy rápido"))
        self.assertFalse(repetition("uno, dos, tres", "1, 2, 3"))
        self.assertFalse(repetition("grupo cinco", "grupo cinco"))

    def test_script_changes(self):
        g = self.p / "Script.tsv"
        t = self.p / "Timings.tsv"
        mp3 = output_path(self.p)
        mp3.write_bytes(b"test")
        save([[0, 2, "Hola.", "Hello.", ""]], g)
        t.write_text(
            "reference_s\treference_end_s\tstart_s\tend_s\tspeed\tspanish\n0\t2\t0\t2\t1\tHola.\n"
        )
        info = dict(
            sha256=checksum(mp3),
            script_sha256=checksum(g),
            timings_sha256=checksum(t),
            phrases=1,
            overlaps=0,
            silent_phrases=0,
            difference_ms=0,
        )
        control = self.p / "Control.json"
        control.write_text(json.dumps(info))
        self.assertEqual(status(self.p, "full"), "Audio ready")
        mp3.write_bytes(b"camb")
        self.assertEqual(status(self.p, "full"), "Unverified")
        mp3.write_bytes(b"test")
        t.write_text(t.read_text().replace("Hola.", "Otra."))
        self.assertEqual(status(self.p, "full"), "Unverified")
        info.pop("timings_sha256")
        control.write_text(json.dumps(info))
        self.assertEqual(status(self.p, "full"), "Unverified")
        with self.assertRaises(ValueError):
            read_timings(t, read_script(g))
        save([[0, 2, "", "Hello.", ""]], g)
        with self.assertRaises(ValueError):
            read_script(g)

    def test_new_project_names(self):
        self.assertEqual(output_path(self.p, "script").name, "Script.tsv")
        self.assertEqual(output_path(self.p, "preview"), self.p / "Preview" / "Preview A.mp3")
        self.assertTrue(output_path(self.p).name.endswith(" - Spanish A.mp3"))

    def test_previous_project(self):
        script = self.p / "Guion.tsv"
        timing = self.p / "Tiempos.tsv"
        track = self.p / (self.p.name + " - Español A.mp3")
        track.write_bytes(b"track")
        script.write_text("inicio_s\tfin_s\tespanol\toriginal\trevisar\n0\t1\tHola.\tHi.\t\n")
        timing.write_text(
            "referencia_s\tfin_ref_s\tinicio_s\tfin_s\tvelocidad\tespanol\n0\t1\t0\t1\t1\tHola.\n"
        )
        old = dict(
            guion_sha256=checksum(script),
            sha256=checksum(track),
            frases=1,
            solapamientos=0,
            frases_sin_audio=0,
            diferencia_ms=0,
        )
        (self.p / "Control.json").write_text(json.dumps(old))
        self.assertEqual(status(self.p, "full"), "Audio ready")
        self.assertEqual(output_path(self.p), track)
        self.assertFalse((self.p / "Script.tsv").exists())


if __name__ == "__main__":
    unittest.main()
