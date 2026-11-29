# The Daily Brief

A static news site, rebuilt once a day. It reads public RSS from left-, centre- and
right-leaning outlets (plus specialist science, health, gaming and sports outlets).
It drops opinion and non-news items, groups reports of the same event into one card,
and publishes a story only when **at least two independent organisations** reported
the same core facts **on the record**.

Output is plain HTML/CSS in `docs/` with relative links only. It works at a GitHub
Pages project path such as `https://<user>.github.io/<repo>/`.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m newsgen.generate            # writes docs/ and data/last_run.json
.venv/bin/python -m newsgen.generate --hours 36 --out docs \
    --x-input data/x_corroboration.json --curation data/curation.json
```

A run takes about 40 seconds: 94 feeds, plus reading the opening paragraphs of the
candidate articles.

## Rules the generator enforces

| Rule | How |
|---|---|
| No opinion | Drops items by URL section (`/opinion/`, `/commentisfree/`, `/analysis/`, `/review/`, `/live/`, ...), title labels (`Opinion:`, `Analysis:`, `Review`, BBC editor-analysis bylines), feed categories (Opinion, Commentary, Review, Gift Guide, Feature, ...), question headlines, and non-news items (deals, how-to-watch, predictions, takeaways, fan-reaction pieces). |
| No doubles | TF-IDF clustering of headline and summary, followed by a second merge pass for the same event across clusters. There is one card per event, and every report of that event is listed on it. |
| Two independent sources | Reports are grouped by **owner**, not by masthead. ABC and ESPN are both Disney; NBC and Sky are both Comcast; Fox and the NY Post are counted together as Murdoch-controlled; Ars Technica and Wired are both Condé Nast; IGN, Eurogamer, RPS and GamesIndustry.biz share an owner; so do Nintendo Life, Push Square and Pure Xbox. Wire copy (AP/Reuters/AFP/CP, detected from bylines, the "(AP) —" dateline, trailing "REUTERS"/"AFP" credits and ABC `wireStory` URLs) counts as the wire, not the outlet. An outlet that only cites another outlet is merged with that outlet. Groups also have to *agree*: some report in one group must closely match a report in the other. |
| On-the-record sourcing | The headline, RSS summary, URL slug and opening paragraphs of each report are scanned for anonymous or weak attribution ("people familiar with", "sources said", "Sources:", "per report", "on condition of anonymity", "insiders", "leaked", "rumoured", "reportedly", "according to reports", ...). Those reports do not count. If fewer than two independent on-the-record reports remain, or no report could be read at all, the story is dropped. |
| Neutral copy | The display headline is the least loaded source headline (penalising loaded words, quotes, exclamation marks and labels). For the committed edition, it is replaced by a short factual headline written from what the agreeing sources reported (`data/curation.json`). |
| Cross-spectrum preference | Leans (`newsgen/feeds.py`, from public AllSides/Ad Fontes ratings) are used **only** to rank stories reported across left and right higher. They are never shown on the site. |

`data/last_run.json` is the audit trail for each run. It lists every published card
with all its sources, every story dropped for anonymous or weak sourcing (and why),
and every single-source story.

## Optional inputs (for a Grok Bot routine)

* `data/x_corroboration.json` holds X posts from official accounts or named
  reporters. Each post can corroborate an existing story, but a post never creates a
  story on its own. Only `kind: official|reporter` is used. Posts older than the
  `--hours` window are ignored. Set `org` so independence can be checked, and set
  `amplifies_org` when the post only repeats an outlet's report.
* `data/curation.json` holds factual headlines and summaries, sections, `drop`,
  `merge` and `exclude` entries, all keyed by URL substrings. Entries that don't match
  today's reports are ignored, so stale entries are harmless.

**The GitHub Action does not query X and holds no API keys.** It runs on public RSS
alone. X corroboration and hand-written headlines appear only when a Grok Bot
routine (or a person) updates those two JSON files and commits them.

## Daily refresh

`.github/workflows/daily.yml` runs at 13:30 UTC every day, and on demand through
`workflow_dispatch`. It builds `docs/` and commits the result. It only needs the
default `GITHUB_TOKEN` with `contents: write`, which the workflow already requests.

GitHub Pages setup: **Settings → Pages → Deploy from a branch → `main` / `/docs`**.
In **Settings → Actions → General → Workflow permissions**, allow "Read and write".

The archive keeps the last 7 editions in `docs/archive/`.
