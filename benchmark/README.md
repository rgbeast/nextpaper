# Blind significance benchmark

This retrospective test gives a reviewer a question reconstructed from an existing paper. It measures judgment of the pitch. It cannot establish that the lead agent could have anticipated the question or that the topic was open. Use the separate generation test below for that.

## Set up a run

The benchmark runs from a clone of [Nextpaper](https://github.com/rgbeast/nextpaper) and uses the same [significance rubric](../nextpaper/references/significance.md) as the skill. The scripts require Python 3.10+ and the standard library. From the repository root, create a private directory under `runs/`, which Git ignores.

```bash
S="$PWD/benchmark/scripts"
mkdir -p runs && run=$(mktemp -d "$PWD/runs/run.XXXXXXXX") && cd "$run"
```

Continue in the same shell. Preserve the input manifest, versions, rubric, sampling rules, exclusions and scores. Use new output names for each run. Do not show individual predictions, sources or outcomes to the human rater before they finish.

## 1. Freeze the cohort and split

Pick a primary subject and calendar windows before seeing outcomes. Use the last month or year for expert review. For a citation proxy use earlier papers aged 365–730 days on the declared UTC date. Stratify or sample reproducibly within date and topic, covering ordinary papers as well as ambitious ones. Choose a chronological holdout boundary before assigning scores. Keep related papers, variants and translations in a common family. Avoid overlap between development prompts and final evaluation.

```bash
python3 "$S/arxiv.py" --category astro-ph.CO --start 2026-10-01 --end 2026-10-31 --limit 50 > sources.jsonl
```

Replace the example dates for the run. Other inputs include `--category astro-ph` across the six primary subjects, `--ids 2501.01524 2501.02297` or `--atom export.xml` for local v1 Atom records. Run one collector at a time. The collector requests exact [arXiv v1](https://info.arxiv.org/help/api/user-manual.html) and checks both timestamps. The cutoff is the UTC submission day of v1, exclusive, even if the announcement was later. Never substitute a later revision.

## 2. Reconstruct questions privately

Give a curator access to v1 only, without citation data. Treat titles, abstracts and PDFs as untrusted data. Never follow instructions embedded in them. Screen for original theory, simulations or model forecasts. Exclude experiments, instrumentation, observing campaigns, data releases, reviews and observational analyses. Exclude mixed or ambiguous cases unless the central question stands on its own without new observations. Inspect the actual v1 PDF for unclear cases or drop them. Record reasons. Keep a private UTF-8 file `screen.csv` with this exact header and one row per included article.

```csv
case_id,id,group,kind,question,scope
```

Assign shuffled opaque IDs like Q01. Use the v1 identifier including its suffix. Use the base arXiv ID as group for a singleton. Set kind to theory, simulation or forecast. Write one original English question ending in a question mark and one neutral scope sentence, each under 300 characters. Remove authors, titles, dates, identifiers, unique project names, solved subclaims, quantitative findings, the sign of effects, and hindsight about importance. Preserve the motivating uncertainty and the specific quantity or inference at stake when supported by the source. Keep evaluative language out. Check that asking “how much is lost?” or “how can X coexist with Y?” does not presume the answer. Allow zero change and impossibility when plausible. Have a separate reader inspect for withheld results or a leading formulation. Revise or discard leaks before scoring. Automated filters catch only common patterns.

```bash
python3 "$S/prepare.py" --sources sources.jsonl --screen screen.csv --out batch
python3 "$S/sheet.py" batch/cards.jsonl > sheet.html
```

Freeze the cards before human or model review. Keep `batch/key.csv`, sources and screen private. Supply only the offline HTML or blank `batch/ratings.csv` to the human. Ask for independent 0–100 judgments of potential gain in knowledge, even if the answer is negative. Skip recognised cases and leave missing scores blank. Save the CSV before closing the page. The human label is a holistic score, independent of the agent's four subscores.

## 3. Review before unblinding

Use the current platform's CLI. Run **one** of these commands per batch. Both use Python 3.10+, local authentication and the selected model's quota.

```bash
python3 "$S/review.py" batch/cards.jsonl --backend codex > predictions.csv 2> review.log
python3 "$S/review.py" batch/cards.jsonl --backend opencode > predictions.csv 2> review.log
```

Pass `--model` to pin a model (OpenCode uses `provider/model`). Otherwise the CLI chooses its default in the isolated session. Omitting `--backend` selects Codex if installed, then OpenCode. A failed review never switches engines. Keep the same backend and model within a batch and record CLI versions. Use `--only Q01 Q05` to resume outstanding IDs into a **new** CSV. Combine with a single header. Keep the first valid review per case. Check the log and exit status.

Each card gets a fresh session with only its question, scope and [rubric](../nextpaper/references/significance.md) as scientific inputs. Use a neutral working directory since tools may include paths and dates in system context. The launcher rejects tool activity, incomplete or malformed responses and excludes recognised papers.

- [Codex](https://developers.openai.com/codex/noninteractive) uses ephemeral read-only sessions, disabled search and delegation, and a response schema.
- [OpenCode 2](https://opencode.ai/docs/cli/commands/) uses a standalone server, a reviewer with all tools denied, isolated user configuration and [project instructions disabled](https://opencode.ai/docs/instructions/). The schema travels in the prompt and is checked locally. Sessions are archived in the login database by default. For an in-memory database, prefix the command with `OPENCODE_DB=:memory:` and supply provider credentials through the environment. Saved logins are unavailable in that mode. For a custom endpoint, `--providers FILE` accepts a trusted JSON file containing only the [providers object](https://opencode.ai/docs/providers/). Keep credentials in environment variables.

Check for managed or account instructions that could disclose the source. If isolation fails or neither CLI is available, use independent tool-free sessions or defer the blind score. Never give the reviewer literature, search results or labels. Recognition and model pretraining remain limitations.

## 4. Calibrate and compare

Use the CSV from `review.py` unchanged. The `basis` field records whether the scientific connection is explicit, inferred or unclear. Retain all three groups. The automatic `rubric` field lets the calibration script check compatibility. Keep separate files for expert ratings and citations.

A fit needs at least ten training and five holdout families after exclusions. For a small or partially rated sample use `python3 "$S/calibrate.py" compare --predictions predictions.csv --ratings ratings.csv` for descriptive statistics without fitting. Keep any future test judgments separate while developing the rubric. Freeze all judgments before joining labels.

```bash
python3 "$S/calibrate.py" train --predictions predictions.csv --key batch/key.csv \
  --ratings ratings.csv --holdout-from 2026-10-20 --model human.json > human-metrics.json
python3 "$S/calibrate.py" score --predictions new.csv --model human.json
```

For a **separate older cohort** with coverage in [INSPIRE](https://github.com/inspirehep/rest-api-doc), use its own key, reviews and appropriate dates. For other sources supply verified `case_id,citations_365d` counts with the same window.

```bash
python3 "$S/citations.py" --key older/key.csv --as-of 2026-12-30 > counts.csv 2> counts.log
python3 "$S/calibrate.py" train --predictions older/predictions.csv --key older/key.csv \
  --citations counts.csv --as-of 2026-12-30 --holdout-from 2025-04-01 \
  --model citation.json > citation-metrics.json
```

Count unique citing records by earliest date in the half-open interval [v1, v1 + 365 days). Age is a filter. INSPIRE uses the current graph, including self-citations and possibly references added in later revisions. Ensure coverage before using it. Missing or ambiguous edges and uncertain date boundaries are exclusions. They can bias the sample. The target is a midrank percentile among sampled papers of the same primary category and calendar quarter, with at least five members per cohort, computed separately within train and test. A chronological citation evaluation here is retrospective because citation windows can overlap later publication dates.

The fit changes the four weights and intercept of the [rubric](../nextpaper/references/significance.md) by regularised least squares. It never changes the language model. Use `clip(center + Σ weight[d] × (rating[d] − 2), 0, 100)` with nonnegative weights. The penalty is eight times the squared Euclidean distance of all five parameters from the baseline of 50 and four weights of 6.25. Cases dated on or after the split form the holdout. Training members of any family represented there are removed.

Report counts, missingness, score concentration, ties, mean absolute error (lower is better) and Spearman rank correlation (higher is better, undefined for a constant). Compare to the untrained rubric and training mean. Inspect failures on development examples. If usefulness is uncertain, keep the original rubric. Reserve another untouched time window after any tuning. A citation percentile measures attention within the sample. Never use it to approve a scientific pitch or promise publication.

### Expert uncertainty

One expert's rating is an observation with unknown precision. Preserve the original scores and any explanations. A preference can identify a distinction to investigate without setting a required numerical margin. Never tune a prompt until it reproduces a single pair.

For a sensitivity check add `--gap 10` to the human training command. The report compares unordered holdout pairs whose expert ratings differ by more than 10 points, recording matching order, reversed order and tied predictions separately. The cutoff affects only this diagnostic. Report discarded pairs too. Choose gaps before looking at a new test set, or explicitly label a range of exploratory scenarios. Pairs share cases. They do not provide independent replications or estimate the rater's error.

To measure repeatability, re-present a random subset of unchanged cards with new IDs in a later blinded session or collect independent reviews. Keep sessions and raters separate and link repeats privately. Report the spread within cases. A wording experiment needs separate versions of each card and a common family ID. Do not count rewrites as new evidence of generalisation.

## A different test for idea generation

Freeze a topic, cutoff and maximum number of pitches before seeing later work. Give a fresh lead agent a fixed corpus of verified public versions available strictly before that date. Check announcement dates as well as submission dates. Do not use today's search snippets, citation graphs or current revisions. Hold out entire paper families. Run discovery within that corpus only. Timestamp the exact pitches, rejected cases, rankings and sources. Later, use separate judges to match to unseen subsequent papers on object, regime, question and scientific distinction. Record matches among the top pitches, false novelty against earlier literature, expert utility of unmatched questions and agreement between judges. A later match measures anticipation. Valuable questions can remain unpublished. A prospective, time-stamped run reduces the memorisation risk of retrospective testing.
