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

A run takes about 40 seconds: about 120 feeds, plus reading the opening paragraphs of the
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


## Tech focus, X sources and videos

* **Tesla, AI & Tech leads the page.** Stories mentioning Tesla, SpaceX, xAI, Grok, OpenAI, Anthropic, Nvidia,
  Google/DeepMind, Apple, Microsoft, Meta, chips, robotics, EVs, robotaxis and similar get a ranking boost
  (`tech_level()` in `newsgen/generate.py`) and are classed as tech. Other sections stay, capped smaller.
  Tech feeds are grouped by owner (`newsgen/feeds.py`): Yahoo (TechCrunch + Engadget), Condé Nast (Ars + Wired),
  Seg Media (Electrek + 9to5Mac + 9to5Google), Comcast (CNBC, NBC, Sky), Vox (The Verge) and so on. Two
  outlets with one owner are one source. Official company feeds (OpenAI, NVIDIA, Apple, Google, Microsoft, Meta)
  count as a primary source and need at least one independent news outlet on top.
* **X posts are linked sources, never stories.** A post attaches to a story that already exists in the RSS feeds.
  Accepted: `official` (an organisation's, agency's or executive's own account stating a checkable fact) and
  `reporter` (a named journalist reporting on the record; `org` = their employer). Rejected: anonymous or
  "sources say" wording, random accounts, and posts that merely repeat a headline. A post from an organisation
  that is already a source (for example OpenAI's feed and OpenAI's X account) does not add an independent source.
  Set `PRIMARY_COUNTS_AS_SOURCE = False` in `generate.py` to make primary sources never count towards the two.
* **Syndication and citation checks.** An outlet that republishes another outlet's story (the page's canonical URL
  points elsewhere) or says "NYT reports" / "according to the Journal" is not independent of that outlet.
* **Videos** appear only when tied to the story: a YouTube video embedded in one of the story's own articles (or
  listed in `x_corroboration.json` under `videos`) from a source outlet's or an official channel, verified by
  YouTube oEmbed, with a title that matches the article, and not a review, reaction, listicle or opinion.
  They are lazy `youtube-nocookie` iframes. An X post with native video from an official account attached to the
  story is embedded with X's own widget, loaded only when scrolled into view; the post link works without it.
  At most one video per card, and a video is used on one card only.

## Daily X pass (Grok Bot routine, box side)

The GitHub Action stays RSS-only. A routine on the box adds X and curation, then pushes. Suggested time: **6:15 am
Pacific**, after the 13:30 UTC Action. Work in the dedicated clone `/workspace/daily-news-live`.

1. `scripts/daily_x_pass.sh prepare` - resets to `origin/main`, builds an RSS-only edition, writes
   `data/x_targets.json` (today's tech clusters: status, keywords, `match_urls`, outlets).
2. Read `data/x_targets.json`. For the `published` and `single_source` Tesla/AI/tech targets, run X reads
   (`search_posts_all` with `from:` filters of the *official* accounts involved, `start_time` = the last 36 hours,
   `-is:retweet`), e.g. `(from:Tesla OR from:elonmusk OR from:NHTSAgov ...) <keyword>`, company accounts for the
   company named, agencies/committees for official actions, and named reporters for on-the-record reporting.
   Use `search_news` to see what is trending. Pick only posts that state a checkable fact about a story that is
   already a target. Skip anonymous-source posts, aggregator accounts and opinion.
3. Write `data/x_corroboration.json` (schema below). `match_urls` are URL substrings of articles in the target's
   `match_urls`. Use `has_video: true` for posts with native video, or add `videos` entries for official/outlet
   YouTube videos.
4. Optionally edit `data/curation.json` (factual headline/summary, `merge` duplicates, `drop` mixed or
   NYT-derived clusters). Check `data/last_run.json` first.
5. `scripts/daily_x_pass.sh publish` - validates both files, regenerates with them, commits `docs/` + `data/`,
   pushes to `main` (rebuilds on top of origin/main and retries if the Action pushed meanwhile).

```json
{"posts": [{"url": "https://x.com/<handle>/status/<id>", "handle": "<handle>", "name": "<display name>",
  "org": "<organisation behind the account>", "kind": "official", "created_at": "2026-12-05T17:21:54Z",
  "text": "<post text>", "has_video": false, "match_urls": ["<substring of an article URL in the target>"]}],
 "videos": [{"youtube": "https://www.youtube.com/watch?v=<id>", "match_urls": ["<substring>"]}]}
```

## Daily refresh

`.github/workflows/daily.yml` runs at 13:30 UTC every day, and on demand through
`workflow_dispatch`. It builds `docs/` and commits the result. It only needs the
default `GITHUB_TOKEN` with `contents: write`, which the workflow already requests.

GitHub Pages setup: **Settings → Pages → Deploy from a branch → `main` / `/docs`**.
In **Settings → Actions → General → Workflow permissions**, allow "Read and write".

The archive keeps the last 7 editions in `docs/archive/`.
