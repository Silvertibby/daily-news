#!/usr/bin/env python3
"""Daily Brief generator.

Fetch RSS feeds from outlets across the political spectrum, drop opinion and
non-news items, cluster reports of the same event into one story, publish only
stories that at least TWO independent organisations reported, and render a
static site (relative links, so it works at a GitHub Pages project path).

Usage:
    python -m newsgen.generate [--out docs] [--x-input data/x_corroboration.json]
                               [--curation data/curation.json] [--hours 36]
"""
from __future__ import annotations

import argparse, datetime as dt, hashlib, html, json, math, os, re, sys, time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import feedparser, requests

from .feeds import FEEDS, WIRES

TZ = ZoneInfo("America/Vancouver")
ROOT = Path(__file__).resolve().parent.parent
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 DailyBrief/1.0"
BOT_UA = "Mozilla/5.0 (compatible; DailyBriefBot/1.0; RSS reader)"
SECTIONS = [
    ("world", "World and National"),
    ("scitech", "Science and Tech"),
    ("health", "Health and Wellness"),
    ("gaming", "Gaming"),
    ("sports", "Sports"),
    ("more", "Business, Politics and More"),
]
SECTION_NAMES = dict(SECTIONS)
LEAN_SCORE = {"left": -2, "lean-left": -1, "center": 0, "lean-right": 1, "right": 2, "na": None}
ARCHIVE_DAYS = 7
TOP_N = 8

# ---------------------------------------------------------------- filtering
OPINION_URL = re.compile(
    r"/(opinion|opinions|commentisfree|comment|commentary|editorial|editorials|columnists?|columns?|op-?ed|"
    r"analysis|perspective|perspectives|voices|blogs?|letters|reviews?|ideas|first-opinion|talking-point|"
    r"podcasts?|video|videos|live|deals?|shopping|coupons|puzzles?|games/wordle|horoscopes?|newsletters?|"
    r"sponsored|partner|advertorial|recommendations?|buying-guide|guides?|lifestyle/shopping)(/|-|$)",
    re.I)
OPINION_TITLE = re.compile(
    r"^(opinion|analysis|editorial|column|commentary|review|letters?|perspective|explainer|watch|video|live|listen|"
    r"podcast|quiz|poll|talking point|soapbox|feature|interview|guide|deal|deals|sponsored|the big read|"
    r"in pictures|photos|first look|hands-on|preview|recap|rumou?r)\b\s*[:|\-–—]", re.I)
JUNK_TITLE = re.compile(
    r"(black friday|cyber monday|deal(s)? (on|of|alert)|best .* (to buy|deals)|% off|discount|coupon|promo code|"
    r"how to watch|where to watch|is .* on tv|live stream|livestream|kick-off time|tv channel|start time|"
    r"live updates|live:|as it happened|predictions?|odds|best bets|picks\b|power rankings|mock draft|"
    r"projection|grades\b|winners and losers|takeaways|rivalry week|things we learned|crossword|wordle|connections hints|"
    r"horoscope|quiz|walkthrough|tier list|everything you need to know|everything we know|how to get|"
    r"where to find|codes \(|redeem codes|treasure hours|daily deals|review:|review –|- review|\breview\b$|"
    r"\bopinion\b|\bcolumn\b|\beditorial\b|home page featured|newsletter|apod:|the week in|this week in|"
    r"week in review|fans (are )?(divided|react|furious|angry|slam)|players (are )?angry|internet (takes sides|reacts)|sparks debate|"
    r"goes viral|viral video|\bgifts? (to buy|for|ideas)|best gifts|stocking stuffers|to buy or wishlist|preview|updates and more|backlash|exceeded expectations|appears to pick side|our favourite|our favorite|what we're playing|you should|should you|we need|why i |i tried)",
    re.I)
OPINION_CATEGORY = re.compile(r"\b(opinion|editorial|commentary|column|columnist|op-ed|review|reviews|analysis|"
                              r"perspective|sponsored|deals|shopping|podcast|video|gift guides?|tips & guides|feature|features|explainer|quiz)\b", re.I)
BYLINE_ANALYSIS = re.compile(r"^[A-Z][a-z]+ [A-Z][a-zA-Z'\-]+:\s+(Why|How|What|Is|Are|Can|Will|The|A|This|It|We|I|Our|Trump|Labour|Starmer)\b")  # e.g. "Faisal Islam: Why ..." (BBC editor analysis)

LOADED = set("""slams slammed slam blasts blasted blast rips ripped torches torched destroys destroyed obliterates
eviscerates shreds shredded humiliates humiliated humiliating chaos chaotic shocking shock stunning stunned
furious fury enraged rage outrage outraged outrageous bombshell epic brutal brutally disaster disastrous
horrific horrifying terrifying insane crazy unhinged meltdown scathing savage savagely dramatic dramatically
explosive firestorm debacle fiasco disgraceful disgrace radical extremist woke mocks mocked mocking
cringe jaw-dropping heartbreaking heartwarming incredible amazing must-see blistering stunner""".split())

STOP = set("""a an the and or but of to in on at for from by with as is are was were be been being it its this that
these those after before over under into about amid against than then not no new says say said will would
can could may might has have had do does did up out off his her their our your he she they we you who what
when where why how which while more most also just now first last year years day days week weeks time
report reports reported news latest update updates live video watch per via between amid among during
some all any one two three four five six seven eight nine ten get gets got make makes made take takes
told tells tell set sets back down being been here there still yet very like
""".split())

def clean_text(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()

def norm_token(w: str) -> str:
    w = w.strip("'’")
    if w.endswith("'s") or w.endswith("’s"):
        w = w[:-2]
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    return w

def tokens(s: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9][a-z0-9'’\-]*", s.lower()):
        for part in w.split("-"):
            part = norm_token(part)
            if not part or part in STOP:
                continue
            if len(part) < 3 and not part.isdigit():
                continue
            out.append(part)
    return out

# ---------------------------------------------------------------- fetching
def fetch(feed: dict) -> tuple[dict, list, str | None]:
    try:
        for attempt, ua in enumerate([BOT_UA, UA, BOT_UA]):
            r = requests.get(feed["url"], headers={"User-Agent": ua, "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.5"}, timeout=25)
            if r.status_code == 200 and feedparser.parse(r.content).entries:
                break
            time.sleep(1 + attempt * 2)
        if r.status_code != 200:
            return feed, [], f"HTTP {r.status_code}"
        parsed = feedparser.parse(r.content)
        if not parsed.entries:
            return feed, [], "no entries"
        return feed, parsed.entries, None
    except Exception as e:  # noqa: BLE001
        return feed, [], type(e).__name__

def entry_time(e) -> dt.datetime | None:
    t = e.get("published_parsed") or e.get("updated_parsed")
    if not t:
        return None
    return dt.datetime(*t[:6], tzinfo=dt.timezone.utc)

def detect_wire(e) -> str | None:
    hay = " ".join(str(x) for x in [e.get("author", ""), e.get("dc_source", ""), e.get("source", {}).get("title", "") if isinstance(e.get("source"), dict) else "",
                                     " ".join(a.get("name", "") for a in e.get("authors", []) if isinstance(a, dict))]).lower()
    hay = f" {hay} "
    for wire, keys in WIRES.items():
        if any(k in hay for k in keys):
            return wire
    return None

def is_excluded(title: str, link: str, cats: list[str]) -> str | None:
    path = urlparse(link).path
    if OPINION_URL.search(path):
        return "url"
    if re.search(r"(^|[-/])(live(?!-service|-action)|takeaways|live-updates|liveblog|as-it-happened)([-/]|$)", path, re.I):
        return "live-or-takeaways"
    if OPINION_TITLE.search(title):
        return "title-label"
    if BYLINE_ANALYSIS.search(title):
        return "byline-analysis"
    if JUNK_TITLE.search(title):
        return "non-news"
    if title.rstrip().endswith("?"):
        return "question-headline"
    if any(OPINION_CATEGORY.search(c) for c in cats):
        return "category"
    return None

def collect(hours: float, now: dt.datetime):
    items, feed_status, excluded = [], [], Counter()
    seen_links = set()
    with ThreadPoolExecutor(24) as ex:
        results = list(ex.map(fetch, FEEDS))
    cutoff = now - dt.timedelta(hours=hours)
    for feed, entries, err in results:
        kept = 0
        for e in entries:
            title = clean_text(e.get("title", ""))
            link = (e.get("link") or "").strip()
            if not title or not link.startswith("http"):
                continue
            key = re.sub(r"[?#].*$", "", link).rstrip("/")
            if key in seen_links:
                continue
            when = entry_time(e)
            if when is None or when < cutoff or when > now + dt.timedelta(hours=2):
                continue
            dm = re.search(r"/(20\d\d)/(\d\d)/(\d\d)/", link)
            if dm:
                try:
                    url_day = dt.datetime(int(dm.group(1)), int(dm.group(2)), int(dm.group(3)), tzinfo=dt.timezone.utc)
                    if url_day < cutoff - dt.timedelta(days=2):
                        excluded["stale-url-date"] += 1
                        continue  # old article resurfacing in a feed with a fresh timestamp
                except ValueError:
                    pass

            cats = [clean_text(t.get("term", "")) for t in e.get("tags", []) if isinstance(t, dict)]
            why = is_excluded(title, link, cats)
            if why:
                excluded[why] += 1
                continue
            summary = clean_text(e.get("summary", ""))[:600]
            seen_links.add(key)
            wire = detect_wire(e)
            if not wire and "abcnews" in link and "/wireStory/" in link:
                wire = "Associated Press"  # ABC News "wireStory" pages carry AP copy
            items.append(dict(
                title=title, link=link, summary=summary, when=when, outlet=feed["outlet"],
                org=wire or feed["org"], wire=wire, lean=feed["lean"], section=feed["section"], kind="rss"))
            kept += 1
        feed_status.append(dict(outlet=feed["outlet"], url=feed["url"], section=feed["section"], error=err, entries=len(entries), kept=kept))
    return items, feed_status, excluded

# ---------------------------------------------------------------- clustering
def vectorize(items):
    df = Counter()
    for it in items:
        tt = tokens(it["title"])
        st = tokens(" ".join(it["summary"].split()[:45]))
        it["_tt"], it["_st"] = tt, st
        df.update(set(tt) | set(st))
    n = len(items)
    idf = {w: math.log((n + 1) / (c + 0.5)) for w, c in df.items()}
    for it in items:
        v = Counter()
        for w in it["_tt"]:
            v[w] += 2.0 * idf[w]
        for w in it["_st"]:
            v[w] += 1.0 * idf[w]
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        it["_v"] = {w: x / norm for w, x in v.items()}
        it["_key"] = {w for w in set(it["_tt"]) if idf[w] > 2.5}
    return idf

def cos(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(w, 0.0) for w, x in a.items())

def section_family(s):
    return "gaming" if s == "gaming" else ("sports" if s == "sports" else "news")

SIM = 0.30

def cluster(items):
    items = sorted(items, key=lambda x: x["when"])
    clusters = []
    for it in items:
        best, best_s = None, 0.0
        for c in clusters:
            if section_family(c["family"]) != section_family(it["section"]):
                continue
            s = max(cos(it["_v"], m["_v"]) for m in c["items"])
            shared = max(len(it["_key"] & m["_key"]) for m in c["items"])
            avg = sum(cos(it["_v"], m["_v"]) for m in c["items"]) / len(c["items"])
            if s >= SIM and shared >= 2 and avg >= SIM * 0.6 and s > best_s:
                best, best_s = c, s
        if best:
            best["items"].append(it)
        else:
            clusters.append(dict(items=[it], family=it["section"]))
    return clusters

# ---------------------------------------------------------------- independence
def jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / max(1, len(a | b))

def independent_groups(c):
    """Union members into groups that are NOT independent of each other:
    same ownership org (or same wire), near-identical copy, or explicit attribution."""
    its = c["items"]
    parent = list(range(len(its)))
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    def union(i, j):
        parent[find(i)] = find(j)
    for i in range(len(its)):
        for j in range(i + 1, len(its)):
            a, b = its[i], its[j]
            if a["org"] == b["org"]:
                union(i, j); continue
            if len(a["_st"]) > 8 and jaccard(a["_st"], b["_st"]) >= 0.7:
                union(i, j); continue  # reprinted copy
            if a["title"].lower() == b["title"].lower():
                union(i, j); continue
            for x, y in ((a, b), (b, a)):
                txt = (x["title"] + " " + x["summary"]).lower()
                name = y["outlet"].lower().replace("the ", "")
                if re.search(r"(according to|first reported by|reported by|told|cited by|citing|per)\s+(the\s+)?" + re.escape(name), txt):
                    union(i, j)
            if a.get("about_org") and a["about_org"] == b["org"] or b.get("about_org") and b["about_org"] == a["org"]:
                union(i, j)
    groups = defaultdict(list)
    for i in range(len(its)):
        groups[find(i)].append(its[i])
    return list(groups.values())


# ---------------------------------------------------------------- sourcing quality
ANON = re.compile(
    r"(^sources?:|^report:|\bper (a )?reports?\b|, per\b|people familiar with|person familiar with|sources? (familiar|close) (to|with)|according to (two |three |several |multiple )?(people|sources|officials|a source|an official|insiders?)\b(?! (named|identified))|"
    r"\b(a |two |three |several |multiple |unnamed |anonymous |senior |western |u\.s\. |israeli |administration )?sources? (said|say|says|told|tell|confirmed|claim)|"
    r"\bwho (spoke|asked) (on|for) (the )?condition of anonymity|on condition of anonymity|requested anonymity|declined to be (named|identified)|"
    r"not authori[sz]ed to (speak|discuss)|speaking anonymously|\banonymous(ly)? (official|source|insider|person|officials|sources)|unnamed (official|source|officials|sources|person)|"
    r"\binsiders?\b|\bleak(s|ed|er)?\b|\brumou?r(s|ed)?\b|\breportedly\b|\bit is understood\b|\bis said to be\b|\bare said to be\b|"
    r"according to (a |media |local media |unconfirmed )?reports?\b|\bunconfirmed\b)",
    re.I)

def paragraphs(html_text: str) -> list[str]:
    ps = re.findall(r"<p[^>]*>(.*?)</p>", html_text, re.S | re.I)
    out = []
    for p in ps:
        t = clean_text(p)
        if len(t) > 60 and not re.search(r"(cookie|subscribe|sign up|newsletter|all rights reserved|copyright|javascript|document\.|function\s*\(|[{};]{2})", t, re.I):
            out.append(t)
    return out

def fetch_body(url: str) -> list[str] | None:
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=15)
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            return None
        ps = paragraphs(r.text[:600_000])
        return ps or None
    except Exception:  # noqa: BLE001
        return None

def assess_sourcing(clusters):
    """Mark each report: anon=True if its headline, RSS summary, or opening
    paragraphs (where the core facts sit) rest on anonymous / unnamed / rumour
    attribution. body_checked=True when we could read the article's opening."""
    todo = [m for c in clusters for m in c["items"] if m["kind"] == "rss"]
    with ThreadPoolExecutor(24) as ex:
        bodies = list(ex.map(lambda m: fetch_body(m["link"]), todo))
    for m, body in zip(todo, bodies):
        lede = " ".join((body or [])[:5])
        slug = urlparse(m["link"]).path.replace("-", " ")
        hit = (ANON.search(m["title"]) or ANON.search(m["summary"]) or (ANON.search(lede) if lede else None)
               or re.search(r"\b(sources say|sources said|per sources|report says|reportedly|rumou?r|leak(ed)?)\b", slug, re.I))
        m["anon"] = bool(hit)
        m["anon_phrase"] = hit.group(0) if hit else ""
        m["body_checked"] = bool(body)
        m["lede"] = lede[:1500]
        tail = " ".join((body or [])[-3:])[-300:]
        credit = re.search(r"\b(REUTERS|AFP|AP|BLOOMBERG|NYTIMES|THE NEW YORK TIMES|WASHINGTON POST|DPA|XINHUA)\.?\s*$", tail)
        if credit and not m.get("wire"):
            name = {"REUTERS": "Reuters", "AFP": "AFP", "AP": "Associated Press", "BLOOMBERG": "Bloomberg", "NYTIMES": "New York Times",
                    "THE NEW YORK TIMES": "New York Times", "WASHINGTON POST": "Washington Post", "DPA": "dpa", "XINHUA": "Xinhua"}[credit.group(1)]
            m["wire"] = name
            m["org"] = name
        if lede and not m.get("wire"):
            head = lede[:400]
            for wire, pat in (("Associated Press", r"\(AP\)|Associated Press"), ("Reuters", r"\(Reuters\)|Reuters\s*[-–—]"), ("AFP", r"\(AFP\)|AFP\s*[-–—]"), ("The Canadian Press", r"Canadian Press")):
                if re.search(pat, head):
                    m["wire"] = wire
                    m["org"] = wire
                    break

AGREE = 0.36

def agreeing_core(c):
    """Keep only the independent groups whose reports state the same core facts:
    groups are linked when some report in one is strongly similar to some report
    in the other; return the largest linked set of groups (and its best link)."""
    groups = independent_groups(c)
    n = len(groups)
    best = {}
    for i in range(n):
        for j in range(i + 1, n):
            s = max((cos(a["_v"], b["_v"]) for a in groups[i] for b in groups[j] if a["_v"] and b["_v"]), default=0.0)
            if any(a["kind"] == "x" or b["kind"] == "x" or (a.get("_forced") and a.get("_forced") == b.get("_forced")) for a in groups[i] for b in groups[j]):
                s = max(s, AGREE)  # X posts were matched to this story explicitly by the X input file
            best[(i, j)] = s
    parent = list(range(n))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    for (i, j), s in best.items():
        if s >= AGREE:
            parent[find(i)] = find(j)
    comps = defaultdict(list)
    for i in range(n):
        comps[find(i)].append(i)
    core = max(comps.values(), key=lambda ids: (len(ids), sum(len(groups[i]) for i in ids)))
    top_link = max((s for (i, j), s in best.items() if i in core and j in core), default=0.0)
    return [groups[i] for i in core], top_link

# ---------------------------------------------------------------- headline
LABEL_PREFIX = re.compile(r"^(stat\+|breaking|exclusive|update[d]?|just in|watch|live|video|world|news)\s*[:|\-–—]\s*", re.I)

def tidy_headline(t: str) -> str:
    t = LABEL_PREFIX.sub("", t).strip()
    t = re.sub(r"\s*[|\-–—]\s*(BBC News|Fox News|CBS News|ABC News|NBC News|Al Jazeera|The Guardian|DW).*$", "", t)
    return t

def pick_headline(c):
    keys = Counter()
    for m in c["items"]:
        keys.update(set(m["_tt"]))
    def score(m):
        t = m["title"]
        words = re.findall(r"[A-Za-z'’\-]+", t.lower())
        loaded = sum(1 for w in words if w in LOADED)
        quotes = t.count("‘") + t.count("“") + t.count('"') + t.count("'") // 2
        centrality = sum(keys[w] for w in set(m["_tt"])) / (1 + len(set(m["_tt"])))
        length_pen = abs(len(t) - 75) / 40
        return centrality - 3 * loaded - 0.8 * quotes - length_pen - (2 if "!" in t else 0) - (1 if ":" in t else 0)
    best = max(c["items"], key=score)
    return tidy_headline(best["title"])

# ---------------------------------------------------------------- section choice
KW = {
    "sports": "nfl nba nhl mlb mls fifa uefa premier league cup match season coach quarterback touchdown goal goals striker playoff championship tournament olympic olympics tennis golf cricket rugby f1 grand prix boxing ufc stanley football basketball hockey baseball soccer athlete".split(),
    "health": "health hospital disease virus vaccine vaccines cancer drug drugs fda medical patients patient doctors nurses outbreak measles flu covid dementia obesity mental nutrition diet who".split(),
    "scitech": "scientist scientists study researchers space nasa spacex rocket planet asteroid climate species fossil ai artificial intelligence openai anthropic google apple microsoft meta nvidia chip chips software cyber hacker hackers hack breach data quantum robot tech technology starlink satellite".split(),
    "gaming": "nintendo playstation xbox switch steam game gaming gamer esports".split(),
}
WORLD_HINT = set("""ukraine russia israel gaza iran china india pakistan japan korea syria lebanon yemen sudan africa europe
european eu un nato mexico brazil venezuela canada canadian britain uk france germany spain italy poland turkey saudi
netanyahu putin zelensky xi minister president election parliament embassy war ceasefire""".split())

def choose_section(c):
    votes = Counter(m["section"] for m in c["items"] if m["section"] != "general")
    if votes:
        top = votes.most_common()
        # specialist sections win if any specialist feed carried it and no world feed outvotes it
        return top[0][0]
    toks = Counter()
    for m in c["items"]:
        toks.update(m["_tt"] + m["_st"])
    scores = {k: sum(toks[w] for w in v) for k, v in KW.items()}
    k, s = max(scores.items(), key=lambda kv: kv[1])
    if s >= 3:
        return k
    if sum(toks[w] for w in WORLD_HINT) >= 2:
        return "world"
    return "more"

# ---------------------------------------------------------------- X / curation input
def load_json(path):
    if path and Path(path).exists():
        return json.loads(Path(path).read_text())
    return None

def matches(entry, c):
    urls = [m["link"] for m in c["items"]]
    for u in entry.get("match_urls", []):
        if any(u in x for x in urls):
            return True
    kws = entry.get("match_keywords")
    if kws:
        toks = set()
        for m in c["items"]:
            toks |= set(m["_tt"]) | set(m["_st"])
        need = [t for k in kws for t in tokens(k)]
        return bool(need) and all(t in toks for t in need)
    return False

def apply_x(clusters, xdata, cutoff=None):
    """X posts only corroborate an existing cluster; they never create a story.
    Only posts marked kind 'official' or 'reporter' (on-the-record factual
    statements) are accepted."""
    used = 0
    if not xdata:
        return used
    for entry in xdata.get("posts", []):
        if entry.get("kind") not in ("official", "reporter"):
            continue
        created = dt.datetime.fromisoformat(entry["created_at"].replace("Z", "+00:00"))
        if cutoff and created < cutoff:
            continue  # stale corroboration file: ignore old posts
        hits = [c for c in clusters if matches(entry, c)]
        if not hits:
            continue
        c = max(hits, key=lambda c: len(c["items"]))  # the main cluster for this event
        c["items"].append(dict(
            title=entry.get("text", "")[:280], link=entry["url"], summary=entry.get("text", ""),
            when=created, outlet=f"{entry.get('name', entry['handle'])} on X (@{entry['handle']})",
            org=entry.get("org") or entry["handle"], wire=None, lean=entry.get("lean", "na"),
            section="general", kind="x", about_org=entry.get("amplifies_org"),
            anon=False, body_checked=True, _tt=[], _st=[], _v={}, _key=set()))
        used += 1
    return used

# ---------------------------------------------------------------- build
def build(args):
    now = dt.datetime.now(dt.timezone.utc)
    local_now = now.astimezone(TZ)
    edition = local_now.date()
    items, feed_status, excluded = collect(args.hours, now)
    curation = load_json(args.curation) or {}
    ex_urls = [e["url"] for e in curation.get("exclude", [])]
    before = len(items)
    items = [it for it in items if not any(u in it["link"] for u in ex_urls)]
    excluded["curation"] = before - len(items)
    idf = vectorize(items)
    clusters = cluster(items)
    for group in curation.get("merge", []):
        hit = [c for c in clusters if any(u in m["link"] for m in c["items"] for u in group)]
        if hit:
            for c in hit[1:]:
                hit[0]["items"] += c["items"]
                clusters.remove(c)
            for m in hit[0]["items"]:
                m["_forced"] = id(hit[0])  # a person/routine confirmed these reports are the same event
    xdata = load_json(args.x_input)
    x_used = apply_x(clusters, xdata, now - dt.timedelta(hours=args.hours))

    published, single, weak, curated_drops = [], [], [], []
    multi = [c for c in clusters if len(independent_groups(c)) >= 2]
    for c in clusters:
        if len(independent_groups(c)) < 2:
            single.append(c)
    assess_sourcing(multi)
    for c in multi:
        for m in c["items"]:
            m.setdefault("anon", False); m.setdefault("body_checked", m["kind"] == "x")
        # anonymous-sourced reports never count as a confirmation
        solid = [m for m in c["items"] if not m["anon"]]
        groups, link = agreeing_core(dict(items=solid)) if solid else ([], 0)
        solid = [m for g in groups for m in g]
        checked = any(m["body_checked"] for m in solid)
        if len(groups) < 2 and len(independent_groups(dict(items=[m for m in c["items"] if not m["anon"]]))) >= 2 and not any(m["anon"] for m in c["items"]):
            c["no_agreement"] = True
            single.append(c)
            continue
        if len(groups) < 2 or not checked:
            c["weak_reason"] = ("anonymous or rumour attribution: " + "; ".join(sorted({f'{m["outlet"]}: "{m["anon_phrase"]}"' for m in c["items"] if m["anon"]}))) if any(m["anon"] for m in c["items"]) else "could not read any report to confirm on-the-record sourcing"
            weak.append(c)
            continue
        c["items"] = solid
        c["agreement"] = round(link, 2)
        c["groups"] = groups
        c["n_indep"] = len(groups)
        leans = {LEAN_SCORE[g[0]["lean"]] for g in groups if LEAN_SCORE.get(g[0]["lean"]) is not None}
        c["cross"] = bool(leans) and (min(leans) < 0 and max(leans) > 0)
        c["section"] = choose_section(c)
        c["headline"] = pick_headline(c)
        c["summary"] = ""
        c["latest"] = max(m["when"] for m in c["items"])
        urls = sorted(m["link"] for m in c["items"] if m["kind"] == "rss")
        c["id"] = hashlib.sha1(urls[0].encode()).hexdigest()[:10]
        for entry in curation.get("stories", []):
            if matches(entry, c):
                if entry.get("drop"):
                    c["dropped_by_curation"] = entry.get("reason", "curation")
                c["headline"] = entry.get("headline", c["headline"])
                c["curated"] = "headline" in entry
                c["summary"] = entry.get("summary", "")
                if entry.get("section"):
                    c["section"] = entry["section"]
                break
        if c.get("dropped_by_curation"):
            curated_drops.append(c)
            continue
        age_h = (now - c["latest"]).total_seconds() / 3600
        c["score"] = c["n_indep"] * 1.0 + (1.5 if c["cross"] else 0) + max(0, 1 - age_h / 36)
        published.append(c)

    # merge pass: any two published clusters that are clearly the same story (safety net vs. doubles)
    published = dedupe(published, idf)

    published.sort(key=lambda c: -c["score"])
    # front page: the most widely corroborated stories of the day, from any section
    top = sorted(published, key=lambda c: (-c["score"]))[:TOP_N]
    top_ids = {c["id"] for c in top}
    by_section = {k: [c for c in published if c["section"] == k and c["id"] not in top_ids] for k, _ in SECTIONS}

    stats = dict(
        generated_utc=now.isoformat(), edition=edition.isoformat(), items_considered=len(items),
        excluded_opinion_or_nonnews=dict(excluded), excluded_total=sum(excluded.values()),
        clusters=len(clusters), published=len(published), dropped_single_source=len(single),
        dropped_anonymous_or_weak=len(weak),
        dropped_by_curation=len(curated_drops),
        dropped_no_agreement=sum(1 for c in single if c.get("no_agreement")),
        x_posts_used=x_used, top=len(top),
        sections={k: len(v) for k, v in by_section.items()},
        sections_including_front={k: len([c for c in published if c["section"] == k]) for k, _ in SECTIONS},
        cross_spectrum=sum(1 for c in published if c["cross"]),
        feeds_failed=[f for f in feed_status if f["error"]],
        feeds_ok=sum(1 for f in feed_status if not f["error"]), feeds_total=len(feed_status),
    )
    out = Path(args.out)
    render(out, edition, local_now, top, by_section, stats, feed_status)
    # audit trail of what was dropped (not published on the site's pages; kept for review)
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data" / "last_run.json").write_text(json.dumps(dict(
        stats=stats,
        published=[serial(c) for c in published],
        dropped_anonymous_or_weak=[dict(reason=c["weak_reason"], headline=c["items"][0]["title"], sources=[(m["outlet"], m["link"]) for m in c["items"]]) for c in weak],
        dropped_single_source=[dict(outlet=c["items"][0]["outlet"], title=c["items"][0]["title"], link=c["items"][0]["link"]) for c in single],
    ), indent=1, default=str))
    return stats

def cluster_terms(c, idf):
    v = Counter()
    for m in c["items"]:
        for w in set(m["_tt"]) | set(m["_st"]) | set(tokens(m.get("lede", "")[:700])):
            v[w] += 1
    return {w for w, n in v.items() if idf.get(w, 0) > 3.0 and (n >= 2 or len(c["items"]) <= 2)}

def same_story(a, b, idf):
    sims = [cos(x["_v"], y["_v"]) for x in a["items"] for y in b["items"] if x["_v"] and y["_v"]]
    if not sims:
        return False
    avg = sum(sims) / len(sims)
    ta, tb = cluster_terms(a, idf), cluster_terms(b, idf)
    shared = ta & tb
    overlap = len(shared) / max(1, min(len(ta), len(tb)))
    if os.environ.get("DEBUG_PAIRS") and avg >= 0.1:
        print(f"PAIR avg={avg:.2f} max={max(sims):.2f} shared={len(shared)} ov={overlap:.2f} | {a['items'][0]['title'][:50]} || {b['items'][0]['title'][:50]}", file=sys.stderr)
    return (avg >= 0.3 and max(sims) >= 0.4) or (avg >= 0.2 and max(sims) >= 0.3 and len(shared) >= 10 and overlap >= 0.3)

def dedupe(cs, idf):
    changed = True
    while changed:
        changed = False
        for i in range(len(cs)):
            for j in range(i + 1, len(cs)):
                a, b = cs[i], cs[j]
                if section_family(a["section"]) != section_family(b["section"]):
                    continue
                if same_story(a, b, idf):
                    # judged the same event: one card, all sources kept
                    a["items"] = a["items"] + b["items"]
                    a["groups"] = independent_groups(a)
                    a["n_indep"] = len(a["groups"])
                    a["score"] = max(a["score"], b["score"]) + 0.5
                    a["cross"] = a["cross"] or b["cross"]
                    a["latest"] = max(a["latest"], b["latest"])
                    a["headline"] = a["headline"] if a.get("curated") else pick_headline(a)
                    cs.pop(j)
                    changed = True
                    break
            if changed:
                break
    return cs

def serial(c):
    return dict(id=c["id"], headline=c["headline"], summary=c["summary"], section=c["section"], independent_sources=c["n_indep"], agreement=c.get("agreement"),
                cross_spectrum=c["cross"],
                sources=[dict(outlet=m["outlet"], org=m["org"], lean=m["lean"], title=m["title"], link=m["link"], when=m["when"].isoformat(), kind=m["kind"]) for m in c["items"]])

# ---------------------------------------------------------------- rendering
def fmt_date(d: dt.date) -> str:
    return f"{d.strftime('%A')}, {d.strftime('%B')} {d.day}, {d.year}"

def fmt_time(t: dt.datetime) -> str:
    t = t.astimezone(TZ)
    h = t.hour % 12 or 12
    ampm = "a.m." if t.hour < 12 else "p.m."
    return f"{h}:{t.minute:02d} {ampm} Pacific time"

def fmt_short(t: dt.datetime, edition: dt.date) -> str:
    t = t.astimezone(TZ)
    h = t.hour % 12 or 12
    ampm = "a.m." if t.hour < 12 else "p.m."
    s = f"{h}:{t.minute:02d} {ampm}"
    if t.date() != edition:
        s = f"{t.strftime('%b')} {t.day}, " + s
    return s

E = html.escape

def card(c, edition, rank=None):
    seen, srcs = set(), []
    for m in sorted(c["items"], key=lambda m: m["when"]):
        if m["link"] in seen:
            continue
        seen.add(m["link"])
        srcs.append(m)
    li = "".join(
        f'<li><a href="{E(m["link"])}" rel="noopener" target="_blank">{E(m["outlet"])}</a>'
        f'<span class="orig">{E(m["title"] if m["kind"] == "rss" else "Post on X: " + m["title"][:160])}</span>'
        + (f'<span class="via">Wire copy: {E(m["wire"])}</span>' if m.get("wire") else "") +
        f'<time datetime="{m["when"].isoformat()}">{fmt_short(m["when"], edition)}</time></li>' for m in srcs)
    summ = f'<p class="dek">{E(c["summary"])}</p>' if c.get("summary") else ""
    label = SECTION_NAMES.get(c["section"], "")
    kicker = f'<p class="kicker">{E(label)}</p>' if rank else ""
    n = c["n_indep"]
    return (f'<article class="story" id="s-{c["id"]}">{kicker}<h3>{E(c["headline"])}</h3>{summ}'
            f'<details><summary>{n} independent sources <span class="muted">({len(srcs)} reports)</span></summary>'
            f'<ul class="sources">{li}</ul></details></article>')

CSS = (ROOT / "newsgen" / "style.css")

def page(title, body, rel="", desc="Daily straight-news digest. Each story is clustered once and listed only when at least two independent outlets reported it."):
    return f"""<!doctype html>
<html lang="en-CA">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)}</title>
<meta name="description" content="{E(desc)}">
<link rel="stylesheet" href="{rel}style.css">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="masthead"><div class="wrap">
<a class="brand" href="{rel}index.html">The Daily Brief</a>
<nav aria-label="Site"><a href="{rel}index.html">Today</a><a href="{rel}archive/index.html">Archive</a><a href="{rel}about.html">About</a></nav>
</div></header>
<main id="main" class="wrap">
{body}
</main>
<footer class="wrap foot"><p>Headlines summarize what the linked outlets reported. Every story links to its original sources. No ads, no tracking.</p></footer>
</body>
</html>
"""

def edition_body(edition, local_now, top, by_section, stats, archive=False):
    nav = "".join(f'<a href="#{k}">{E(n)}</a>' for k, n in SECTIONS)
    parts = [f'<div class="dateline"><h1>{fmt_date(edition)}</h1>'
             f'<p class="updated">Updated <time datetime="{local_now.isoformat()}">{fmt_time(local_now)}</time> · '
             f'{stats["published"]} stories, each reported by at least two independent sources</p>'
             f'<nav class="sections" aria-label="Sections"><a href="#top">Most interesting today</a>{nav}</nav></div>']
    parts.append('<section id="top" class="top" aria-labelledby="top-h"><h2 id="top-h">Most interesting today</h2><div class="grid lead">'
                 + "".join(card(c, edition, rank=True) for c in top) + "</div></section>")
    for k, name in SECTIONS:
        cs = by_section.get(k) or []
        if not cs:
            parts.append(f'<section id="{k}" aria-labelledby="{k}-h"><h2 id="{k}-h">{E(name)}</h2>'
                         f'<p class="note">No {E(name.lower())} story in this edition was reported by two independent outlets with on-the-record sourcing.</p></section>')
            continue
        parts.append(f'<section id="{k}" aria-labelledby="{k}-h"><h2 id="{k}-h">{E(name)}</h2><div class="grid">'
                     + "".join(card(c, edition) for c in cs) + "</div></section>")
    return "\n".join(parts)

def render(out: Path, edition, local_now, top, by_section, stats, feed_status):
    out.mkdir(parents=True, exist_ok=True)
    (out / "archive").mkdir(exist_ok=True)
    (out / "style.css").write_text(CSS.read_text())
    (out / ".nojekyll").write_text("")
    title = f"The Daily Brief · {fmt_date(edition)}"
    (out / "index.html").write_text(page(title, edition_body(edition, local_now, top, by_section, stats)))
    (out / "archive" / f"{edition.isoformat()}.html").write_text(
        page(title, '<p class="note">Archived edition.</p>' + edition_body(edition, local_now, top, by_section, stats, archive=True), rel="../"))
    # prune and index archive
    pages = sorted((out / "archive").glob("????-??-??.html"), reverse=True)
    for p in pages[ARCHIVE_DAYS:]:
        p.unlink()
    pages = pages[:ARCHIVE_DAYS]
    lis = "".join(f'<li><a href="{p.name}">{fmt_date(dt.date.fromisoformat(p.stem))}</a></li>' for p in pages)
    (out / "archive" / "index.html").write_text(page("Archive · The Daily Brief", f"<h1>Archive</h1><p>The last {ARCHIVE_DAYS} daily editions.</p><ul class=\"archive\">{lis}</ul>", rel="../"))
    outlets = sorted({f["outlet"] for f in feed_status if not f["error"]})
    about = f"""<h1>About The Daily Brief</h1>
<p>The Daily Brief is an automated digest of straight-news reporting, rebuilt every morning (Pacific time).</p>
<h2>How a story gets on this page</h2>
<ul>
<li><strong>Two independent sources, minimum.</strong> A story is published only when at least two independent news organisations reported it. Outlets with the same owner, two outlets running the same wire copy, or an outlet whose report only cites another outlet count as one source. Stories reported by a single organisation are left out.</li>
<li><strong>One card per event.</strong> Reports of the same event are grouped together, and the group is listed once, with every source linked.</li>
<li><strong>On-the-record sourcing.</strong> Reports whose headline, summary or opening paragraphs rest on anonymous or unnamed sources ("people familiar with", "sources said"), leaks, rumours or "reportedly" do not count as a confirmation. If fewer than two independent on-the-record reports remain, or none of the reports could be read to check, the story is left out.</li>
<li><strong>No opinion.</strong> Opinion pieces, columns, editorials, analysis, reviews, live blogs, deals and sponsored content are filtered out by their section, URL and labels.</li>
<li><strong>A broad mix of outlets.</strong> Feeds are drawn on purpose from outlets rated left, centre and right by public media-bias ratings, plus specialist science, health, gaming and sports outlets. Stories reported across that spread rank higher.</li>
<li><strong>Plain headlines.</strong> The headline shown is the plainest wording among the sources, or a short factual line written from what the sources agree on. Open "sources" on any card to see each outlet's own headline.</li>
</ul>
<h2>Limits</h2>
<p>The grouping and filtering are automated. They can occasionally miss a duplicate or a mislabelled opinion piece. "Two outlets reported it" is not the same as independent verification, and no site is perfectly neutral. Always check the linked reporting.</p>
<h2>Outlets checked for this edition</h2>
<p class="outlets">{E(", ".join(outlets))}.</p>
<p>Last run: {stats["items_considered"]} news reports considered, {stats["excluded_total"]} opinion or non-news items filtered out, {stats["dropped_single_source"]} single-source stories and {stats["dropped_anonymous_or_weak"]} stories resting on anonymous or unconfirmed sourcing left out, {stats["published"]} stories published.</p>"""
    (out / "about.html").write_text(page("About · The Daily Brief", about))

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs"))
    ap.add_argument("--x-input", default=str(ROOT / "data" / "x_corroboration.json"))
    ap.add_argument("--curation", default=str(ROOT / "data" / "curation.json"))
    ap.add_argument("--hours", type=float, default=36)
    args = ap.parse_args(argv)
    stats = build(args)
    print(json.dumps({k: v for k, v in stats.items() if k != "feeds_failed"}, indent=1))
    for f in stats["feeds_failed"]:
        print(f"FEED FAILED: {f['outlet']} {f['url']} ({f['error']})", file=sys.stderr)
    return 0

if __name__ == "__main__":
    sys.exit(main())
