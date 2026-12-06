"""Feed configuration.

Each feed: outlet (display name), org (ownership group, used to decide whether two
sources are independent), lean (approximate, from public media-bias ratings such
as AllSides / Ad Fontes; used ONLY internally to prefer cross-spectrum agreement,
never shown as a badge), section (default section for items from this feed;
"general" means classify per story), url.

lean values: left, lean-left, center, lean-right, right, na (not applicable:
specialist / trade / official sources such as gaming press, science wires, NASA).
"""

FEEDS = [
    # ---------------- World / general news ----------------
    dict(outlet="BBC News", org="BBC", lean="center", section="world", url="https://feeds.bbci.co.uk/news/world/rss.xml"),
    dict(outlet="BBC News", org="BBC", lean="center", section="general", url="https://feeds.bbci.co.uk/news/rss.xml"),
    dict(outlet="BBC News", org="BBC", lean="center", section="more", url="https://feeds.bbci.co.uk/news/business/rss.xml"),
    dict(outlet="NPR", org="NPR", lean="lean-left", section="world", url="https://feeds.npr.org/1004/rss.xml"),
    dict(outlet="NPR", org="NPR", lean="lean-left", section="more", url="https://feeds.npr.org/1006/rss.xml"),
    dict(outlet="CBC News", org="CBC", lean="lean-left", section="world", url="https://www.cbc.ca/webfeed/rss/rss-world"),
    dict(outlet="The Guardian", org="Guardian Media Group", lean="left", section="world", url="https://www.theguardian.com/world/rss"),
    dict(outlet="The Independent", org="Independent", lean="lean-left", section="world", url="https://www.independent.co.uk/news/world/rss"),
    dict(outlet="The New York Times", org="New York Times", lean="lean-left", section="world", url="https://rss.nytimes.com/services/xml/rss/nyt/World.xml"),
    dict(outlet="The Washington Post", org="Washington Post", lean="lean-left", section="world", url="https://feeds.washingtonpost.com/rss/world"),
    dict(outlet="Los Angeles Times", org="Los Angeles Times", lean="lean-left", section="world", url="https://www.latimes.com/world-nation/rss2.0.xml"),
    dict(outlet="NBC News", org="Comcast", lean="lean-left", section="general", url="https://www.nbcnews.com/rss"),
    dict(outlet="CBS News", org="Paramount", lean="lean-left", section="world", url="https://www.cbsnews.com/latest/rss/world"),
    dict(outlet="CBS News", org="Paramount", lean="lean-left", section="general", url="https://www.cbsnews.com/latest/rss/main"),
    dict(outlet="ABC News", org="Disney", lean="lean-left", section="world", url="https://abcnews.go.com/abcnews/internationalheadlines"),
    dict(outlet="ABC News", org="Disney", lean="lean-left", section="general", url="https://abcnews.go.com/abcnews/topstories"),
    dict(outlet="PBS News", org="PBS", lean="lean-left", section="general", url="https://www.pbs.org/newshour/feeds/rss/headlines"),
    dict(outlet="Al Jazeera", org="Al Jazeera", lean="lean-left", section="world", url="https://www.aljazeera.com/xml/rss/all.xml"),
    dict(outlet="Axios", org="Cox Enterprises", lean="lean-left", section="general", url="https://api.axios.com/feed/"),
    dict(outlet="The Hill", org="Nexstar", lean="center", section="general", url="https://thehill.com/news/feed/"),
    dict(outlet="France 24", org="France Medias Monde", lean="center", section="world", url="https://www.france24.com/en/rss"),
    dict(outlet="DW", org="Deutsche Welle", lean="center", section="world", url="https://rss.dw.com/rdf/rss-en-world"),
    dict(outlet="Sky News", org="Comcast", lean="center", section="world", url="https://feeds.skynews.com/feeds/rss/world.xml"),
    dict(outlet="Euronews", org="Euronews", lean="center", section="world", url="https://www.euronews.com/rss"),
    dict(outlet="RTÉ News", org="RTE", lean="center", section="world", url="https://www.rte.ie/feeds/rss/?index=/news/world/"),
    dict(outlet="The Straits Times", org="SPH Media", lean="center", section="world", url="https://www.straitstimes.com/news/world/rss.xml"),
    dict(outlet="The Globe and Mail", org="Globe and Mail", lean="center", section="world", url="https://www.theglobeandmail.com/arc/outboundfeeds/rss/category/world/"),
    dict(outlet="Global News", org="Corus", lean="center", section="general", url="https://globalnews.ca/feed/"),
    dict(outlet="Fox News", org="Murdoch family (Fox Corp / News Corp)", lean="right", section="world", url="https://moxie.foxnews.com/google-publisher/world.xml"),
    dict(outlet="Fox News", org="Murdoch family (Fox Corp / News Corp)", lean="right", section="general", url="https://moxie.foxnews.com/google-publisher/latest.xml"),
    dict(outlet="New York Post", org="Murdoch family (Fox Corp / News Corp)", lean="lean-right", section="general", url="https://nypost.com/news/feed/"),
    dict(outlet="Washington Examiner", org="Clarity Media", lean="right", section="general", url="https://www.washingtonexaminer.com/feed/"),
    dict(outlet="The Daily Caller", org="Daily Caller", lean="right", section="general", url="https://dailycaller.com/feed/"),
    dict(outlet="Daily Mail", org="DMGT", lean="right", section="world", url="https://www.dailymail.co.uk/news/worldnews/index.rss"),
    dict(outlet="The Daily Wire", org="Daily Wire", lean="right", section="general", url="https://www.dailywire.com/feeds/rss.xml"),

    # ---------------- Science and tech ----------------
    dict(outlet="BBC News", org="BBC", lean="center", section="science", url="https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"),
    dict(outlet="BBC News", org="BBC", lean="center", section="tech", url="https://feeds.bbci.co.uk/news/technology/rss.xml"),
    dict(outlet="NPR", org="NPR", lean="lean-left", section="science", url="https://feeds.npr.org/1007/rss.xml"),
    dict(outlet="NPR", org="NPR", lean="lean-left", section="tech", url="https://feeds.npr.org/1019/rss.xml"),
    dict(outlet="The Guardian", org="Guardian Media Group", lean="left", section="science", url="https://www.theguardian.com/science/rss"),
    dict(outlet="The New York Times", org="New York Times", lean="lean-left", section="science", url="https://rss.nytimes.com/services/xml/rss/nyt/Science.xml"),
    dict(outlet="The New York Times", org="New York Times", lean="lean-left", section="tech", url="https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml"),
    dict(outlet="CBS News", org="Paramount", lean="lean-left", section="science", url="https://www.cbsnews.com/latest/rss/science"),
    dict(outlet="CBS News", org="Paramount", lean="lean-left", section="tech", url="https://www.cbsnews.com/latest/rss/technology"),
    dict(outlet="ABC News", org="Disney", lean="lean-left", section="tech", url="https://abcnews.go.com/abcnews/technologyheadlines"),
    dict(outlet="The Independent", org="Independent", lean="lean-left", section="science", url="https://www.independent.co.uk/news/science/rss"),
    dict(outlet="The Independent", org="Independent", lean="lean-left", section="tech", url="https://www.independent.co.uk/tech/rss"),
    dict(outlet="Ars Technica", org="Conde Nast", lean="lean-left", section="tech", url="https://feeds.arstechnica.com/arstechnica/index"),
    dict(outlet="Wired", org="Conde Nast", lean="lean-left", section="tech", url="https://www.wired.com/feed/rss"),
    dict(outlet="TechCrunch", org="Yahoo", lean="center", section="tech", url="https://techcrunch.com/feed/"),
    dict(outlet="The Register", org="Situation Publishing", lean="center", section="tech", url="https://www.theregister.com/headlines.atom"),
    dict(outlet="ScienceDaily", org="ScienceDaily", lean="na", section="science", url="https://www.sciencedaily.com/rss/top/science.xml"),
    dict(outlet="Phys.org", org="Science X", lean="na", section="science", url="https://phys.org/rss-feed/breaking/"),
    dict(outlet="NASA", org="NASA", lean="na", section="science", url="https://www.nasa.gov/news-release/feed/"),
    dict(outlet="Fox News", org="Murdoch family (Fox Corp / News Corp)", lean="right", section="tech", url="https://moxie.foxnews.com/google-publisher/tech.xml"),
    dict(outlet="Fox News", org="Murdoch family (Fox Corp / News Corp)", lean="right", section="science", url="https://moxie.foxnews.com/google-publisher/science.xml"),
    dict(outlet="New York Post", org="Murdoch family (Fox Corp / News Corp)", lean="lean-right", section="tech", url="https://nypost.com/tech/feed/"),

    # ---------------- Tesla, AI and tech (added Dec 2026) ----------------
    # Owner groups matter for the two-independent-sources rule:
    #   Yahoo = TechCrunch + Engadget; Condé Nast = Ars Technica + Wired;
    #   Seg Media = Electrek + 9to5Mac + 9to5Google; Comcast = CNBC + NBC + Sky.
    dict(outlet="The Verge", org="Vox Media", lean="lean-left", section="tech", url="https://www.theverge.com/rss/tech/index.xml"),
    dict(outlet="TechCrunch", org="Yahoo", lean="center", section="tech", url="https://techcrunch.com/category/artificial-intelligence/feed/"),
    dict(outlet="Engadget", org="Yahoo", lean="center", section="tech", url="https://www.engadget.com/rss.xml"),
    dict(outlet="Ars Technica", org="Conde Nast", lean="lean-left", section="tech", url="https://feeds.arstechnica.com/arstechnica/technology-lab"),
    dict(outlet="Electrek", org="Seg Media (Electrek, 9to5)", lean="na", section="tech", url="https://electrek.co/feed/"),
    dict(outlet="9to5Mac", org="Seg Media (Electrek, 9to5)", lean="na", section="tech", url="https://9to5mac.com/feed/"),
    dict(outlet="9to5Google", org="Seg Media (Electrek, 9to5)", lean="na", section="tech", url="https://9to5google.com/feed/"),
    dict(outlet="Teslarati", org="Teslarati", lean="na", section="tech", url="https://www.teslarati.com/feed/"),
    dict(outlet="InsideEVs", org="Motorsport Network", lean="na", section="tech", url="https://insideevs.com/rss/news/all/"),
    dict(outlet="CNBC", org="Comcast", lean="center", section="tech", url="https://www.cnbc.com/id/19854910/device/rss/rss.html"),
    dict(outlet="CNBC", org="Comcast", lean="center", section="tech", url="https://www.cnbc.com/id/100727362/device/rss/rss.html"),
    dict(outlet="Bloomberg", org="Bloomberg", lean="center", section="tech", url="https://feeds.bloomberg.com/technology/news.rss"),
    dict(outlet="MIT Technology Review", org="MIT Technology Review", lean="center", section="tech", url="https://www.technologyreview.com/feed/"),
    dict(outlet="Gizmodo", org="Keleops", lean="lean-left", section="tech", url="https://gizmodo.com/rss"),
    dict(outlet="CNET", org="Red Ventures", lean="center", section="tech", url="https://www.cnet.com/rss/news/"),
    dict(outlet="ZDNET", org="Ziff Davis", lean="center", section="tech", url="https://www.zdnet.com/news/rss.xml"),
    dict(outlet="The Next Web", org="TNW", lean="center", section="tech", url="https://thenextweb.com/feed"),
    dict(outlet="MacRumors", org="Eternal", lean="na", section="tech", url="https://www.macrumors.com/macrumors.xml"),
    dict(outlet="The Information", org="The Information", lean="center", section="tech", url="https://www.theinformation.com/feed"),
    # Official company newsrooms: primary sources (an organisation's own statement).
    # They count as ONE source, and a story still needs at least one independent news outlet.
    dict(outlet="OpenAI (official)", org="OpenAI", lean="na", section="tech", official=True, url="https://openai.com/news/rss.xml"),
    dict(outlet="NVIDIA (official)", org="NVIDIA", lean="na", section="tech", official=True, url="https://blogs.nvidia.com/feed/"),
    dict(outlet="Apple Newsroom (official)", org="Apple", lean="na", section="tech", official=True, url="https://www.apple.com/newsroom/rss-feed.rss"),
    dict(outlet="Google (official)", org="Google", lean="na", section="tech", official=True, url="https://blog.google/rss/"),
    dict(outlet="Microsoft (official)", org="Microsoft", lean="na", section="tech", official=True, url="https://news.microsoft.com/source/feed/"),
    dict(outlet="Meta (official)", org="Meta", lean="na", section="tech", official=True, url="https://about.fb.com/news/feed/"),

    # ---------------- Health and wellness ----------------
    dict(outlet="BBC News", org="BBC", lean="center", section="health", url="https://feeds.bbci.co.uk/news/health/rss.xml"),
    dict(outlet="NPR", org="NPR", lean="lean-left", section="health", url="https://feeds.npr.org/1128/rss.xml"),
    dict(outlet="The New York Times", org="New York Times", lean="lean-left", section="health", url="https://rss.nytimes.com/services/xml/rss/nyt/Health.xml"),
    dict(outlet="CBS News", org="Paramount", lean="lean-left", section="health", url="https://www.cbsnews.com/latest/rss/health"),
    dict(outlet="ABC News", org="Disney", lean="lean-left", section="health", url="https://abcnews.go.com/abcnews/healthheadlines"),
    dict(outlet="CBC News", org="CBC", lean="lean-left", section="health", url="https://www.cbc.ca/webfeed/rss/rss-health"),
    dict(outlet="The Independent", org="Independent", lean="lean-left", section="health", url="https://www.independent.co.uk/news/health/rss"),
    dict(outlet="Global News", org="Corus", lean="center", section="health", url="https://globalnews.ca/health/feed/"),
    dict(outlet="STAT", org="Boston Globe Media", lean="center", section="health", url="https://www.statnews.com/feed/"),
    dict(outlet="ScienceDaily", org="ScienceDaily", lean="na", section="health", url="https://www.sciencedaily.com/rss/top/health.xml"),
    dict(outlet="New Scientist", org="New Scientist", lean="na", section="health", url="https://www.newscientist.com/subject/health/feed/"),
    dict(outlet="Fox News", org="Murdoch family (Fox Corp / News Corp)", lean="right", section="health", url="https://moxie.foxnews.com/google-publisher/health.xml"),
    dict(outlet="New York Post", org="Murdoch family (Fox Corp / News Corp)", lean="lean-right", section="health", url="https://nypost.com/health/feed/"),

    # ---------------- Gaming (news feeds only; reviews filtered) ----------------
    dict(outlet="Video Games Chronicle", org="VGC", lean="na", section="gaming", url="https://www.videogameschronicle.com/category/news/feed/"),
    dict(outlet="GamesIndustry.biz", org="IGN Entertainment", lean="na", section="gaming", url="https://www.gamesindustry.biz/feed/news"),
    dict(outlet="Eurogamer", org="IGN Entertainment", lean="na", section="gaming", url="https://www.eurogamer.net/feed/news"),
    dict(outlet="Rock Paper Shotgun", org="IGN Entertainment", lean="na", section="gaming", url="https://www.rockpapershotgun.com/feed/news"),
    dict(outlet="IGN", org="IGN Entertainment", lean="na", section="gaming", url="https://www.ign.com/rss/articles/feed?tags=news"),
    dict(outlet="GameSpot", org="Fandom", lean="na", section="gaming", url="https://www.gamespot.com/feeds/game-news/"),
    dict(outlet="PC Gamer", org="Future", lean="na", section="gaming", url="https://www.pcgamer.com/rss/"),
    dict(outlet="Gematsu", org="Gematsu", lean="na", section="gaming", url="https://www.gematsu.com/feed"),
    dict(outlet="Polygon", org="Valnet", lean="na", section="gaming", url="https://www.polygon.com/rss/news/index.xml"),
    dict(outlet="TheGamer", org="Valnet", lean="na", section="gaming", url="https://www.thegamer.com/feed/category/game-news/"),
    dict(outlet="Kotaku", org="Keleops", lean="na", section="gaming", url="https://kotaku.com/rss"),
    dict(outlet="Nintendo Life", org="Hookshot Media", lean="na", section="gaming", url="https://www.nintendolife.com/feeds/news"),
    dict(outlet="Push Square", org="Hookshot Media", lean="na", section="gaming", url="https://www.pushsquare.com/feeds/news"),
    dict(outlet="Pure Xbox", org="Hookshot Media", lean="na", section="gaming", url="https://www.purexbox.com/feeds/news"),
    dict(outlet="Dexerto", org="Dexerto", lean="na", section="gaming", url="https://www.dexerto.com/gaming/feed/"),

    # ---------------- Sports ----------------
    dict(outlet="BBC Sport", org="BBC", lean="center", section="sports", url="https://feeds.bbci.co.uk/sport/rss.xml"),
    dict(outlet="ESPN", org="Disney", lean="lean-left", section="sports", url="https://www.espn.com/espn/rss/news"),
    dict(outlet="ABC News", org="Disney", lean="lean-left", section="sports", url="https://abcnews.go.com/abcnews/sportsheadlines"),
    dict(outlet="CBS Sports", org="Paramount", lean="lean-left", section="sports", url="https://www.cbssports.com/rss/headlines/"),
    dict(outlet="The Independent", org="Independent", lean="lean-left", section="sports", url="https://www.independent.co.uk/sport/rss"),
    dict(outlet="Global News", org="Corus", lean="center", section="sports", url="https://globalnews.ca/sports/feed/"),
    dict(outlet="Sportsnet", org="Rogers", lean="center", section="sports", url="https://www.sportsnet.ca/feed/"),
    dict(outlet="Fox News", org="Murdoch family (Fox Corp / News Corp)", lean="right", section="sports", url="https://moxie.foxnews.com/google-publisher/sports.xml"),
    dict(outlet="New York Post", org="Murdoch family (Fox Corp / News Corp)", lean="lean-right", section="sports", url="https://nypost.com/sports/feed/"),
]

# Wire services: if an item's byline/credit names one of these, the item is
# treated as that wire's report (so two outlets running the same AP copy count
# as ONE source, not two).
WIRES = {
    "Associated Press": ["associated press", "(ap)", " ap ", "by ap", "ap staff"],
    "Reuters": ["reuters"],
    "AFP": ["agence france-presse", "afp"],
    "The Canadian Press": ["canadian press"],
    "PA Media": ["pa media", "press association"],
}
