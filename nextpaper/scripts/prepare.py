#!/usr/bin/env python3
"""Prepare pitch-only reviews. Heuristic checks supplement manual leakage review."""
import argparse
import csv
from datetime import date
import json
from pathlib import Path
import re

SCREEN = ("case_id", "id", "group", "kind", "question", "scope")
PUBLIC = ("case_id", "question", "scope")
KEY = ("case_id", "id", "date", "category", "group", "kind")
ID = r"(?:[0-9]{4}\.[0-9]{4,5}|[a-zA-Z.-]+/[0-9]{7})v1"
LEAK = re.compile(
    r"\b(?:arxiv|doi|et\s+al|authors?|published|citations?|cited|preprint|www)\b|https?://"
    r"|\b10\.\d{4,9}/|\b\d{4}\.\d{4,5}|\b(?:19|20)\d\d\b|\d\s*[%‰]"
    r"|\b(?:we|they|this (?:paper|study|work)|(?:our )?(?:results?|findings?|simulations?))"
    r"\s+(?:(?:have|has|also|now)\s+)?(?:find|found|report|obtain|show|demonstrate|confirm|prove|reveal)\w*\b"
    r"|\b(?:discovered|demonstrated|proved|proven|confirmed|found that|in conclusion)\b", re.I)


def sources(path):
    result = {}
    with path.open(encoding="utf-8-sig") as stream:
        for n, line in enumerate(stream, 1):
            row = json.loads(line)
            if (not isinstance(row, dict) or set(row) != {"id", "date", "category", "title", "abstract"}
                    or not all(isinstance(v, str) and v.strip() for v in row.values())):
                raise ValueError(f"{path}:{n}: expected arxiv.py metadata")
            key = row["id"]
            if not re.fullmatch(ID, key) or key in result:
                raise ValueError(f"{path}:{n}: missing v1 or duplicate ID {key!r}")
            if (date.fromisoformat(row["date"]).isoformat() != row["date"]
                    or not re.fullmatch(r"[A-Za-z][\w.-]*", row["category"])):
                raise ValueError(f"{key}: invalid date or primary category")
            result[key] = row
    return result


def words(text):
    return " " + " ".join(re.findall(r"\w+", text.casefold())) + " "


def check_pitch(row, source):
    q, scope = row["question"], row["scope"]
    if (not q.endswith("?") or q.count("?") != 1 or "?" in scope
            or any(len(text) > 300 or not text.isprintable() or text[0] in "=+-@"
                   or not any(ch.isalpha() for ch in text) for text in (q, scope))):
        raise ValueError(f"{row['case_id']}: use one brief question ending in '?' and a short scope")
    text = q + " " + scope
    pitch = words(text)
    abstract = words(source["abstract"])
    tokens = pitch.split()
    if (LEAK.search(text) or words(source["title"]) in pitch
            or any(" " + " ".join(tokens[i:i + 10]) + " " in abstract for i in range(len(tokens) - 9))):
        raise ValueError(f"{row['case_id']}: possible identity, result or copied passage in pitch")


def screened(path, corpus):
    rows, used = {}, set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if tuple(reader.fieldnames or ()) != SCREEN:
            raise ValueError(f"{path}: expected {','.join(SCREEN)}")
        for row in reader:
            if None in row or not all(v and v.strip() for v in row.values()):
                raise ValueError(f"{path}:{reader.line_num}: missing or extra fields")
            row = {k: v.strip() for k, v in row.items()}
            case, key = row["case_id"], row["id"]
            if not re.fullmatch(r"Q[0-9]{2,}", case) or case in rows or key in used or key not in corpus:
                raise ValueError(f"{path}:{reader.line_num}: invalid or duplicate case or source ID")
            if row["kind"] not in {"theory", "simulation", "forecast"}:
                raise ValueError(f"{case}: expected theory, simulation or forecast")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", row["group"]):
                raise ValueError(f"{case}: invalid family identifier")
            source = corpus[key]
            check_pitch(row, source)
            rows[case] = dict(row, date=source["date"], category=source["category"])
            used.add(key)
    if not rows:
        raise ValueError("no screened cases")
    return list(rows.values())


def prepare(source_path, screen_path, out):
    rows = screened(screen_path, sources(source_path))
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, fields in [("key.csv", KEY), ("ratings.csv", PUBLIC + ("human_score", "note"))]:
        with (out / name).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows({f: row.get(f, "") for f in fields} for row in rows)
    with (out / "cards.jsonl").open("x", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps({f: row[f] for f in PUBLIC}, ensure_ascii=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, required=True, help="arxiv.py v1 JSONL")
    parser.add_argument("--screen", type=Path, required=True, help="CSV " + ",".join(SCREEN))
    parser.add_argument("--out", type=Path, required=True, help="new directory, contains private key.csv")
    args = parser.parse_args()
    try:
        prepare(args.sources, args.screen, args.out)
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
