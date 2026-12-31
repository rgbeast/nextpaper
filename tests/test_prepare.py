import csv
import json
from pathlib import Path
import tempfile
import unittest

from nextpaper.scripts import prepare


class PrepareTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.src, self.screen, self.out = root / "source", root / "screen", root / "out"
        self.source = dict(id="2501.12345v1", date="2025-01-20", category="astro-ph.CO",
                           title="Galaxy clustering in simplified models",
                           abstract="Individual tracers in a low density environment follow the evolution of matter.")
        self.row = dict(case_id="Q01", id=self.source["id"], group="series-a", kind="simulation",
                        question="Do different populations trace matter equally well?",
                        scope="Compare large and small scales in simulations.")
        self.src.write_text(json.dumps(self.source), encoding="utf-8")

    def run_rows(self, *rows):
        with self.screen.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        prepare.prepare(self.src, self.screen, self.out)

    def test_public_allowlist_and_no_overwrite(self):
        self.run_rows(self.row)
        card = {k: self.row[k] for k in ("case_id", "question", "scope")}
        self.assertEqual(json.loads((self.out / "cards.jsonl").read_text(encoding="utf-8")), card)
        with (self.out / "ratings.csv").open(encoding="utf-8") as stream:
            self.assertEqual(list(csv.DictReader(stream)), [dict(card, human_score="", note="")])
        with (self.out / "key.csv").open(encoding="utf-8") as stream:
            self.assertEqual(list(csv.DictReader(stream)), [dict(case_id="Q01", id="2501.12345v1",
                             date="2025-01-20", category="astro-ph.CO", group="series-a", kind="simulation")])
        with self.assertRaises(FileExistsError):
            self.run_rows(self.row)

    def test_leakage(self):
        for text in ("arXiv preprint", "Smith et al.", "10.1234/paper", "2501.12345v1",
                     "We find a strong correlation.", "Results show no effect.", self.source["title"].upper(),
                     "Tracers in a low-density environment follow the evolution of matter.", "A" * 301):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.run_rows(dict(self.row, scope=text))
        self.assertFalse(self.out.exists())

    def test_screen(self):
        for change in (dict(id="2501.12345v2"), dict(kind="experiment"), dict(group=""),
                       dict(case_id="Smith2025"), dict(question="A statement."), dict(extra="future")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.run_rows(dict(self.row, **change))
        with self.assertRaises(ValueError):
            self.run_rows(self.row, dict(self.row, case_id="Q02"))
        self.assertFalse(self.out.exists())

    def test_revised_source_even_if_screen_matches(self):
        id_v2 = "2501.12345v2"
        self.src.write_text(json.dumps(dict(self.source, id=id_v2)), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.run_rows(dict(self.row, id=id_v2))
        self.assertFalse(self.out.exists())
