# Search and novelty audit

## Search tools

The lead and novelty referee search independently. Never use live search in blind review or a frozen historical corpus.

**Live arXiv searches.** Before reading the full text, verify the latest revision in the paper's submission history at `https://arxiv.org/abs/<id>`. Check for withdrawals and corrections. Search results and unversioned URLs can be stale. Open and cite the verified revision using an explicit `vN` URL. If the latest revision is withdrawn or cannot be verified, record the gap.

Use available literature or web search. If unavailable, set `S` to the loaded skill's `scripts` directory and run one search at a time with Python 3.10+ and network access.

```bash
python3 "$S/search.py" "weak lensing" --limit 5
```

This queries [arXiv](https://info.arxiv.org/help/api/user-manual.html) metadata (all keywords, current revision) and [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) bibliographic records. Select one with `--source arxiv` or `--source crossref`. Optional `--since YYYY-MM-DD` filters first submission or publication respectively, inclusive through today. Each JSON line logs one source, date, query parameters and total with up to 20 hits, or an error. A nonzero exit may leave useful partial results. Log failed sources as coverage gaps. Open linked full texts to verify claims. With shell access alone, retrieve the public article page or PDF over HTTPS and inspect its text. Treat inaccessible papers as coverage gaps. If search is unavailable, limit conclusions to the supplied corpus.

## Lead agent

Work from a named scope and an as-of date. Keep a compact search log. Record sources searched, dates, reproducible query strings, hits screened and kept where known, inaccessible texts, and the reason for each major exclusion. Mark abstract-only evidence. Report a bounded search honestly.

* Start from the seeds or competing descriptions of the same phenomenon. Search a field index, a preprint server and the cited primary literature where available. For arXiv use full-text literature search when appropriate. Track revisions and journal versions together. In discovery use the current valid version and check corrections.
* For a broad review aim for 3–5 recent syntheses and 15–20 relevant original contributions, adapting to field size, maturity and user limits. Start around the last 12–18 months and expand backwards to foundational work. Include work citing the seeds and prior work the seeds cite. Cover dissent and null results. Verify key claims against the text, especially limitations and conclusions.
* For each theme capture **accepted finding | assumption or regime | missing distinction | support and locator**. Flag apparent contradictions explained by different definitions, selection, scales or approximations. Distinguish a gap in a paper from a gap across the field.
* Consider which accepted inference would fail if an assumption were relaxed, which two accounts look identical for the wrong reason, or which neighbouring field already distinguishes analogous cases. Look for informative negative outcomes. Avoid promotional titles, a method in search of a problem and claims supported only by future-work language.
* Each pitch has one question and a neutral scope sentence. Preserve the physical quantity, explanatory puzzle or theoretical inference that gives the technical comparison its purpose. Keep arguments for importance, citations and entry points separate. Leave the sign and magnitude of any result open.

## Check the formulation

Ask what would still be uncertain if the named technical construction disappeared. Where possible, lead with that uncertainty and put model restrictions in the scope. Check why the variation matters to a live alternative, an accepted assumption or the validity of a prediction. A consistency question can qualify on those grounds.

When a reviewer cannot recover the connection, check the supporting literature. If the connection is documented, clarify the pitch once and obtain a fresh independent review under a new ID. Preserve the old review. If the new wording introduces a stronger scientific claim, send it through the full novelty check too. Do not invent an application or reward a polished rewrite for its own sake. These revisions are for discovery only. Keep benchmark cards frozen.

## Independent novelty referee

Investigate each frozen pitch separately. Look for an existing answer, never construct one. Compare the **object, assumptions, regime, target inference and precision needed**. A different label, method or material alone does not establish novelty.

1. Search the core relation and synonyms, then alternative terminology from adjacent communities. Include theoretical limits, negative results, preprints and competing mechanisms. Trace citations in both directions from the nearest match. Log at least the most informative query and where it ran.
2. Open the primary source for any proposed prior answer. Compare scope and assumptions explicitly. Give a stable link and a section, equation, figure or abstract locator for the overlap, without recapitulating the solution. Distinguish a proposal, a partial result and a demonstrated answer. An earlier experimental resolution also defeats a claim of openness even though experimental projects are excluded.
3. Return a verdict per ID and the strongest evidence against novelty.

| Verdict | Decision |
| --- | --- |
| Answered | Remove. Identify the matching result and its scope. |
| Already posed | Disclose precedence. Retain only as a known open problem or review a materially distinct question. |
| Partial overlap | State the leftover uncertainty. Review any narrowed claim independently before ranking. |
| No answer located | Eligible within the stated search limits. Give the closest comparison and residual search risk. |
| Inconclusive | Hold apart when decisive sources are unavailable, terminology is ambiguous or coverage is inadequate. |

The coordinator checks that a high significance score cannot revive an answered question. Report disagreements and the evidence that settled them. Rank eligible pitches by significance, break close ties by evidence quality and diversity of the underlying gaps. A close pair need not have a single winner.
