"""Offline tests for discovery searches, including partial source failures."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from nextpaper.scripts import search


FEED = """<feed xmlns="http://www.w3.org/2005/Atom" xmlns:x="http://arxiv.org/schemas/atom">
  <totalResults>32</totalResults>
  <entry>
    <id>http://arxiv.org/abs/2401.12345v3</id><title>Updated   title</title>
    <published>2024-01-12T12:00:00Z</published><updated>2025-04-01T01:00:00Z</updated>
    <summary>Revised α</summary><x:doi>10.1234/a</x:doi>
  </entry>
</feed>"""


def works(items, total):
    data = {"status": "ok", "message-type": "work-list",
            "message": {"items": items, "total-results": total}}
    return io.BytesIO(json.dumps(data).encode())


def run(*args):
    output = io.StringIO()
    with redirect_stdout(output):
        status = search.main(list(args))
    return status, [json.loads(line) for line in output.getvalue().splitlines()]


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.arxiv = self.mock(search.arxiv, "query")
        self.http = self.mock(search, "urlopen")
        self.sleep = self.mock(search.time, "sleep")

    def mock(self, module, name):
        replacement = patch.object(module, name)
        self.addCleanup(replacement.stop)
        return replacement.start()

    def test_current_revision_and_crossref(self):
        self.arxiv.return_value = search.arxiv.parse_feed(FEED)
        self.http.return_value = works([{"DOI": "10.1234/a#b", "type": "journal-article",
                                         "title": ["Paper"], "published": {"date-parts": [[2025, 1]]}}], 21)
        status, (preprints, articles) = run("α & β", "--limit", "1", "--since", "2024-01-01")
        self.assertEqual(status, 0)
        self.assertEqual((preprints["source"], preprints["total"]), ("arxiv", 32))
        self.arxiv.assert_called_once_with(**preprints["params"])
        query = preprints["params"]["search_query"]
        self.assertIn('all:"α" AND all:"&" AND all:"β" AND submittedDate:[202401010000', query)
        self.assertEqual(preprints["results"], [dict(id="2401.12345v3", title="Updated title",
                         date="2024-01-12", updated="2025-04-01", abstract="Revised α",
                         url="https://arxiv.org/abs/2401.12345v3", doi="10.1234/a")])
        self.assertEqual((articles["source"], articles["total"]), ("crossref", 21))
        params = parse_qs(urlsplit(self.http.call_args.args[0].full_url).query)
        self.assertEqual(params["query.bibliographic"], ["α & β"])
        self.assertEqual(params["rows"], ["1"])
        self.assertEqual(params["filter"], ["from-pub-date:2024-01-01,until-pub-date:" + articles["searched"]])
        self.assertEqual(articles["results"], [dict(id="10.1234/a#b", title="Paper", date="2025-01",
                         url="https://doi.org/10.1234/a%23b", type="journal-article")])
        self.sleep.assert_called_once_with(1)

    def test_crossref_missing_or_partial_date(self):
        self.assertIsNone(search.published({}))
        self.assertEqual(search.published({"published": {"date-parts": [[2024]]}}), "2024")
        self.assertEqual(search.published({"published": {"date-parts": [[2024, 2, 29]]}}), "2024-02-29")
        with self.assertRaises(ValueError):
            search.published({"published": {"date-parts": [[2023, 2, 29]]}})

    def test_error_distinct_from_no_hits(self):
        self.arxiv.side_effect = TimeoutError("offline")
        self.http.return_value = works([], 0)
        status, (failed, empty) = run("test")
        self.assertEqual(status, 1)
        self.assertIn("offline", failed["error"])
        self.assertNotIn("total", failed)
        self.assertNotIn("filter", empty["params"])
        self.assertEqual((empty["total"], empty["results"]), (0, []))

    def test_rate_limit_preserves_successful_source(self):
        self.arxiv.return_value = search.arxiv.parse_feed(FEED)
        self.http.side_effect = search.HTTPError("url", 429, "Too many requests", {}, None)
        status, (ok, failed) = run("test")
        self.assertEqual(status, 1)
        self.assertEqual(len(ok["results"]), 1)
        self.assertIn("429", failed["error"])
        self.http.assert_called_once()

    def test_malformed_response_fails(self):
        for data in (works([], 1), works([{"DOI": "invalid"}], 1), io.BytesIO(b"not JSON")):
            self.http.return_value = data
            status, (failed,) = run("test", "--source", "crossref")
            self.assertEqual(status, 1)
            self.assertIn("error", failed)
        self.arxiv.assert_not_called()

    def test_invalid_input_before_search(self):
        for args in ([" "], ["x", "--limit", "0"], ["x", "--limit", "21"], ["x", "--since", "9999-01-01"]):
            with self.subTest(args=args), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                run(*args)
        self.arxiv.assert_not_called()
        self.http.assert_not_called()
