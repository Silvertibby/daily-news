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
    ("tech", "Tesla, AI & Tech"),
    ("world", "World and National"),
    ("science", "Science"),
    ("health", "Health and Wellness"),
    ("gaming", "Gaming"),
    ("sports", "Sports"),
    ("more", "Business, Politics and More"),
]
SECTION_NAMES = dict(SECTIONS)
LEAN_SCORE = {"left": -2, "lean-left": -1, "center": 0, "lean-right": 1, "right": 2, "na": None}
ARCHIVE_DAYS = 7
TOP_N = 6            # "Most interesting today" (non-tech stories; tech has its own lead section)
SECTION_CAP = {"tech": 14, "world": 8, "science": 6, "health": 6, "gaming": 6, "sports": 6, "more": 6}
# A primary source (an organisation's own on-the-record statement: official newsroom feed or
# official X account) counts as one source. A story still needs >=1 independent news outlet.
PRIMARY_COUNTS_AS_SOURCE = True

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
    r"sound off|big reaction|sparks? (a )?(big )?reaction|goes viral|viral video|app spotlight|the download:|\bhow to\b|\bhands-on\b|\bvs\.?\s|\bunboxing\b|price drop|drops to \$|\$\d+ off|\bon sale\b|\bbest (\w+ ){0,3}(phones?|laptops?|tablets?|headphones?|apps?|chargers?|cases?|deals?)\b|\btop \d+\b|^\d+ (best|ways|things|tips|reasons)\b|\bgift guide|\bpodcast\b|\bspoiler|\bgifts? (to buy|for|ideas)|best gifts|stocking stuffers|to buy or wishlist|preview|updates and more|backlash|exceeded expectations|appears to pick side|our favourite|our favorite|what we're playing|you should|should you|we need|why i |i tried)",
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

# ---------------------------------------------------------------- tech focus
TECH_TOP = re.compile(r"\b(Tesla|SpaceX|xAI|Grok|Starlink|Starship|Musk|Optimus|Cybertruck|Robotaxi|Neuralink|Full Self-Driving|FSD|Model [3YSX]|Giga(factory|texas))\b", re.I)
TECH_AI = re.compile(r"\b(OpenAI|ChatGPT|Anthropic|Claude|Gemini|DeepMind|Nvidia|NVIDIA|artificial intelligence|machine learning|LLMs?|chatbots?|AGI|data cent(?:er|re)s?|GPUs?|semiconductors?|chips?|TSMC|Intel|AMD|Qualcomm|robots?|robotics|humanoids?|autonomous|self-driving|driverless|Waymo|Zoox|quantum|cryptograph\w*|encryption|Copilot|Perplexity|Mistral|DeepSeek|Llama)\b", re.I)
TECH_AI_CASE = re.compile(r"\b(AI|A\.I\.|EVs?)\b")           # case-sensitive: avoids 'ai' / 'ev' in other words
TECH_GEN = re.compile(r"\b(Apple|iPhone|iPad|MacBook|iOS|Google|Alphabet|Microsoft|Windows|Meta Platforms|Meta's|Samsung|Android|Amazon Web Services|AWS|open[- ]source|electric vehicles?|batter(?:y|ies)|satellites?|smartphones?|cyberattack|ransomware|data breach|software|startup|IPO)\b", re.I)

def tech_level(text: str) -> float:
    """Ranking boost for Tesla / SpaceX / xAI / AI / chips / robotics / EVs etc."""
    if TECH_TOP.search(text):
        return 2.0
    if TECH_AI.search(text) or TECH_AI_CASE.search(text):
        return 1.5
    if TECH_GEN.search(text):
        return 0.8
    return 0.0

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
                org=wire or feed["org"], wire=wire, lean=feed["lean"], section=feed["section"], kind="rss",
                official=bool(feed.get("official"))))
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

CITED = {
    "new york times": r"new york times|nyt|ny times", "wall street journal": r"wall street journal|wsj", "financial times": r"financial times",
    "washington post": r"washington post|wapo", "reuters": "reuters", "bloomberg": "bloomberg", "the information": "the information",
    "axios": "axios", "politico": "politico", "cnbc": "cnbc", "the verge": "the verge", "techcrunch": "techcrunch", "electrek": "electrek",
    "cnn": "cnn", "fox news": "fox news", "bbc": "bbc", "the guardian": "the guardian", "semafor": "semafor", "wired": "wired",
    "ars technica": "ars technica", "business insider": "business insider", "the telegraph": "the telegraph", "daily mail": "daily mail",
    "nbc news": "nbc news", "cbs news": "cbs news", "abc news": "abc news", "sky news": "sky news", "teslarati": "teslarati", "9to5mac": "9to5mac",
    "the atlantic": "the atlantic", "forbes": "forbes", "yahoo finance": "yahoo finance",
}
CITED_RE = {k: (re.compile(r"(?:according to|reported by|reports? from|per|via|citing|cited by|told|first reported by|originally reported by)\s+(?:the\s+)?(?:%s)\b" % v, re.I),
                re.compile(r"\b(?:%s)\s+(?:first\s+)?(?:reports?|reported|is reporting|has reported|said|says|cites|found|obtained|revealed)\b" % v, re.I))
            for k, v in CITED.items()}

def cited_outlets(m) -> set:
    txt = m["title"] + " . " + m["summary"] + " . " + m.get("lede", "")[:1500]
    out = {k for k, (a, b) in CITED_RE.items() if a.search(txt) or b.search(txt)}
    own = norm_name(m["outlet"])
    return {k for k in out if k != own and not own.endswith(k)}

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
                if y["kind"] == "x" or y.get("official") or x["kind"] == "x":
                    continue  # an outlet quoting a company/agency statement is still independent of it
                txt = (x["title"] + " " + x["summary"] + " " + x.get("lede", "")[:1500]).lower()
                name = re.escape(re.sub(r"\s*\(official\)$", "", y["outlet"].lower()).replace("the ", ""))
                if (re.search(r"(according to|first reported by|reported by|originally reported by|told|cited by|citing|per|via|h/t)\s+(the\s+)?" + name, txt)
                        or re.search(r"\b" + name + r"\s+(first\s+)?(reported|reports|is reporting|said|says|has reported)\b", txt)):
                    union(i, j)
            if a.get("about_org") and a["about_org"] == b["org"] or b.get("about_org") and b["about_org"] == a["org"]:
                union(i, j)
    # reports citing the same third-party outlet rest on that outlet's report: not independent of each other,
    # nor of that outlet's own article when it is in the cluster
    cites = {}
    for i, m in enumerate(its):
        if m["kind"] == "x" or m.get("official"):
            continue
        for k in cited_outlets(m):
            if k in cites:
                union(i, cites[k])
            else:
                cites[k] = i
            for j, o in enumerate(its):
                if j != i and o["kind"] == "rss" and not o.get("official") and (norm_name(o["outlet"]) == k or norm_name(o["outlet"]).endswith(k)):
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

YT_ID = re.compile(r"(?:youtube(?:-nocookie)?\.com/embed/|youtube\.com/watch\?v=|youtu\.be/)([A-Za-z0-9_-]{11})")

def youtube_ids(page_html: str) -> list[str]:
    """YouTube videos the article itself embeds (iframes, og:video, VideoObject).
    Plain links to other videos are ignored."""
    cands = re.findall(r"<iframe[^>]+(?:src|data-src)=[\"']([^\"']+)[\"']", page_html, re.I)
    cands += re.findall(r"<meta[^>]+property=[\"']og:video(?::url|:secure_url)?[\"'][^>]+content=[\"']([^\"']+)", page_html, re.I)
    cands += re.findall(r'"embedUrl"\s*:\s*"([^"]+)"', page_html)
    ids = []
    for u in cands:
        m = YT_ID.search(u.replace("\\/", "/"))
        if m and m.group(1) not in ids:
            ids.append(m.group(1))
    return ids

def fetch_page(url: str) -> dict:
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=15)
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            return dict(paras=None, yt=[])
        txt = r.text[:900_000]
        canon = re.search(r'<link[^>]+rel=["\']canonical["\'][^>]*href=["\']([^"\']+)', txt[:200_000]) or re.search(r'<link[^>]+href=["\']([^"\']+)["\'][^>]*rel=["\']canonical', txt[:200_000])
        return dict(paras=paragraphs(txt[:600_000]) or None, yt=youtube_ids(txt), canon=canon.group(1) if canon else "")
    except Exception:  # noqa: BLE001
        return dict(paras=None, yt=[], canon="")

def site_key(url: str) -> str:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    parts = host.split(".")
    return ".".join(parts[-3:] if len(parts) >= 3 and parts[-2] in ("co", "com", "org") else parts[-2:])

def fetch_body(url: str) -> list[str] | None:
    return fetch_page(url)["paras"]

def assess_sourcing(clusters):
    """Mark each report: anon=True if its headline, RSS summary, or opening
    paragraphs (where the core facts sit) rest on anonymous / unnamed / rumour
    attribution. body_checked=True when we could read the article's opening."""
    todo = [m for c in clusters for m in c["items"] if m["kind"] == "rss"]
    with ThreadPoolExecutor(24) as ex:
        pages = list(ex.map(lambda m: fetch_page(m["link"]), todo))
    dom_org = {}
    for m in todo:
        dom_org.setdefault(site_key(m["link"]), m["org"])
    for m, pg in zip(todo, pages):
        body = pg["paras"]
        m["yt"] = pg["yt"]
        canon = pg.get("canon") or ""
        if canon.startswith("http") and site_key(canon) != site_key(m["link"]):
            # a syndicated copy: the article is another outlet's (e.g. a NYT story republished by Straits Times)
            m["syndicated_from"] = site_key(canon)
            m["org"] = dom_org.get(site_key(canon), "syndicated:" + site_key(canon))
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
    "science": "scientist scientists study researchers space nasa rocket planet asteroid climate species fossil astronomer physics biology".split(),
    "gaming": "nintendo playstation xbox switch steam game gaming gamer esports".split(),
}
WORLD_HINT = set("""ukraine russia israel gaza iran china india pakistan japan korea syria lebanon yemen sudan africa europe
european eu un nato mexico brazil venezuela canada canadian britain uk france germany spain italy poland turkey saudi
netanyahu putin zelensky xi minister president election parliament embassy war ceasefire""".split())

def cluster_tech_level(c) -> float:
    """Highest tech level among the cluster's outlet headlines (so one loose mention in a
    summary does not pull a world story into the tech section)."""
    lv = [tech_level(m["title"]) for m in c["items"] if m["kind"] == "rss"]
    if not lv:
        return 0.0
    strong = max(lv)
    if strong >= 1.5:
        return strong
    return 0.8 if sum(1 for x in lv if x >= 0.8) >= 2 else 0.0

def choose_section(c):
    votes = Counter(m["section"] for m in c["items"] if m["section"] != "general")
    top_vote = votes.most_common(1)[0][0] if votes else None
    if top_vote in ("gaming", "sports"):
        return top_vote
    if top_vote == "scitech":
        top_vote = "tech"
    lvl = cluster_tech_level(c)
    if lvl > 0:
        return "tech"
    if top_vote == "tech":
        return "more"      # filed by a tech feed, but nothing in the headlines is about tech
    if top_vote:
        return top_vote
    toks = Counter()
    for m in c["items"]:
        toks.update(m["_tt"] + m["_st"])
    scores = {k: sum(toks[w] for w in v) for k, v in KW.items()}
    k, sc = max(scores.items(), key=lambda kv: kv[1])
    if sc >= 3:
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

def norm_name(x: str) -> str:
    x = re.sub(r"\(official\)", "", x.lower())
    x = re.sub(r"[^a-z0-9 ]", " ", x)
    x = re.sub(r"^the ", "", x.strip())
    return re.sub(r"\s+", " ", x).strip()

def parse_when(v: str) -> dt.datetime:
    return dt.datetime.fromisoformat(v.replace("Z", "+00:00"))

def apply_x(clusters, xdata, cutoff=None):
    """X posts only corroborate an existing cluster; they never create a story.
    Accepted: kind 'official' (an organisation's or agency's own account stating a
    checkable fact) and kind 'reporter' (a named journalist reporting on the record;
    set org to the reporter's employer so independence can be checked).
    Posts that use anonymous-source wording are rejected. Returns (used, rejected)."""
    used, rejected = 0, []
    if not xdata:
        return used, rejected
    for entry in xdata.get("posts", []):
        if entry.get("kind") not in ("official", "reporter") or not entry.get("url") or not entry.get("handle"):
            rejected.append((entry.get("url"), "not an official/reporter post"))
            continue
        created = parse_when(entry["created_at"])
        if cutoff and created < cutoff:
            continue  # stale corroboration file: ignore old posts
        text = entry.get("text", "")
        if ANON.search(text):
            rejected.append((entry["url"], "anonymous-source wording"))
            continue
        hits = [c for c in clusters if matches(entry, c)]
        if not hits:
            continue
        c = max(hits, key=lambda c: len(c["items"]))  # the main cluster for this event
        sid = re.search(r"/status/(\d+)", entry["url"])
        c["items"].append(dict(
            title=text[:280], link=entry["url"], summary=text,
            when=created, outlet=f"{entry.get('name', entry['handle'])} on X (@{entry['handle']})",
            org=entry.get("org") or entry["handle"], wire=None, lean=entry.get("lean", "na"),
            section="general", kind="x", xkind=entry["kind"], handle=entry["handle"], name=entry.get("name", entry["handle"]),
            post_id=sid.group(1) if sid else None, has_video=bool(entry.get("has_video")),
            official=entry["kind"] == "official", about_org=entry.get("amplifies_org"),
            anon=False, body_checked=True, _tt=[], _st=[], _v={}, _key=set()))
        used += 1
    return used, rejected

# ---------------------------------------------------------------- videos
OEMBED_CACHE: dict = {}
BAD_VIDEO_TITLE = re.compile(r"\b(best|ever|everything|ranked|top \d+|guide|how to|review|reaction|reacts?|reacting|my (take|thoughts|opinion)|opinion|rant|tier list|unboxing|hands[- ]on|podcast|commentary|vs\.?|live ?stream|livestream|compilation|prediction|explained by)\b", re.I)
OFFICIAL_CHANNELS = {"tesla", "spacex", "xai", "openai", "nvidia", "google", "google deepmind", "apple", "microsoft", "anthropic",
                     "meta", "nasa", "samsung", "waymo", "amd", "intel", "boston dynamics", "figure", "starlink", "neuralink"}

def youtube_oembed(vid: str):
    if vid in OEMBED_CACHE:
        return OEMBED_CACHE[vid]
    info = None
    try:
        r = requests.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"},
                         headers={"User-Agent": UA}, timeout=12)
        if r.status_code == 200:
            j = r.json()
            info = dict(id=vid, title=j.get("title", ""), channel=j.get("author_name", ""))
    except Exception:  # noqa: BLE001
        info = None
    OEMBED_CACHE[vid] = info
    return info

def channel_ok(channel: str, c, story_text: str) -> str | None:
    """A video qualifies only if its channel is one of the story's own sources
    (outlet or wire) or an official channel of an organisation the story names."""
    ch = norm_name(channel)
    if not ch:
        return None
    names = {norm_name(m["outlet"]) for m in c["items"] if m["kind"] == "rss"} | {norm_name(m["org"]) for m in c["items"] if m.get("wire")}
    for n in names:
        if n and len(n) >= 4 and (n in ch or ch in n):
            return "source"
    low = story_text.lower()
    for off in OFFICIAL_CHANNELS:
        if (ch == off or ch.startswith(off + " ")) and re.search(r"\b" + re.escape(off) + r"\b", low):
            return "official"
    return None

def story_tokens(c) -> set:
    t = set()
    for m in c["items"]:
        t |= set(m["_tt"]) | set(m["_st"])
    return t

def attach_videos(clusters, vdata):
    """One video per card at most, each video on one card only.
    YouTube: embedded by one of the story's own articles (or supplied in the input file), from a source
    outlet's channel or an official channel of an organisation the story names, whose title is mostly
    covered by that article's headline, summary and opening paragraphs, and not a review / reaction /
    commentary / listicle. Otherwise: an X post with video from the story's sources."""
    extra = []
    for v in (vdata or {}).get("videos", []):
        m = YT_ID.search(v.get("youtube", ""))
        if m:
            extra.append((m.group(1), v))
    best = {}
    for c in clusters:
        c["video"] = None
        story_text = " ".join(m["title"] + " " + m["summary"] for m in c["items"] if m["kind"] == "rss")
        cands = []
        for m in sorted((m for m in c["items"] if m["kind"] == "rss"), key=lambda m: m["when"]):
            ctx = set(tokens(m["title"] + " " + m["summary"] + " " + m.get("lede", "")[:1200]))
            cands += [(i, m["outlet"], ctx) for i in m.get("yt", [])]
        for vid, v in extra:
            if matches(v, c):
                cands.append((vid, v.get("outlet", "supplied"), set(tokens(story_text))))
        for vid, via, ctx in cands:
            info = youtube_oembed(vid)
            if not info or BAD_VIDEO_TITLE.search(info["title"]):
                continue
            role = channel_ok(info["channel"], c, story_text)
            vt = set(tokens(info["title"]))
            shared = vt & ctx
            ratio = len(shared) / max(1, len(vt))
            if role and len(shared) >= 3 and ratio >= 0.4:
                if vid not in best or ratio > best[vid][0]:
                    best[vid] = (ratio, c, info, via, role)
    for vid, (ratio, c, info, via, role) in best.items():
        cur = c.get("video")
        if not cur or ratio > cur["ratio"]:
            c["video"] = dict(kind="youtube", id=vid, title=info["title"], channel=info["channel"], via=via, channel_role=role, ratio=round(ratio, 2))
    for c in clusters:
        if c["video"]:
            continue
        for m in c["items"]:
            if m["kind"] == "x" and m.get("has_video") and m.get("post_id"):
                c["video"] = dict(kind="x", handle=m["handle"], name=m["name"], post_id=m["post_id"], text=m["title"], url=m["link"], when=m["when"])
                break
    return sum(1 for c in clusters if c["video"])

# ---------------------------------------------------------------- build
def outlet_groups(groups):
    return [g for g in groups if any(m["kind"] == "rss" and not m.get("official") for m in g)]

def source_ok(groups) -> bool:
    og = outlet_groups(groups)
    if not og:
        return False   # primary sources and X posts can corroborate but never carry a story alone
    if PRIMARY_COUNTS_AS_SOURCE:
        return len(groups) >= 2
    return len(og) >= 2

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
    x_used, x_rejected = apply_x(clusters, xdata, now - dt.timedelta(hours=args.hours))

    published, single, weak, curated_drops = [], [], [], []
    multi = []
    for c in clusters:
        if len(independent_groups(c)) >= 2:
            multi.append(c)
        else:
            single.append(c)
    assess_sourcing(multi)
    for c in multi:
        for m in c["items"]:
            m.setdefault("anon", False); m.setdefault("body_checked", m["kind"] == "x")
        # anonymous-sourced reports never count as a confirmation
        solid = [m for m in c["items"] if not m["anon"]]
        groups, link = agreeing_core(dict(items=solid)) if solid else ([], 0)
        solid = [m for g in groups for m in g]
        checked = any(m["body_checked"] for m in solid if m["kind"] == "rss")
        any_anon = any(m["anon"] for m in c["items"])
        if len(groups) < 2 and len(independent_groups(dict(items=[m for m in c["items"] if not m["anon"]]))) >= 2 and not any_anon:
            c["no_agreement"] = True
            single.append(c)
            continue
        if not source_ok(groups) or not checked:
            c["weak_reason"] = ("anonymous or rumour attribution: " + "; ".join(sorted({f'{m["outlet"]}: "{m["anon_phrase"]}"' for m in c["items"] if m["anon"]}))) if any_anon else (
                "only a primary source (official statement or X post) and no independent news outlet" if solid and not outlet_groups(groups) else "could not read any report to confirm on-the-record sourcing")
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
                    c["section"] = {"scitech": "tech"}.get(entry["section"], entry["section"])
                break
        if c.get("dropped_by_curation"):
            curated_drops.append(c)
            continue
        published.append(c)

    # merge pass: any two published clusters that are clearly the same story (safety net vs. doubles)
    published = dedupe(published, idf)
    now_ = now
    for c in published:
        age_h = (now_ - c["latest"]).total_seconds() / 3600
        c["base_score"] = c["n_indep"] * 1.0 + (1.5 if c["cross"] else 0) + max(0, 1 - age_h / 36)
        c["boost"] = tech_level(" ".join(m["title"] for m in c["items"] if m["kind"] == "rss")) if c["section"] == "tech" else 0.0
        c["score"] = c["base_score"] + c["boost"]
    attach_videos(published, xdata)

    published.sort(key=lambda c: -c["score"])
    # "Most interesting today": the most widely corroborated non-tech stories (tech has its own lead section)
    top = sorted((c for c in published if c["section"] != "tech"), key=lambda c: -c["base_score"])[:TOP_N]
    top_ids = {c["id"] for c in top}
    by_section = {k: [c for c in published if c["section"] == k and c["id"] not in top_ids] for k, _ in SECTIONS}

    x_sources = sum(1 for c in published for m in c["items"] if m["kind"] == "x")
    x_cards = sum(1 for c in published if any(m["kind"] == "x" for m in c["items"]))
    videos = [c["video"] for c in published if c.get("video")]
    stats = dict(
        generated_utc=now.isoformat(), edition=edition.isoformat(), items_considered=len(items),
        excluded_opinion_or_nonnews=dict(excluded), excluded_total=sum(excluded.values()),
        clusters=len(clusters), published=len(published), dropped_single_source=len(single),
        dropped_anonymous_or_weak=len(weak),
        dropped_by_curation=len(curated_drops),
        dropped_no_agreement=sum(1 for c in single if c.get("no_agreement")),
        x_posts_used=x_used, x_posts_rejected=x_rejected, x_sources_on_page=x_sources, cards_with_x=x_cards,
        videos_on_page=len(videos), videos_youtube=sum(1 for v in videos if v["kind"] == "youtube"), videos_x=sum(1 for v in videos if v["kind"] == "x"),
        top=len(top),
        sections={k: len(v) for k, v in by_section.items()},
        sections_including_front={k: len([c for c in published if c["section"] == k]) for k, _ in SECTIONS},
        cross_spectrum=sum(1 for c in published if c["cross"]),
        feeds_failed=[f for f in feed_status if f["error"]],
        feeds_ok=sum(1 for f in feed_status if not f["error"]), feeds_total=len(feed_status),
    )
    out = Path(args.out)
    render(out, edition, local_now, top, by_section, stats, feed_status)
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data" / "last_run.json").write_text(json.dumps(dict(
        stats=stats,
        published=[serial(c) for c in published],
        dropped_anonymous_or_weak=[dict(reason=c["weak_reason"], headline=c["items"][0]["title"], sources=[(m["outlet"], m["link"]) for m in c["items"]]) for c in weak],
        dropped_single_source=[dict(outlet=c["items"][0]["outlet"], title=c["items"][0]["title"], link=c["items"][0]["link"]) for c in single],
    ), indent=1, default=str))
    # Targets for the daily X pass: every tech-flavoured cluster (published or not) with its URLs.
    cand = [(c, "published") for c in published if c["section"] == "tech"] + \
           [(c, "single_source" if not c.get("no_agreement") else "no_agreement") for c in single if cluster_tech_level(c) > 0] + \
           [(c, "weak_sourcing") for c in weak if cluster_tech_level(c) > 0]
    targets = []
    for c, status in cand:
        rss = [m for m in c["items"] if m["kind"] == "rss"]
        if not rss:
            continue
        keyc = Counter(w for m in rss for w in set(m["_tt"]) if idf.get(w, 0) > 2.5)
        targets.append(dict(
            status=status, headline=c.get("headline") or pick_headline(c), tech_level=cluster_tech_level(c),
            keywords=[w for w, _ in keyc.most_common(6)],
            match_urls=[m["link"].split("?")[0] for m in rss[:3]],
            outlets=sorted({m["outlet"] for m in rss}), has_x=any(m["kind"] == "x" for m in c["items"])))
    targets.sort(key=lambda t: (-t["tech_level"], t["status"] != "published"))
    (ROOT / "data" / "x_targets.json").write_text(json.dumps(dict(
        generated_utc=now.isoformat(),
        _doc="Tech clusters found in today's RSS. The daily X pass looks for official/on-the-record X posts about these and writes data/x_corroboration.json.",
        targets=targets[:60]), indent=1))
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
    v = c.get("video")
    return dict(id=c["id"], headline=c["headline"], summary=c["summary"], section=c["section"], independent_sources=c["n_indep"], agreement=c.get("agreement"),
                cross_spectrum=c["cross"], tech_boost=c.get("boost", 0),
                video=({k: (x.isoformat() if hasattr(x, "isoformat") else x) for k, x in v.items()} if v else None),
                sources=[dict(outlet=m["outlet"], org=m["org"], lean=m["lean"], title=m["title"], link=m["link"], when=m["when"].isoformat(), kind=m["kind"],
                              official=bool(m.get("official")), xkind=m.get("xkind")) for m in c["items"]])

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

def video_block(c) -> str:
    v = c.get("video")
    if not v:
        return ""
    if v["kind"] == "youtube":
        role = "from the outlet" if v["channel_role"] == "source" else "from an official channel"
        return (f'<figure class="video"><div class="frame"><iframe loading="lazy" src="https://www.youtube-nocookie.com/embed/{E(v["id"])}" '
                f'title="{E(v["title"])}" referrerpolicy="strict-origin-when-cross-origin" '
                f'allow="accelerometer; encrypted-media; gyroscope; picture-in-picture; fullscreen" allowfullscreen></iframe></div>'
                f'<figcaption>Video {role}: {E(v["title"])}, {E(v["channel"])}. '
                f'<a href="https://www.youtube.com/watch?v={E(v["id"])}" rel="noopener" target="_blank">Watch on YouTube</a></figcaption></figure>')
    tw = f'https://twitter.com/{E(v["handle"])}/status/{E(v["post_id"])}'
    return (f'<figure class="video xvideo"><blockquote class="twitter-tweet" data-dnt="true" data-conversation="none">'
            f'<p lang="en" dir="ltr">{E(v["text"][:280])}</p>&mdash; {E(v["name"])} (@{E(v["handle"])}) <a href="{tw}">{fmt_short(v["when"], v["when"].astimezone(TZ).date())}</a></blockquote>'
            f'<figcaption>Video in an X post by <a href="{E(v["url"])}" rel="noopener" target="_blank">@{E(v["handle"])}</a>. '
            f'Loads from X when it scrolls into view; the link works without it.</figcaption></figure>')

def card(c, edition, rank=None):
    seen, srcs = set(), []
    for m in sorted(c["items"], key=lambda m: (m["kind"] == "x", m["when"])):
        if m["link"] in seen:
            continue
        seen.add(m["link"])
        srcs.append(m)
    def li_for(m):
        if m["kind"] == "x":
            tag = "official account" if m.get("xkind") == "official" else "named reporter"
            vid = " · includes video" if m.get("has_video") else ""
            return (f'<li class="x"><a href="{E(m["link"])}" rel="noopener" target="_blank"><span class="xbadge">X</span> @{E(m["handle"])}</a>'
                    f'<span class="orig">{E(m["name"])} ({tag}{vid}): {E(m["title"][:200])}</span>'
                    f'<time datetime="{m["when"].isoformat()}">{fmt_short(m["when"], edition)}</time></li>')
        badge = '<span class="tag">Official statement</span>' if m.get("official") else ""
        return (f'<li><a href="{E(m["link"])}" rel="noopener" target="_blank">{E(m["outlet"])}</a>{badge}'
                f'<span class="orig">{E(m["title"])}</span>'
                + (f'<span class="via">Wire copy: {E(m["wire"])}</span>' if m.get("wire") else "") +
                f'<time datetime="{m["when"].isoformat()}">{fmt_short(m["when"], edition)}</time></li>')
    li = "".join(li_for(m) for m in srcs)
    xs = [m for m in srcs if m["kind"] == "x"]
    xrow = ""
    if xs:
        xrow = ('<p class="xrow">On X: ' + ", ".join(
            f'<a href="{E(m["link"])}" rel="noopener" target="_blank">@{E(m["handle"])}</a>' for m in xs) + "</p>")
    summ = f'<p class="dek">{E(c["summary"])}</p>' if c.get("summary") else ""
    label = SECTION_NAMES.get(c["section"], "")
    kicker = f'<p class="kicker">{E(label)}</p>' if rank else ""
    n = c["n_indep"]
    return (f'<article class="story{" has-video" if c.get("video") else ""}" id="s-{c["id"]}">{kicker}<h3>{E(c["headline"])}</h3>{summ}'
            f'{video_block(c)}{xrow}'
            f'<details><summary>{n} independent sources <span class="muted">({len(srcs)} reports)</span></summary>'
            f'<ul class="sources">{li}</ul></details></article>')

def grid(cs, edition, cap, rank=False, cls="grid"):
    vis, rest = cs[:cap], cs[cap:]
    h = f'<div class="{cls}">' + "".join(card(c, edition, rank=rank) for c in vis) + "</div>"
    if rest:
        h += (f'<details class="more"><summary>Show {len(rest)} more</summary><div class="{cls}">'
              + "".join(card(c, edition, rank=rank) for c in rest) + "</div></details>")
    return h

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
<footer class="wrap foot"><p>Headlines summarize what the linked sources reported. Every story links to its sources. No ads and no analytics. An embedded video (YouTube, in privacy-enhanced mode, or X) loads from that service only when it scrolls into view.</p></footer>
<script>
(function () {{
  var posts = document.querySelectorAll('.twitter-tweet');
  if (!posts.length) return;
  var loaded = false;
  function load() {{
    if (loaded) return; loaded = true;
    var s = document.createElement('script'); s.src = 'https://platform.twitter.com/widgets.js'; s.async = true; s.charset = 'utf-8';
    document.body.appendChild(s);
  }}
  if ('IntersectionObserver' in window) {{
    var io = new IntersectionObserver(function (es) {{ es.forEach(function (e) {{ if (e.isIntersecting) {{ load(); io.disconnect(); }} }}); }}, {{ rootMargin: '300px' }});
    posts.forEach(function (p) {{ io.observe(p); }});
  }} else {{ load(); }}
}})();
</script>
</body>
</html>
"""

def edition_body(edition, local_now, top, by_section, stats, archive=False):
    order = [("top", "Most interesting today")] + [(k, n) for k, n in SECTIONS]
    order.insert(0, order.pop(1))  # tech first, then "Most interesting today"
    nav = "".join(f'<a href="#{k}">{E(n)}</a>' for k, n in order)
    xs, vs = stats["x_sources_on_page"], stats["videos_on_page"]
    extras = (f" · {xs} X post{'s' if xs != 1 else ''}" if xs else "") + (f" · {vs} video{'s' if vs != 1 else ''}" if vs else "")
    parts = [f'<div class="dateline"><h1>{fmt_date(edition)}</h1>'
             f'<p class="updated">Updated <time datetime="{local_now.isoformat()}">{fmt_time(local_now)}</time> · '
             f'{stats["published"]} stories, each reported by at least two independent sources{extras}</p>'
             f'<nav class="sections" aria-label="Sections">{nav}</nav></div>']
    def sec(k, name, cs, cls="grid", rank=False):
        if not cs:
            return (f'<section id="{k}" aria-labelledby="{k}-h"><h2 id="{k}-h">{E(name)}</h2>'
                    f'<p class="note">No {E(name.lower())} story in this edition was reported by two independent sources with on-the-record sourcing.</p></section>')
        return (f'<section id="{k}" class="{"lead-tech" if k == "tech" else ""}" aria-labelledby="{k}-h"><h2 id="{k}-h">{E(name)}</h2>'
                + grid(cs, edition, SECTION_CAP.get(k, 6), rank=rank, cls=cls) + "</section>")
    parts.append(sec("tech", SECTION_NAMES["tech"], by_section.get("tech") or [], cls="grid lead"))
    parts.append(sec("top", "Most interesting today", top, cls="grid", rank=True))
    for k, name in SECTIONS:
        if k == "tech":
            continue
        parts.append(sec(k, name, by_section.get(k) or []))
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
<li><strong>Tesla, AI and tech lead.</strong> Tesla, SpaceX, xAI, AI, chips, robotics and EV stories are ranked up and get their own lead section, using tech outlets such as The Verge, TechCrunch, Ars Technica, Wired, Engadget, Electrek, Teslarati, InsideEVs, CNBC, Bloomberg and MIT Technology Review. Outlets with the same owner (for example TechCrunch and Engadget, or Electrek and 9to5Mac) count as one source.</li>
<li><strong>X posts.</strong> An X post is shown, with its handle and a link, only when it comes from an organisation's official account or a named reporter stating a checkable fact, and only on a story that already has an independent news report. An X post never creates a story, and opinion, rumour and anonymous-source posts are ignored. A company's own statement (an official newsroom feed or official X account) counts as one source and still needs at least one independent news outlet next to it. X posts are added by a separate daily step, not by the automatic build, so the page may show none.</li>
<li><strong>Videos.</strong> A video appears only when the story's own source embeds it or posts it: a YouTube video from one of the story's outlets or an official channel, or an X post with video from a source above. Review, reaction and commentary videos are excluded.</li>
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
