"""Check the boundary between private metadata and the public rating sheet."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "nextpaper" / "scripts" / "sheet.py"
CARD = dict(case_id="Q1", question="Can X < Y?", scope="Study A & B.")


class SheetTest(unittest.TestCase):
    def generate(self, *rows):
        scratch = ROOT / ".work"
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as folder:
            cards = Path(folder) / "cards.jsonl"
            cards.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            return subprocess.run([sys.executable, str(SCRIPT), str(cards)],
                                  capture_output=True, text=True)

    def test_untrusted_pitches_are_literal_text(self):
        result = self.generate(dict(CARD, question="</article><script>alert(1)</script>"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", result.stdout)
        self.assertNotIn("<script>alert(1)", result.stdout)

    def test_reject_metadata_and_invalid_or_duplicate_ids_before_emitting(self):
        for row in [dict(CARD, case_id="Q2", title="Private"),
                    dict(CARD, case_id='=X()'), CARD]:
            result = self.generate(CARD, row)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
