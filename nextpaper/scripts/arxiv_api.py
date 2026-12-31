"""Rate-limited arXiv Atom client. Preserve the revision returned by the API."""

from datetime import datetime, timezone
from http.client import HTTPException
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

API = "https://export.arxiv.org/api/query?"
USER_AGENT = "Nextpaper (https://github.com/rgbeast/nextpaper)"
ATOM = "{http://www.w3.org/2005/Atom}"
IDENTIFIER = r"(?:[0-9]{4}\.[0-9]{4,5}|[a-zA-Z.-]+/[0-9]{7})"


def parse_feed(xml):
    feed = ET.fromstring(xml)
    if feed.tag != ATOM + "feed":
        raise ValueError("expected an Atom feed")
    entries = feed.findall(ATOM + "entry")
    total = int(feed.findtext("{*}totalResults", str(len(entries))))
    for entry in entries:
        if entry.findtext(ATOM + "title") == "Error":
            raise ValueError(entry.findtext(ATOM + "summary", "arXiv API error"))
    if not entries and total:
        raise ValueError("arXiv returned an empty page despite nonzero totalResults")
    return entries, total


def query(**params):
    req = Request(API + urlencode(params), headers={"User-Agent": USER_AGENT})
    # https://info.arxiv.org/help/api/tou.html#rate-limits
    for delay in (3, 6, 12):
        time.sleep(delay)
        try:
            with urlopen(req, timeout=45) as response:
                return parse_feed(response.read())
        except HTTPError as exc:
            exc.close()
            if exc.code == 429:
                raise ValueError("arXiv rate limit. Stop and retry later.") from exc
            if exc.code < 500 or delay == 12:
                raise
        except (URLError, TimeoutError, HTTPException):
            if delay == 12:
                raise


def identifier(entry):
    url = entry.findtext(ATOM + "id", "").strip()
    match = re.fullmatch(rf"https?://arxiv\.org/abs/({IDENTIFIER}v[1-9][0-9]*)", url)
    if not match:
        raise ValueError(f"missing or invalid versioned arXiv id: {url!r}")
    return match[1]


def timestamp(entry, field):
    value = entry.findtext(ATOM + field, "").strip()
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError(f"missing timezone in {field}: {value}")
    return stamp.astimezone(timezone.utc)
