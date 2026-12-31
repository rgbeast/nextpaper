from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from benchmark.scripts import arxiv
from nextpaper.scripts import arxiv_api


def feed(key="2601.12345v1", abstract="Original α", category="astro-ph.CO"):
    return f"""<feed xmlns="http://www.w3.org/2005/Atom" xmlns:x="http://arxiv.org/schemas/atom">
      <entry>
        <id>https://arxiv.org/abs/{key}</id><title>Title</title>
        <published>2026-01-02T01:00:00+02:00</published><updated>2026-01-01T23:00:00Z</updated>
        <x:primary_category term="{category}"/><summary>{abstract}</summary>
        <author><name>Private</name></author><x:comment>Future info</x:comment>
      </entry>
    </feed>"""


class ArxivTests(unittest.TestCase):
    def test_offline(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            path = Path(folder) / "in.xml"
            path.write_text(feed(), encoding="utf-8")
            cmd = [sys.executable, arxiv.__file__, "--atom", str(path)]
            result = subprocess.run(cmd, cwd=folder, capture_output=True, check=True)
            self.assertEqual(json.loads(result.stdout), dict(id="2601.12345v1", date="2026-01-01",
                             title="Title", abstract="Original α", category="astro-ph.CO"))

    def test_invalid_feed(self):
        for xml in (feed(key="2601.12345v2"), feed(key="2601.12345"), feed(abstract=" "),
                    feed(category=""), feed().replace("23:00:00Z", "23:01:00Z")):
            with self.subTest(xml=xml), self.assertRaises(ValueError):
                arxiv.record(arxiv.parse_feed(xml)[0][0])

    @patch.object(arxiv, "query")
    def test_fetch_ids_fails_closed(self, query):
        query.return_value = arxiv.parse_feed(feed())
        for ids in (["2601.12345", "2601.12346"], ["2601.12346"], ["2601.12345v2"]):
            with self.assertRaises(ValueError):
                list(arxiv.fetch_ids(ids))

    @patch.object(arxiv, "query")
    def test_search_refetches_original_and_rechecks_primary_category(self, query):
        changed = arxiv.parse_feed(feed(key="2601.12345v2", abstract="Revised"))[0]
        crosslist = arxiv.parse_feed(feed(key="2601.12346v1", category="hep-ph"))[0]
        query.side_effect = [(crosslist + changed, 2), arxiv.parse_feed(feed())]
        result = arxiv.search("astro-ph", date(2026, 1, 1), date(2026, 1, 1), 2)
        self.assertEqual(query.call_args.kwargs["id_list"], "2601.12345v1")
        self.assertEqual([r["abstract"] for r in result], ["Original α"])

    @patch.object(arxiv_api.time, "sleep")
    @patch.object(arxiv_api, "urlopen")
    def test_throttle(self, urlopen, sleep):
        urlopen.side_effect = arxiv_api.HTTPError(arxiv_api.API, 429, "Too many requests", {}, None)
        with self.assertRaisesRegex(ValueError, "rate limit"):
            arxiv_api.query(id_list="2601.12345v1")
        sleep.assert_called_once_with(3)
        urlopen.assert_called_once()
