"""Synthetic checks of split isolation and score behavior, no external services."""

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "nextpaper" / "scripts" / "calibrate.py"
PREDICTIONS = "case_id,depth,reach,information,leverage,rubric"


class CalibrationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.write("scores", PREDICTIONS + ",notes",
                   [f"{i},{i % 5},2,2,2,v2,ok" for i in range(20)])
        self.write("key", "case_id,date,category,group,private",
                   [f"{i},2025-01-{i+1:02d},astro-ph.CO,{i if i else 19},hidden"
                    for i in range(20)])
        self.write("ratings", "case_id,human_score,comment",
                   [f"{i},{25 * (i % 5)}," for i in range(20)])
        self.train = ["train", "--predictions", "scores", "--key", "key",
                      "--holdout-from", "2025-01-16", "--model", "model"]

    def write(self, name, header, data):
        (self.dir / name).write_text("\n".join([header, *data]) + "\n", encoding="utf-8")

    def invoke(self, *args, fails=False):
        result = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.dir,
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 2 if fails else 0, result.stderr)
        return result.stderr if fails else result.stdout

    def test_human_fit_and_score(self):
        report = json.loads(self.invoke(*self.train, "--ratings", "ratings"))
        model = json.loads((self.dir / "model").read_text())
        self.assertEqual(report["rubric"], "v2")
        self.assertEqual(model["rubric"], "v2")
        self.assertEqual(report["excluded"], {"crossing_family_train": 1})
        self.assertEqual((report["train_n"], report["holdout_n"]), (14, 5))
        self.assertTrue(report["warnings"])
        scores = report["holdout"]
        self.assertLess(scores["calibrated"]["mae"], scores["baseline"]["mae"])
        self.assertEqual(scores["calibrated"]["spearman"], 1.0)
        self.assertIsNone(scores["train_mean"]["spearman"])
        self.write("new", PREDICTIONS, ["a,0,0,0,0,v2", "b,2,2,2,2,v2", "c,4,4,4,4,v2"])
        scored = list(csv.DictReader(self.invoke("score", "--predictions", "new",
                                                 "--model", "model").splitlines()))
        self.assertEqual([float(s["baseline"]) for s in scored], [0, 50, 100])
        calibrated = [float(s["predicted_human_score"]) for s in scored]
        self.assertEqual((calibrated[0], calibrated[2]), (0, 100))
        self.assertAlmostEqual(calibrated[1], model["center"], places=2)

    def test_partial_review_without_training(self):
        self.write("some", "case_id,human_score", ["0,0", "4,100", "2,", "99,40"])
        report = json.loads(self.invoke("compare", "--predictions", "scores", "--ratings", "some"))
        self.assertEqual(report["rubric"], "v2")
        self.assertEqual(report["matched"], 2)
        self.assertEqual(report["unmatched_ratings"], 1)
        self.assertEqual(report["baseline"], {"mae": 37.5, "spearman": 1.0})
        self.assertEqual(report["mean_agent_minus_human"], 0)

    def test_every_prediction_requires_current_rubric(self):
        self.invoke(*self.train, "--ratings", "ratings")
        commands = [
            ["compare", "--predictions", "scores", "--ratings", "ratings"],
            [*self.train[:-1], "new-model", "--ratings", "ratings"],
            ["score", "--predictions", "scores", "--model", "model"],
        ]
        for header, rows in [
            ("case_id,depth,reach,information,leverage", ["0,2,2,2,2"]),
            (PREDICTIONS, ["0,2,2,2,2,"]),
            (PREDICTIONS, ["0,2,2,2,2,v1"]),
            (PREDICTIONS, ["0,2,2,2,2,v3"]),
            (PREDICTIONS, ["0,2,2,2,2,v2", "1,2,2,2,2,v1"]),
        ]:
            self.write("scores", header, rows)
            for command in commands:
                with self.subTest(command=command[0], rows=rows):
                    self.assertIn("rubric", self.invoke(*command, fails=True))
        self.assertFalse((self.dir / "new-model").exists())

    def test_score_requires_current_model_rubric(self):
        self.invoke(*self.train, "--ratings", "ratings")
        path = self.dir / "model"
        model = json.loads(path.read_text())
        del model["rubric"]
        for marker in ({}, {"rubric": "v1"}, {"rubric": "v3"}, {"rubric": ""}):
            with self.subTest(marker=marker):
                path.write_text(json.dumps(model | marker), encoding="utf-8")
                error = self.invoke("score", "--predictions", "scores", "--model", "model", fails=True)
                self.assertIn("rubric", error)

    def test_gap_only_changes_pair_diagnostics(self):
        self.write("scores", PREDICTIONS,
                   [f"{i},{i % 5 if i != 18 else 2},2,2,2,v2" for i in range(20)])
        self.write("ratings", "case_id,human_score", [f"{i},{25 * (i % 5)}" for i in range(15)]
                   + ["15,0", "16,0", "17,10.2", "18,10.3", "19,4"])
        plain = json.loads(self.invoke(*self.train, "--ratings", "ratings"))
        for gap, tied, excluded in [(0, 1, 1), (0.1, 0, 2), (100, 0, 10)]:
            name = f"model-{gap}"
            report = json.loads(self.invoke(*self.train[:-1], name, "--ratings", "ratings", "--gap", str(gap)))
            self.assertEqual((self.dir / name).read_bytes(), (self.dir / "model").read_bytes())
            self.assertEqual(report.pop("gap"), gap)
            for method in ("baseline", "calibrated"):
                counts = report["holdout"][method].pop("pairs")
                self.assertEqual(counts, dict(concordant=6 if gap < 100 else 0, discordant=2 if gap < 100 else 0,
                                              prediction_ties=tied, excluded_by_gap=excluded))
            self.assertEqual(report, plain)

    def test_gap_validation(self):
        for gap in ("-1", "nan", "inf", "101"):
            self.assertIn("--gap", self.invoke(*self.train, "--ratings", "ratings", "--gap", gap, fails=True))
        self.assertIn("--gap", self.invoke(*self.train, "--citations", "counts", "--gap", "0",
                                           "--as-of", "2026-02-01", fails=True))

    def test_holdout_does_not_affect_model_for_either_target(self):
        for source, name, options in (("--ratings", "human_score", []),
                                      ("--citations", "citations_365d", ["--as-of", "2026-02-01"])):
            with self.subTest(source=source):
                models = []
                for y in [1, 99]:
                    self.write("values", f"case_id,{name}",
                               [f"{i},{i if 0 < i < 15 else y}" for i in range(20)])
                    report = json.loads(self.invoke(*self.train, source, "values", *options))
                    self.assertIsNone(report["holdout"]["calibrated"]["spearman"])
                    models.append((self.dir / "model").read_bytes())
                    (self.dir / "model").unlink()
                self.assertEqual(models[0], models[1])

    def test_citation_age_window_and_cohorts(self):
        self.write("counts", "case_id,citations_365d", [f"{i},{i}" for i in range(20)])
        args = [*self.train, "--citations", "counts"]
        self.assertIn("--as-of", self.invoke(*args, fails=True))
        self.assertIn("age_outside", self.invoke(*args, "--as-of", "2026-01-18", fails=True))
        key = (self.dir / "key").read_text()
        (self.dir / "key").write_text(key.replace("2025-01-20,astro-ph.CO", "2025-01-20,astro-ph.GA"))
        self.assertIn("cohort_under_5", self.invoke(*args, "--as-of", "2026-02-01", fails=True))

    def test_tied_citations_and_nonnegative_weights(self):
        counts = [4 - (i % 5) for i in range(15)] + [0, 0, 1, 1, 2]
        self.write("counts", "case_id,citations_365d", [f"{i},{y}" for i, y in enumerate(counts)])
        report = json.loads(self.invoke(*self.train, "--citations", "counts", "--as-of", "2026-02-01"))
        self.assertEqual(report["target"], "citation_percentile")
        self.assertEqual(report["holdout"]["baseline"]["spearman"], 0.9487)
        self.assertEqual(json.loads((self.dir / "model").read_text())["weights"]["depth"], 0)
        self.assertIsNone(report["holdout"]["calibrated"]["spearman"])

    def test_bad_rows_and_small_samples(self):
        for row, expected in [("99,15", "missing from key"), ("1,nan", "0..100"),
                              ("1,0\n1,2", "duplicate"), ("1,", "families")]:
            self.write("bad", "case_id,human_score", [row])
            self.assertIn(expected, self.invoke(*self.train, "--ratings", "bad", fails=True))
        self.write("scores", PREDICTIONS, ["1,0,5,0,1,v2"])
        self.assertIn("0..4", self.invoke(*self.train, "--ratings", "ratings", fails=True))
        self.assertFalse((self.dir / "model").exists())


if __name__ == "__main__":
    unittest.main()
