"""Unit tests for the media guide build checks. Run: python3 -m unittest discover -s scripts -p 'media_*_test.py'"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_media_notes as build  # noqa: E402
import build_search_index as search  # noqa: E402
import media_notes_quality as q  # noqa: E402


def drill(options, correct=0, **kw):
    return {"id": "ear01", "options": options, "correct": correct, **kw}


class FakeLex:
    def __init__(self, table):
        self.table = table

    def lookup(self, w):
        return self.table.get(w, 0.0)


class DrillTests(unittest.TestCase):
    def test_biased_options_fail(self):
        self.assertEqual(len(q.check_option_balance([drill(["a much longer correct answer", "short", "tiny"])] * 5)), 2)

    def test_balanced_options_pass(self):
        drills = [drill(["one two", "three four", "five six"], i % 3) for i in range(6)]
        self.assertEqual(q.check_option_balance(drills), [])

    def test_small_sets_are_exempt(self):
        self.assertEqual(q.check_option_balance([drill(["a much longer correct answer", "no"])]), [])

    def test_question_leaks(self):
        d = drill(["a", "b"], spoken="Mä oon ihan pihalla.", standard="Minä olen aivan pihalla.")
        self.assertEqual(q.question_leaks({**d, "question": "What does 'pihalla' mean here?"}), ["pihalla"])
        self.assertEqual(q.question_leaks({**d, "question": "How does the speaker feel?"}), [])


class StandardLineTests(unittest.TestCase):
    def test_real_puhekieli_is_shown(self):
        for spoken, std in [("Mä tuun huomenna.", "Minä tulen huomenna."), ("Me mennään kotiin.", "Me menemme kotiin."),
                            ("Ne tulee kohta.", "He tulevat kohta."), ("Otan ratikan.", "Otan raitiovaunun."),
                            ("Se on ollu täällä.", "Hän on ollut täällä.")]:
            self.assertTrue(q.show_standard({"spoken": spoken, "standard": std}), spoken)

    def test_paraphrase_is_hidden(self):
        self.assertFalse(q.show_standard({"spoken": "Talo on ihan iso.", "standard": "Talo on aivan suuri."}))
        self.assertFalse(q.show_standard({"spoken": "Sama lause.", "standard": "Sama lause."}))

    def test_override(self):
        self.assertTrue(q.show_standard({"spoken": "ihan iso", "standard": "aivan iso", "show_standard": True}))


class LevelTests(unittest.TestCase):
    lex = FakeLex({"koti": 5.5, "väsyä": 4.0, "kivireki": 1.5, "vetää": 5.0})

    def level(self, term, **kw):
        return q.vocab_level({"term": term, **kw}, self.lex)["level"]

    def test_frequency_bands(self):
        self.assertEqual([self.level(t) for t in ("koti", "väsyä (+ ELA)", "kivireki")], ["B1", "B2", "C1"])

    def test_rarest_word_and_register(self):
        self.assertEqual(self.level("vetää kivirekeä"), "C1")
        self.assertEqual(self.level("koti", register="Literary"), "B2")

    def test_placeholders_ignored_for_duplicates(self):
        self.assertEqual(q.term_keys("rakastua johonkin (+ ILL)"), q.term_keys("rakastua"))

    def test_compound_components(self):
        parts = q.compound_components("yrityssalaisuus", "+yrit(yrittää)+ys(+ys)+sala(sala)+isu(+inen)+us(+us)")
        self.assertEqual(parts, [("yritys", "yrittää"), ("salaisuus", "sala")])
        self.assertEqual(q.compound_components("koti", "+koti(koti)"), [])

    def test_ceiling_is_advisory(self):
        mod = SimpleNamespace(META={"slug": "x", "order": 0}, VOCAB_ITEMS=[{"id": str(i), "term": f"zz{i}q"} for i in range(61)])
        self.assertIn("vocab ceiling", q.advisories(mod, "x"))


class BuildTests(unittest.TestCase):
    def test_inflected_character_names(self):
        for w in ("oona", "oonan", "artulle", "tuomaksen", "yolallakin"):
            self.assertTrue(build.SERIES_NAME_RE.fullmatch(w), w)
        for w in ("pirkanmaa", "sanat", "markkinat"):
            self.assertIsNone(build.SERIES_NAME_RE.fullmatch(w), w)

    def test_changed_audio_only(self):
        old = {"vocab": [{"spoken": "Yksi.", "voice": "F", "audio": "audio/v01.mp3"},
                         {"spoken": "Kaksi.", "voice": "F", "audio": "audio/v02.mp3"}]}
        new = json.loads(json.dumps(old))
        new["vocab"][1]["spoken"] = "Kolme."
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.js"
            path.write_text(build.render_data_js(old), encoding="utf-8")
            self.assertEqual(build.changed_audio_clips(new, path), ["v02.mp3"])

    def test_search_index_skips_broken_guides(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for slug, body in [("good", build.render_data_js({"meta": {"short_title": "G"}, "vocab": [
                    {"term": "koti", "meaning": "home", "spoken": "Mä meen kotiin.", "standard": "Minä menen kotiin.",
                     "show_standard": True, "level": "B1"}]})), ("bad", "nonsense")]:
                d = root / "media-notes" / slug
                d.mkdir(parents=True)
                (d / "data.js").write_text(body, encoding="utf-8")
                (d / "index.html").write_text("", encoding="utf-8")
            idx = search.build(root)
            self.assertEqual(idx["rows"], [[0, "vocab", "koti", "home", "Mä meen kotiin.", "B1", "Minä menen kotiin."]])


if __name__ == "__main__":
    unittest.main()
