#!/usr/bin/env python3
"""Collect arXiv v1 metadata as UTF-8 JSONL. Run one collector at a time."""
import argparse
from datetime import date
from http.client import HTTPException
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

if not __package__:
    # Allow running this script by absolute path from a private run directory.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from nextpaper.scripts.arxiv_api import ATOM, IDENTIFIER, identifier, parse_feed, query, timestamp

PRIMARY = "{http://arxiv.org/schemas/atom}primary_category"
ASTRO = ["astro-ph." + sub for sub in ("CO", "EP", "GA", "HE", "IM", "SR")]


def record(entry):
    key = identifier(entry)
    published = timestamp(entry, "published")
    if not key.endswith("v1") or timestamp(entry, "updated") != published:
        raise ValueError(f"{key}: expected v1 with identical published and updated dates")
    category = entry.find(PRIMARY)
    title = entry.findtext(ATOM + "title", "").strip()
    abstract = entry.findtext(ATOM + "summary", "").strip()
    if not title or not abstract or category is None or not category.get("term", "").strip():
        raise ValueError(f"{key}: missing title, abstract or primary category")
    return dict(id=key, date=published.date().isoformat(), category=category.get("term").strip(),
                title=title, abstract=abstract)


def fetch_ids(ids):
    keys = list(dict.fromkeys(i if i.endswith("v1") else i + "v1" for i in ids))
    for key in keys:
        if not re.fullmatch(IDENTIFIER + "v1", key):
            raise ValueError(f"expected a bare arXiv ID or v1: {key}")
    for offset in range(0, len(keys), 40):
        batch = keys[offset:offset + 40]
        entries, _ = query(id_list=",".join(batch), max_results=len(batch))
        found = {identifier(entry): record(entry) for entry in entries}
        if set(found) != set(batch) or len(entries) != len(batch):
            raise ValueError(f"unexpected arXiv response, missing v1 IDs: {sorted(set(batch) - set(found))}")
        yield from (found[key] for key in batch)


def search(category, start, end, limit):
    if not re.fullmatch(r"[A-Za-z][\w.-]*", category) or end < start or limit < 1:
        raise ValueError("check category, inclusive date range and positive limit")
    categories = ASTRO if category == "astro-ph" else [category]
    terms = " OR ".join("cat:" + cat for cat in categories)
    expr = f"({terms}) AND submittedDate:[{start:%Y%m%d}0000 TO {end:%Y%m%d}2359]"
    rows = {}
    offset = 0
    while len(rows) < limit:
        entries, total = query(search_query=expr, start=offset, max_results=min(100, limit),
                               sortBy="submittedDate", sortOrder="descending")
        # Search returns the latest version, even for a historical date range.
        # Retrieve the original before filtering on primary category or reading the abstract.
        originals = {}
        revised = []
        for entry in entries:
            key, version = identifier(entry).rsplit("v", 1)
            originals[key + "v1"] = record(entry) if version == "1" else None
            if version != "1":
                revised.append(key)
        for row in fetch_ids(revised):
            originals[row["id"]] = row
        for key, row in originals.items():
            if row["category"] in categories and start <= date.fromisoformat(row["date"]) <= end:
                rows[key] = row
        offset += len(entries)
        if offset >= total:
            break
    return list(rows.values())[:limit]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--ids", nargs="+", help="bare or v1 arXiv IDs, in desired order")
    mode.add_argument("--atom", nargs="+", type=Path, help="offline arXiv Atom exports, v1 only")
    mode.add_argument("--category", help="primary category, or astro-ph for all six subfields")
    parser.add_argument("--start", type=date.fromisoformat, help="first UTC submission day (YYYY-MM-DD)")
    parser.add_argument("--end", type=date.fromisoformat, help="last UTC submission day (inclusive)")
    parser.add_argument("--limit", type=int, help="newest N primary-category records (default 50)")
    args = parser.parse_args(argv)
    try:
        if args.category is not None:
            if not args.start or not args.end:
                parser.error("--category requires --start and --end")
            rows = search(args.category, args.start, args.end, 50 if args.limit is None else args.limit)
        elif any(v is not None for v in (args.start, args.end, args.limit)):
            parser.error("date and limit options require --category")
        elif args.ids:
            rows = list(fetch_ids(args.ids))
        else:
            rows = [record(e) for path in args.atom for e in parse_feed(path.read_bytes())[0]]
        if not rows:
            parser.error("no matching v1 records")
        if len({row["id"] for row in rows}) != len(rows):
            parser.error("duplicate v1 records in Atom exports")
    except (OSError, ValueError, ET.ParseError, HTTPException) as exc:
        parser.error(str(exc))
    for row in rows:
        sys.stdout.buffer.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
