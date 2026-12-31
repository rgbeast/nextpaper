#!/usr/bin/env python3
"""Search current literature metadata. Discovery only. Run one search at a time."""

import argparse
from datetime import date, datetime, timezone
from http.client import HTTPException
import json
import re
import sys
import time
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

if __package__:
    from . import arxiv
else:
    import arxiv


def current_arxiv(params):
    # Use the shared, rate-limited Atom reader. The benchmark collector forces v1.
    entries, total = arxiv.query(**params)
    rows = []
    for entry in entries:
        key = arxiv.identifier(entry)
        title = " ".join(entry.findtext(arxiv.ATOM + "title", "").split())
        if not title:
            raise ValueError(f"{key} has no title")
        rows.append(dict(id=key, title=title, url="https://arxiv.org/abs/" + key,
                         date=arxiv.timestamp(entry, "published").date().isoformat(),
                         updated=arxiv.timestamp(entry, "updated").date().isoformat(),
                         abstract=" ".join(entry.findtext(arxiv.ATOM + "summary", "").split()),
                         doi=entry.findtext("{http://arxiv.org/schemas/atom}doi")))
    return total, rows


def published(item):
    parts = item.get("published", {}).get("date-parts", [[None]])[0]
    if not parts or parts[0] is None:
        return None
    # Validate a partial date without inventing a month or day in the output.
    stamp = date(*(parts + [1] * (3 - len(parts))))
    return stamp.isoformat()[:{1: 4, 2: 7, 3: 10}[len(parts)]]


def crossref(params):
    req = Request("https://api.crossref.org/works?" + urlencode(params),
                  headers={"User-Agent": arxiv.USER_AGENT})
    time.sleep(1)  # Crossref public pool allows one search per second.
    with urlopen(req, timeout=30) as response:
        data = json.load(response)
    if (data["status"] != "ok" or data["message-type"] != "work-list"
            or not isinstance(data["message"]["items"], list)):
        raise ValueError("expected a Crossref work list")
    message = data["message"]
    rows = []
    for item in message["items"]:
        doi = item["DOI"].strip()
        if not re.fullmatch(r"10\.\d+/\S+", doi):
            raise ValueError("invalid Crossref DOI")
        titles = item.get("title") or []
        rows.append(dict(id=doi, url="https://doi.org/" + quote(doi), type=item["type"],
                         title=" ".join(titles[0].split()) if titles else None, date=published(item)))
    return message["total-results"], rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="plain keywords in one argument")
    parser.add_argument("--source", choices=("arxiv", "crossref", "both"), default="both")
    parser.add_argument("--limit", type=int, default=5, help="hits per source, 1–20 (default 5)")
    parser.add_argument("--since", type=date.fromisoformat,
                        help="earliest submission or publication date, inclusive (YYYY-MM-DD)")
    args = parser.parse_args(argv)
    query = " ".join(args.query.split())
    if not query or len(query) > 200 or '"' in query:
        parser.error("provide 1–200 characters of plain keywords without double quotes")
    if not 1 <= args.limit <= 20:
        parser.error("--limit must be between 1 and 20")
    today = datetime.now(timezone.utc).date()
    expression = " AND ".join(f'all:"{t}"' for t in query.split())
    works = {"query.bibliographic": query, "rows": args.limit, "select": "DOI,title,published,type"}
    if args.since:
        if args.since > today:
            parser.error("--since must not be in the future")
        expression += f" AND submittedDate:[{args.since:%Y%m%d}0000 TO {today:%Y%m%d}2359]"
        works["filter"] = f"from-pub-date:{args.since},until-pub-date:{today}"
    searches = {
        "arxiv": (current_arxiv, dict(search_query=expression, start=0, max_results=args.limit)),
        "crossref": (crossref, works),
    }
    failed = False
    for source, (fetch, params) in searches.items():
        if args.source not in ("both", source):
            continue
        report = dict(source=source, query=query, params=params, searched=today.isoformat())
        try:
            total, rows = fetch(params)
            if type(total) is not int or len(rows) > min(total, args.limit) or (total and not rows):
                raise ValueError("inconsistent result count")
            report.update(total=total, results=rows)
        except (OSError, HTTPException, ET.ParseError, ValueError, TypeError,
                AttributeError, KeyError, IndexError, OverflowError) as exc:
            if isinstance(exc, HTTPError):
                exc.close()
            report["error"] = f"{type(exc).__name__}: {exc}"
            failed = True
        print(json.dumps(report, ensure_ascii=False), flush=True)
    return int(failed)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
