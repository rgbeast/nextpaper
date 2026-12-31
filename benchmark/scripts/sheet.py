#!/usr/bin/env python3
"""Render blinded JSONL pitch cards as a self-contained, offline HTML rating sheet."""

import argparse
import html
import json
import re
import sys
from pathlib import Path


def render_cards(path):
    cards, seen = [], set()
    for i, line in enumerate(path.read_text(encoding="utf-8-sig").rstrip("\n").split("\n"), 1):
        if not line:
            continue
        row = json.loads(line)
        if (not isinstance(row, dict) or set(row) != {"case_id", "question", "scope"}
                or not all(isinstance(s, str) and s.strip() for s in row.values())):
            raise ValueError(f"line {i}: expected only nonempty case_id, question, scope")
        case = row["case_id"]
        if case in seen or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", case):
            raise ValueError(f"line {i}: invalid or duplicate case_id")
        seen.add(case)
        cards.append(f"""
<article data-id="{case}" aria-labelledby="q{i}">
  <div class="tag">{case}</div>
  <h2 id="q{i}">{html.escape(row['question'])}</h2>
  <p>{html.escape(row['scope'])}</p>
  <div class="fields">
    <label>Score<input class="score" type="text" inputmode="decimal" placeholder="0–100" autocomplete="off"></label>
    <label>Note <span>(optional)</span><input class="note" type="text" autocomplete="off"></label>
  </div>
  <label class="skip"><input type="checkbox" autocomplete="off"> I recognize this paper</label>
</article>""")
    if not cards:
        raise ValueError("no cards")
    return "".join(cards)


PAGE = """<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Nextpaper · Significance review</title>
<style>
*{box-sizing:border-box}
:root{--ink:#192e32;--muted:#536566;--teal:#126455;--rule:#d7ddd8;--paper:#f6f6f1;--top:85px}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
header,main,nav>div{margin:auto;max-width:1100px;padding:0 28px}
header{padding-top:40px;padding-bottom:26px}
.tag{color:var(--teal);font:700 13px/1.3 ui-monospace,monospace;letter-spacing:.12em}
h1,h2{font:normal 42px/1.18 Georgia,serif;margin:9px 0 14px;text-wrap:pretty}
h2{font-size:26px}
p{color:var(--muted);margin:0;max-width:80ch}
nav{background:white;border-block:1px solid var(--rule);position:sticky;top:0;z-index:1}
nav>div,.fields,main{display:flex;gap:12px}
nav>div{align-items:center;padding-block:12px}
#status{flex:1;font-size:14px;font-weight:600}
progress{display:block;width:90%;max-width:300px;height:7px;margin-top:5px;accent-color:var(--teal)}
button,input{font:inherit;color:inherit;border:1px solid #acbbb7;background:white;border-radius:7px;padding:9px 13px}
button{font-weight:600;cursor:pointer;font-size:14px}
button:hover{background:#edf4f2}
#save{background:var(--teal);color:white;border-color:var(--teal)}
#save:hover{background:#084538}
button:disabled{opacity:.55;cursor:default}
:focus-visible{outline:3px solid #217c97;outline-offset:2px}
main{margin-block:30px;gap:38px;align-items:flex-start}
aside{position:sticky;top:var(--top);flex:0 0 245px;font-size:14px}
dl{display:grid;grid-template-columns:auto 1fr;gap:13px;margin:18px 0 25px}
dt{color:var(--teal);font-weight:700;text-align:right;font-variant-numeric:tabular-nums}
dd{margin:0}
aside p+p{margin-top:12px}
section{min-width:0;flex:1}
article{border:1px solid var(--rule);border-radius:12px;padding:26px 30px;margin-bottom:20px;background:white;overflow-wrap:anywhere;scroll-margin-top:var(--top)}
article:focus-within{border-color:var(--teal)}
.fields{margin:22px 0 12px;gap:16px}
label{display:block;font-size:14px;font-weight:600}
label span,.skip{font-weight:400;color:var(--muted)}
.fields label:last-child{flex:1;min-width:0}
.fields input{display:block;width:100%;font-weight:400;font-size:16px;margin-top:5px}
.fields .score{width:98px;font-weight:600}
.score:disabled{background:var(--paper)}
.score:invalid{border:2px solid #a82916;background:#fff2ea}
.skip{display:flex;align-items:center;gap:8px;width:fit-content;cursor:pointer}
.skip input{accent-color:var(--teal);width:16px;height:16px;margin:0}
@media(max-width:800px){
  main{display:block;margin-top:18px}aside{position:static;margin-bottom:22px}
  dl{gap:5px 10px;margin:10px 0}aside p+p{margin-top:5px}
}
@media(max-width:620px){
  :root{--top:115px}
  header,main,nav>div{padding-inline:14px}
  h1{font-size:34px}h2{font-size:23px}
  nav>div{gap:6px;flex-wrap:wrap;padding-block:8px}
  #status{flex-basis:100%}progress{max-width:none;width:100%}
  button{font-size:13px;padding:9px 5px;flex:auto}
  article{padding:18px}.fields{gap:10px}.fields .score{width:82px}
}
</style></head>
<body>
<header>
<div class="tag">NEXTPAPER &nbsp; / &nbsp; BLIND REVIEW</div>
<h1>Scientific significance</h1>
<p>Imagine a credible answer to each question, with the outcome still unknown. How much would it change what we know? Consider both a positive and a negative finding. Ignore the odds of success, publication and citations.</p>
</header>
<nav><div>
<div id="status"><span aria-live="polite"></span><progress aria-label="Review progress"></progress></div>
<button id="next">Next unrated</button>
<button id="resume">Resume CSV</button><input type="file" id="file" accept=".csv" hidden>
<button id="save">Save CSV</button>
</div></nav>
<main>
<aside>
<div class="tag">RATING GUIDE</div>
<dl>
<dt>0</dt><dd>Negligible gain in knowledge</dd>
<dt>25</dt><dd>Small refinement</dd>
<dt>50</dt><dd>Substantial for specialists</dd>
<dt>75</dt><dd>Changes several lines of inquiry</dd>
<dt>100</dt><dd>Would reshape a field</dd>
</dl>
<p>Use any score from 0 to 100. Leave uncertain cases blank. Mark papers you recognize to exclude them from scoring.</p>
<p><strong>Save before closing.</strong> Work stays in this tab until you download the CSV. Resume from that file on the same sheet.</p>
</aside>
<section>
<noscript>This offline sheet needs JavaScript enabled to record scores.</noscript>
<!--cards-->
</section></main>
<script>
""" + r"""
'use strict';
const byId = id => document.getElementById(id);
const cards = [...document.querySelectorAll('article')].map(el => ({
  el, id: el.dataset.id, score: el.querySelector('.score'),
  note: el.querySelector('.note'), skip: el.querySelector('[type=checkbox]')
}));
const bar = document.querySelector('progress'), picker = byId('file');
const valid = s => s === '' || (/^\d+(?:\.\d+)?$/.test(s) && Number(s) <= 100);
const marker = '[recognized] ';
let dirty = false, current = -1;
cards.forEach((c, i) => c.el.addEventListener('focusin', () => {current = i}));
bar.max = cards.length;
function update() {
  let n = 0, skipped = 0;
  for (const c of cards) {
    c.score.disabled = c.skip.checked;
    const s = c.score.value.trim();
    c.score.setCustomValidity(c.skip.checked || valid(s) ? '' : 'Enter a number from 0 to 100 or leave blank.');
    if (c.skip.checked) skipped++;
    else if (s && valid(s)) n++;
  }
  bar.value = n + skipped;
  document.querySelector('#status span').textContent = n + ' of ' + cards.length + ' rated · ' + skipped + ' skipped';
  byId('next').disabled = bar.value === bar.max;
}
function focusCard(c) {
  c.el.scrollIntoView({block:'start'});
  c.score.focus({preventScroll:true});
}
document.querySelector('section').oninput = () => {dirty = true; update()};
window.onbeforeunload = e => {if (dirty) {e.preventDefault(); e.returnValue = true}};
byId('next').onclick = () => {
  const order = cards.slice(current + 1).concat(cards.slice(0, current + 1));
  const c = order.find(c => !c.skip.checked && (!c.score.value.trim() || !c.score.validity.valid));
  if (c) focusCard(c);
};
byId('save').onclick = () => {
  const bad = cards.find(c => !c.skip.checked && !c.score.validity.valid);
  if (bad) {focusCard(bad); bad.score.reportValidity(); return}
  const output = ['case_id,human_score,note'];
  for (const {id, score, note, skip} of cards) {
    let text = note.value;
    if (/^\s*[=+\-@'\t]/.test(text) || text.startsWith(marker)) text = "'" + text;
    if (skip.checked) text = marker + text;
    output.push(id + ',' + (skip.checked ? '' : score.value.trim()) + ',"' + text.replaceAll('"','""') + '"');
  }
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob(['\uFEFF', output.join('\r\n'), '\r\n'], {type:'text/csv;charset=utf-8'}));
  link.download = 'ratings.csv';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  dirty = false;
};
byId('resume').onclick = () => picker.click();
picker.onchange = async () => {
  const file = picker.files[0];
  if (!file) return;
  picker.value = '';
  try {
    const lines = (await file.text()).trimEnd().split(/\r?\n/);
    if (lines.shift() !== 'case_id,human_score,note' || lines.length !== cards.length) throw Error();
    const rows = new Map();
    for (const line of lines) {
      const match = line.match(/^([^,]+),([^,]*),"((?:[^"]|"")*)"$/);
      if (!match || !valid(match[2]) || rows.has(match[1])) throw Error();
      let note = match[3].replaceAll('""','"');
      const skip = note.startsWith(marker);
      if (skip && match[2]) throw Error();
      if (skip) note = note.slice(marker.length);
      rows.set(match[1], {score:match[2], note:note.replace(/^'/, ''), skip});
    }
    if (!cards.every(c => rows.has(c.id))) throw Error();
    if (dirty && !confirm('Replace unsaved entries with the selected file?')) return;
    for (const c of cards) {
      const row = rows.get(c.id);
      c.score.value = row.score;
      c.note.value = row.note;
      c.skip.checked = row.skip;
    }
    dirty = false;
    current = -1;
    update();
  } catch {
    alert('Use a CSV downloaded from this sheet. Check that all case IDs match.');
  }
};
update();
</script></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cards", type=Path)
    args = parser.parse_args()
    try:
        page = PAGE.replace("<!--cards-->", render_cards(args.cards))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write(page.encode("utf-8"))


if __name__ == "__main__":
    main()
