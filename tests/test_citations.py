"""Offline checks for INSPIRE record matching, dates and partial coverage."""

from datetime import date
import io
import unittest
from unittest.mock import patch

from nextpaper.scripts import citations


START = date(2024, 2, 15)
ARXIV = "2402.12345v1"


def result(*records):
    return {"total": len(records), "hits": records}


def tracked(citations_count):
    meta = dict(citeable=True, citation_count=citations_count, arxiv_eprints=[dict(value="2402.12345")])
    return result(dict(id="42", metadata=meta))


def citing(identifier, stamp):
    return dict(id=identifier, metadata=dict(earliest_date=stamp))


class CitationsTest(unittest.TestCase):
    @patch.object(citations, "search")
    def test_exact_365d_with_leap_day(self, search):
        cites = result(citing(1, "2024-02-14"), citing(2, "2024-02-15"),
                       citing(3, "2025-02-13"), citing(4, "2025-02-14"))
        search.side_effect = [tracked(4), cites]
        self.assertEqual(citations.count(ARXIV, START), 2)
        self.assertEqual(search.call_args.args[0], "refersto:recid:42")

    def test_partial_dates(self):
        self.assertTrue(citations.in_window("2024-03", START))
        self.assertFalse(citations.in_window("2023", START))
        for stamp in ("2024-02", "2025", "2025-02"):
            with self.assertRaises(ValueError):
                citations.in_window(stamp, START)

    @patch.object(citations, "search")
    def test_coverage_and_pagination(self, search):
        search.side_effect = [tracked(0), result()]
        self.assertEqual(citations.count(ARXIV, START), 0)
        search.side_effect = [tracked(501),
                              dict(total=501, hits=[citing(i, "2024-05") for i in range(500)]),
                              dict(total=501, hits=[citing(500, "2025-06")])]
        self.assertEqual(citations.count(ARXIV, START), 500)
        for bad in ([result()], [tracked(1), result()], [tracked(2), result(*[citing(1, "2024-05")] * 2)]):
            search.side_effect = bad
            with self.assertRaises(ValueError):
                citations.count(ARXIV, START)

    @patch.object(citations, "rows", return_value={
        "a": {"id": "2402.12345v1", "date": "2024-02-15"},
        "b": {"id": "2402.12346v1", "date": "2024-02-15"},
        "c": {"id": "2502.12347v1", "date": "2025-02-15"}})
    @patch.object(citations, "count", side_effect=[OSError("offline"), 0])
    @patch("sys.argv", ["citations.py", "--key", "key.csv", "--as-of", "2025-02-15"])
    @patch("sys.stdout", new_callable=io.StringIO)
    @patch("sys.stderr", new_callable=io.StringIO)
    def test_missing_is_not_zero(self, errors, output, count, rows):
        citations.main()
        self.assertEqual(output.getvalue(), "case_id,citations_365d\nb,0\n")
        self.assertIn("a skipped, offline", errors.getvalue())
        self.assertIn("c skipped, age", errors.getvalue())
