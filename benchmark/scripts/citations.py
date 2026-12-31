#!/usr/bin/env python3
"""Collect first-year citation proxies from the current INSPIRE graph (includes self-citations)."""

import argparse
import calendar
import csv
import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPException
from math import ceil
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

if __package__:
    from .calibrate import rows
else:
    from calibrate import rows


def search(query, fields, size, page=1):
    params = urlencode(dict(q=query, fields=fields, size=size, page=page))
    time.sleep(0.3)  # Serial, low-rate requests.
    with urlopen("https://inspirehep.net/api/literature?" + params, timeout=30) as response:
        return json.load(response)["hits"]


def in_window(stamp, start):
    """Accept partial dates only when all possible dates give the same answer."""
    end = start + timedelta(days=365)
    if re.fullmatch(r"\d{4}", stamp):
        lo, hi = date(int(stamp), 1, 1), date(int(stamp), 12, 31)
    elif re.fullmatch(r"\d{4}-\d{2}", stamp):
        lo = date.fromisoformat(stamp + "-01")
        hi = lo.replace(day=calendar.monthrange(lo.year, lo.month)[1])
    else:
        lo = hi = date.fromisoformat(stamp)
    if lo >= end or hi < start:
        return False
    if lo < start or hi >= end:
        raise ValueError(f"citing date {stamp} straddles a window boundary")
    return True


def count(arxiv_id, start):
    target = arxiv_id.removesuffix("v1")
    found = search("arxiv:" + target, "arxiv_eprints,citation_count,citeable", 2)
    if found["total"] != 1 or len(found["hits"]) != 1:
        raise ValueError("no unique INSPIRE record")
    hit = found["hits"][0]
    meta = hit["metadata"]
    if meta.get("citeable") is not True or target not in {s["value"] for s in meta["arxiv_eprints"]}:
        raise ValueError("untracked or mismatched INSPIRE record")
    expected = meta["citation_count"]
    if type(expected) is not int or not 0 <= expected <= 10000:
        raise ValueError("invalid citation count or beyond INSPIRE pagination limit")
    # Verify that the full citing record set matches the tracked total, including zero.
    dates = {}
    pages = max(1, ceil(expected / 500))
    for page in range(1, pages + 1):
        data = search(f"refersto:recid:{int(hit['id'])}", "earliest_date", 500, page)
        if data["total"] != expected:
            raise ValueError("inconsistent INSPIRE totals")
        for item in data["hits"]:
            dates[int(item["id"])] = item["metadata"]["earliest_date"]
    if len(dates) != expected:
        raise ValueError("incomplete or duplicated INSPIRE pages")
    return sum(in_window(stamp, start) for stamp in dates.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", type=Path, required=True, help="CSV with case_id,id,date (v1)")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True,
                        help="UTC age filter date, not a historical snapshot")
    args = parser.parse_args()
    now = datetime.now(timezone.utc).date()
    if args.as_of > now:
        parser.error("--as-of must not be in the future")
    try:
        key = rows(args.key, ("id", "date"))
        starts = {k: date.fromisoformat(r["date"]) for k, r in key.items()}
        ids = [r["id"] for r in key.values()]
        if len(ids) != len(set(ids)) or not all(re.fullmatch(r"\d{4}\.\d{4,5}v1", i) for i in ids):
            parser.error("expected unique, versioned arXiv IDs such as 2501.00001v1")
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))

    print(f"INSPIRE retrieved {now}, age filter {args.as_of}", file=sys.stderr)
    output = csv.writer(sys.stdout, lineterminator="\n")
    output.writerow(["case_id", "citations_365d"])
    written = 0
    for case, start in starts.items():
        if not 365 <= (args.as_of - start).days <= 730:
            print(f"{case} skipped, age outside 365–730 days", file=sys.stderr)
            continue
        try:
            value = count(key[case]["id"], start)
        except (ValueError, KeyError, TypeError, OSError, HTTPException) as exc:
            if isinstance(exc, HTTPError) and exc.code == 429:
                sys.exit(f"{case} stopped at INSPIRE rate limit. Retry later.")
            print(f"{case} skipped, {exc}", file=sys.stderr)
            continue
        output.writerow([case, value])
        written += 1
    print(f"Collected {written}/{len(key)} cases", file=sys.stderr)
    if not written:
        sys.exit(1)


if __name__ == "__main__":
    main()
