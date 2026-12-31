# Nextpaper

**Find open research questions worth pursuing with Codex or OpenCode.**

Give Nextpaper a research direction, a few papers, or both. It searches the literature and proposes questions for a possible next paper. Two independent reviewers then ask whether each question has already been answered and what a credible answer would change. The workflow stops before solving the problem.

### Example prompt

> Use the nextpaper skill to propose five research questions about repeating and apparently nonrepeating fast radio bursts. Allow theory and published observations. For each question, explain what we would learn even if the expected difference disappears.

## Install 0.1

Download [nextpaper-0.1.zip](https://github.com/rgbeast/nextpaper/releases/download/v0.1/nextpaper-0.1.zip) and extract it into `~/.agents/skills/`. The resulting path should be `~/.agents/skills/nextpaper/SKILL.md`. Both [Codex](https://developers.openai.com/codex/skills/) and [OpenCode](https://opencode.ai/docs/skills/) can use this installation.

For a fresh install on macOS or Linux, run the following in a directory where you can download the archive.

```sh
curl -fLO https://github.com/rgbeast/nextpaper/releases/download/v0.1/nextpaper-0.1.zip
mkdir -p "$HOME/.agents/skills"
unzip -n nextpaper-0.1.zip -d "$HOME/.agents/skills"
```

Start a fresh session. In Codex, invoke `$nextpaper` followed by your topic. In OpenCode, ask it to use the `nextpaper` skill. If you cloned this repository, the installable folder is [nextpaper/](nextpaper/).

## What you get

Each proposal includes a tentative paper title, a neutral question, its scope, the closest prior work and the part that remains open. It also names an existing theoretical or observational starting point and one unresolved obstacle.

| Role | What it checks |
| --- | --- |
| Lead researcher | Maps competing explanations, identifies gaps and freezes a shortlist of questions. |
| Novelty reviewer | Searches independently for prior answers and identifies the strongest evidence against novelty. |
| Significance reviewer | Receives the anonymised questions, scopes and scoring rubric. Assesses the scientific consequences of alternative outcomes without searching for solutions. |

The lead researcher verifies the strongest contrary evidence and ranks the surviving proposals. Expect fewer proposals if the evidence rules some out. If the platform cannot launch fresh subagents, the report discloses that limitation.

The [significance score](nextpaper/references/significance.md) combines four judgments on a 0–4 scale. Depth, reach, information gained and consequences for further research carry equal weight. The score ranges from 0 to 100. It gives no publication probability. Literature coverage is always bounded, so check the cited papers before committing to a project.

## Scope and tools

The default scope includes theory, simulations and forecasts. Explicitly request reanalysis of published observations when relevant. New experiments and observing campaigns are outside the scope.

The Python helpers require Python 3.10 or later and use only the standard library. For literature discovery without built-in search, [search.py](nextpaper/scripts/search.py) queries arXiv and Crossref over the network. It returns metadata and links. The [search protocol](nextpaper/references/discovery.md) explains how to verify primary texts and record gaps in coverage.

```sh
python3 "$HOME/.agents/skills/nextpaper/scripts/search.py" "fast radio bursts" --limit 5
```

## Optional blinded evaluation

The [benchmark protocol](nextpaper/references/benchmark.md) covers retrospective arXiv reviews, an offline expert rating form and calibration against human judgments. First-year citations are a separate diagnostic. A retrospective review tests how the agent judges a question. Predicting which questions researchers will ask next requires a separate test.

Each blinded review launches a fresh Codex or OpenCode 2 CLI session using the selected provider's quota. Review the protocol for configuration, data handling and limits on isolation before running a batch.

## Tests

From the repository root, run the offline test suite.

```sh
python3 -m unittest discover -s tests
```

## License

**Author:** Grigory I. Rubtsov, Institute for Nuclear Research of the Russian Academy of Sciences

This skill is released under the [MIT License](LICENSE).
