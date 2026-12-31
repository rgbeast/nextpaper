#!/usr/bin/env python3
"""Fit a monotone, regularized score on earlier blinded reviews. Python 3.10+."""

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import combinations
from pathlib import Path
from statistics import fmean

DIMS = ("depth", "reach", "information", "leverage")
BASELINE = [50.0, 6.25, 6.25, 6.25, 6.25]
RUBRIC = "v2"
FORMAT = "nextpaper-score-v1"
TARGETS = ("human_score", "citation_percentile")


def rows(path, fields):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        names = reader.fieldnames or []
        required = {"case_id", *fields}
        if len(names) != len(set(names)) or not required.issubset(names):
            raise ValueError(f"{path}: expected unique columns including {sorted(required)}")
        result = {}
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path}:{reader.line_num}: malformed row")
            row = {k: v.strip() for k, v in row.items()}
            key = row["case_id"]
            if not key or key in result:
                raise ValueError(f"{path}:{reader.line_num}: empty or duplicate case_id {key!r}")
            result[key] = row
        return result


def predictions(path):
    scores = {}
    for key, row in rows(path, (*DIMS, "rubric")).items():
        if row["rubric"] != RUBRIC:
            raise ValueError(f"{key}: incompatible rubric. Use predictions from review.py")
        if any(row[d] not in {"0", "1", "2", "3", "4"} for d in DIMS):
            raise ValueError(f"{key}: expected four integer scores in 0..4")
        scores[key] = [1] + [int(row[d]) - 2 for d in DIMS]
    if not scores:
        raise ValueError(f"{path}: empty predictions")
    return scores


def ranks(values):
    """Zero-based midranks, with equal values receiving the same rank."""
    ties = defaultdict(list)
    for i, value in enumerate(values):
        ties[value].append(i)
    result = [0.0] * len(values)
    start = 0
    for value in sorted(ties):
        group = ties[value]
        for i in group:
            result[i] = start + (len(group) - 1) / 2
        start += len(group)
    return result


def citation_percentiles(counts, key):
    cohorts = defaultdict(list)
    for k in counts:
        d, category, _ = key[k]
        cohorts[category, d.year, (d.month - 1) // 3].append(k)
    targets = {}
    for group in cohorts.values():
        if len(group) >= 5:
            positions = ranks([counts[k] for k in group])
            targets.update((k, 100 * r / (len(group) - 1)) for k, r in zip(group, positions))
    return targets


def split_data(args, scores):
    label = "citations_365d" if args.citations else "human_score"
    key = {}
    for k, row in rows(args.key, ("date", "category", "group")).items():
        if not row["category"] or not row["group"]:
            raise ValueError(f"{k}: missing category or group")
        key[k] = date.fromisoformat(row["date"]), row["category"], row["group"]
    labels = rows(args.ratings or args.citations, (label,))
    unknown = (scores.keys() | labels.keys()) - key.keys()
    if unknown:
        raise ValueError(f"case_id missing from key: {sorted(unknown)}")
    # Use the complete key for family isolation, regardless of label availability.
    reserved = {g for d, _, g in key.values() if d >= args.holdout_from}
    train, test = {}, {}
    excluded = defaultdict(int)
    for k, (d, _, family) in key.items():
        value = labels.get(k, {}).get(label)
        if not value or k not in scores:
            excluded["missing_rating_or_prediction"] += 1
            continue
        if d < args.holdout_from and family in reserved:
            excluded["crossing_family_train"] += 1
            continue
        if args.citations:
            if not value.isdecimal():
                raise ValueError(f"{k}: citations_365d must be a nonnegative integer")
            if not 365 <= (args.as_of - d).days <= 730:
                excluded["age_outside_365_730"] += 1
                continue
            y = int(value)
        else:
            y = float(value)
            if not 0 <= y <= 100:
                raise ValueError(f"{k}: human_score must be in 0..100")
        (train if d < args.holdout_from else test)[k] = y
    if args.citations:
        # Never rank training examples relative to holdout outcomes.
        n = len(train) + len(test)
        train = citation_percentiles(train, key)
        test = citation_percentiles(test, key)
        excluded["cohort_under_5"] = n - len(train) - len(test)
    counts = [len({key[k][2] for k in part}) for part in (train, test)]
    if counts[0] < 10 or counts[1] < 5:
        raise ValueError(f"need >=10 train and >=5 holdout families, got {counts}, "
                         f"excluded {dict(excluded)}")
    if len(set(train.values())) < 2:
        raise ValueError("training targets are constant")
    return train, test, counts, dict(excluded)


def dot(a, b):
    return sum(u * v for u, v in zip(a, b))


def fit(scores, train):
    """Minimize SSE + 8 ||w - baseline||² by constrained coordinate descent."""
    columns = list(zip(*(scores[k] for k in train)))
    gram = [[dot(a, b) for b in columns] for a in columns]
    weights = BASELINE.copy()
    rhs = []
    for i, col in enumerate(columns):
        gram[i][i] += 8
        rhs.append(dot(col, train.values()) + 8 * BASELINE[i])
    for _ in range(10000):
        old = weights.copy()
        for i, row in enumerate(gram):
            value = weights[i] + (rhs[i] - dot(row, weights)) / row[i]
            weights[i] = value if i == 0 else max(0.0, value)
        if max(abs(a - b) for a, b in zip(old, weights)) < 1e-8:
            return weights
    raise ValueError("fit did not converge")


def predict(x, weights):
    return min(100.0, max(0.0, dot(x, weights)))


def metrics(predicted, observed):
    mae = fmean(abs(a - b) for a, b in zip(predicted, observed))
    x, y = ranks(predicted), ranks(observed)
    mid = (len(x) - 1) / 2
    x, y = [a - mid for a in x], [b - mid for b in y]
    denom = math.sqrt(dot(x, x) * dot(y, y))
    rho = round(dot(x, y) / denom, 4) if denom else None
    return {"mae": round(mae, 4), "spearman": rho}


def pair_counts(predicted, observed, gap):
    """Count unordered holdout pairs, treating an exact decimal boundary as excluded."""
    counts = dict(concordant=0, discordant=0, prediction_ties=0, excluded_by_gap=0)
    cutoff = Decimal(str(gap))
    pairs = zip(predicted, (Decimal(str(y)) for y in observed))
    for (a, y), (b, z) in combinations(pairs, 2):
        if abs(y - z) <= cutoff:
            counts["excluded_by_gap"] += 1
        elif a == b:
            counts["prediction_ties"] += 1
        elif (a < b) == (y < z):
            counts["concordant"] += 1
        else:
            counts["discordant"] += 1
    return counts


def compare(args, scores):
    """Describe agreement on even a handful of ratings, without fitting weights."""
    labels = rows(args.ratings, ("human_score",))
    observed, predicted = [], []
    for case, row in labels.items():
        if not row["human_score"] or case not in scores:
            continue
        y = float(row["human_score"])
        if not 0 <= y <= 100:
            raise ValueError(f"{case}: human_score must be in 0..100")
        observed.append(y)
        predicted.append(predict(scores[case], BASELINE))
    if not observed:
        raise ValueError("no matching completed ratings")
    print(json.dumps({
        "rubric": RUBRIC,
        "matched": len(observed),
        "unmatched_ratings": sum(bool(r["human_score"]) for r in labels.values()) - len(observed),
        "unpaired_predictions": len(scores) - len(observed),
        "distinct_baseline_scores": len(set(predicted)),
        "baseline": metrics(predicted, observed),
        "mean_agent_minus_human": round(fmean(predicted) - fmean(observed), 4),
        "warning": "Descriptive comparison only. No weights fitted or holdout reserved."
    }, indent=2, allow_nan=False))


def train_model(args, scores):
    if args.gap is not None and (args.citations or not 0 <= args.gap <= 100):
        raise ValueError("--gap requires --ratings and a threshold in 0..100")
    if bool(args.citations) != bool(args.as_of):
        raise ValueError("use --as-of only and always with --citations")
    target = "citation_percentile" if args.citations else "human_score"
    train, test, counts, excluded = split_data(args, scores)
    w = fit(scores, train)
    model = {"format": FORMAT, "target": target, "holdout_from": str(args.holdout_from),
             "train_n": len(train), "center": w[0], "weights": dict(zip(DIMS, w[1:])), "rubric": RUBRIC}
    if args.as_of:
        model["as_of"] = str(args.as_of)
    report = {"target": target, "train_n": len(train), "holdout_n": len(test),
              "train_groups": counts[0], "holdout_groups": counts[1], "excluded": excluded,
              "holdout": {}, "warnings": [], "rubric": RUBRIC}
    if args.gap is not None:
        report["gap"] = args.gap
    if min(counts) < 30:
        report["warnings"].append("Small sample. Exploratory metrics only.")
    if args.citations:
        report["warnings"].append("Retrospective within-cohort citation percentile. "
                                  "Citation windows may overlap the holdout period.")
    for name, weights in [("train_mean", [fmean(train.values())] + [0] * 4),
                          ("baseline", BASELINE), ("calibrated", w)]:
        pred = [round(predict(scores[k], weights), 2) for k in test]
        report["holdout"][name] = metrics(pred, test.values())
        if args.gap is not None and name != "train_mean":
            report["holdout"][name]["pairs"] = pair_counts(pred, test.values(), args.gap)
    with args.model.open("x", encoding="utf-8") as stream:
        json.dump(model, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps(report, indent=2, allow_nan=False))


def score_model(path, scores):
    model = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(model, dict) or model.get("format") != FORMAT or model.get("target") not in TARGETS:
        raise ValueError("unknown score model")
    if model.get("rubric") != RUBRIC:
        raise ValueError("incompatible model rubric. Fit a model with the current reviews")
    weights = [model["center"]] + [model["weights"][d] for d in DIMS]
    if any(not math.isfinite(w) for w in weights) or min(weights[1:]) < 0:
        raise ValueError("invalid model coefficients")
    output = csv.writer(sys.stdout, lineterminator="\n")
    output.writerow(["case_id", "baseline", "predicted_" + model["target"]])
    for k, x in scores.items():
        output.writerow([k, predict(x, BASELINE), round(predict(x, weights), 2)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    train = commands.add_parser("train")
    score = commands.add_parser("score")
    comparison = commands.add_parser("compare", help="compare raw scores with available human ratings")
    comparison.add_argument("--ratings", type=Path, required=True)
    for cmd in (train, score, comparison):
        cmd.add_argument("--predictions", required=True, type=Path, help="predictions CSV from review.py")
    for cmd in (train, score):
        cmd.add_argument("--model", required=True, type=Path, help="model JSON, new file for train")
    train.add_argument("--key", type=Path, required=True, help="CSV case_id,date,category,group")
    train.add_argument("--holdout-from", type=date.fromisoformat, required=True, help="inclusive YYYY-MM-DD")
    source = train.add_mutually_exclusive_group(required=True)
    source.add_argument("--ratings", type=Path, help="CSV case_id,human_score (0..100)")
    source.add_argument("--citations", type=Path, help="CSV case_id,citations_365d in [v1, v1+365d)")
    train.add_argument("--as-of", type=date.fromisoformat, help="age filter YYYY-MM-DD for citation counts")
    train.add_argument("--gap", type=float, metavar="N",
                       help="also compare holdout pairs with human scores more than N points apart (0..100)")
    args = parser.parse_args()
    try:
        scores = predictions(args.predictions)
        if args.command == "train":
            train_model(args, scores)
        elif args.command == "compare":
            compare(args, scores)
        else:
            score_model(args.model, scores)
    except (OSError, ValueError, KeyError, TypeError, csv.Error, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
