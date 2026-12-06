"""SNEWS headline pipeline (v2: more topics, ranked by coverage).

Setup:   pip install feedparser anthropic
         set ANTHROPIC_API_KEY first (see earlier instructions)
Run:     py snews_fetch.py
Output:  headlines.json, next to snews.html

How ranking works: for each topic the model groups candidate articles that are
about the same event. The number of articles in a group is that story's score.
Stories covered by fewer than MIN_ARTICLES articles are dropped, so a quiet
topic shows fewer than 3 stories (or none). Everything is then sorted by score,
biggest stories first.
"""
import json
from datetime import datetime, timedelta
from urllib.parse import urlparse
import feedparser
import anthropic

BBC = "https://feeds.bbci.co.uk/news"
G = "https://www.theguardian.com"
NYT = "https://rss.nytimes.com/services/xml/rss/nyt"

# Order matters: specific topics come first so a story is filed under the
# most specific topic it fits (an EU story won't also appear under World).
CATEGORIES = {
    "eu":      ("🇪🇺", [f"{BBC}/world/europe/rss.xml", f"{G}/world/europe-news/rss",
                        "https://www.euronews.com/rss?format=mrss"]),
    "uk":      ("🇬🇧", [f"{BBC}/uk/rss.xml", f"{G}/uk-news/rss"]),
    "us":      ("🇺🇸", [f"{BBC}/world/us_and_canada/rss.xml", f"{G}/us-news/rss", f"{NYT}/US.xml"]),
    "gaming":  ("🎮", ["https://www.eurogamer.net/feed", "https://www.pcgamer.com/rss/", f"{G}/games/rss"]),
    "celeb":   ("💅", ["https://www.tmz.com/rss.xml", "https://pagesix.com/feed/",
                        "https://www.dailymail.co.uk/tvshowbiz/index.rss", "https://www.thesun.co.uk/tvandshowbiz/feed/"]),
    "music":   ("🎵", ["https://www.nme.com/feed", f"{G}/music/rss", f"{BBC}/entertainment_and_arts/rss.xml"]),
    "tv":      ("📺", [f"{G}/tv-and-radio/rss", "https://deadline.com/feed/", f"{BBC}/entertainment_and_arts/rss.xml"]),
    "ent":     ("🎬", [f"{BBC}/entertainment_and_arts/rss.xml", f"{G}/culture/rss", "https://variety.com/feed/"]),
    "edu":     ("🎓", [f"{BBC}/education/rss.xml", f"{G}/education/rss"]),
    "health":  ("🩺", [f"{BBC}/health/rss.xml", f"{G}/society/health/rss"]),
    "climate": ("🌱", [f"{G}/environment/climate-crisis/rss", f"{BBC}/science_and_environment/rss.xml"]),
    "sci":     ("🔬", [f"{G}/science/rss", f"{NYT}/Science.xml", f"{BBC}/science_and_environment/rss.xml"]),
    "tech":    ("💻", [f"{BBC}/technology/rss.xml", f"{G}/technology/rss", "https://www.theverge.com/rss/index.xml"]),
    "biz":     ("📈", [f"{BBC}/business/rss.xml", f"{G}/uk/business/rss", f"{NYT}/Business.xml"]),
    "sport":   ("⚽", [f"{BBC.replace('/news','')}/sport/rss.xml", f"{G}/uk/sport/rss"]),
    "world":   ("🌍", [f"{BBC}/world/rss.xml", f"{G}/world/rss", f"{NYT}/World.xml"]),
}
MAX_PER_CATEGORY = 3   # upper limit; fewer if the news doesn't justify it
MIN_ARTICLES = 2       # a story needs at least this many articles to count
PER_FEED = 12          # recent articles read from each feed

NAMES = {"bbci.co.uk": "BBC", "theguardian.com": "The Guardian", "nytimes.com": "NYT",
         "euronews.com": "Euronews", "variety.com": "Variety", "theverge.com": "The Verge", "tmz.com": "TMZ", "pagesix.com": "Page Six",
         "dailymail.co.uk": "Daily Mail", "thesun.co.uk": "The Sun", "nme.com": "NME", "deadline.com": "Deadline",
         "eurogamer.net": "Eurogamer", "pcgamer.com": "PC Gamer"}

def source_name(url):
    host = urlparse(url).netloc.replace("www.", "").replace("feeds.", "").replace("rss.", "")
    return NAMES.get(host, host)

client = anthropic.Anthropic()

# Load history first, so stories already published on earlier days can be recognised.
KEEP_DAYS = 7
now = datetime.now()
today = now.strftime("%Y-%m-%d")
days = []
try:
    with open("headlines.json", encoding="utf-8") as f:
        old = json.load(f)
    if "days" in old:
        days = old["days"]
    elif old.get("headlines"):   # file from an earlier version
        days = [{"date": old.get("updated", today)[:10], "headlines": old["headlines"]}]
except (FileNotFoundError, json.JSONDecodeError):
    pass
# Today's own earlier runs are excluded, because today's list is rebuilt on each run.
earlier = [h for d in days if d["date"] != today for h in d["headlines"]]

PROMPT = """You write a plain-language headline digest.
Below are recent articles for the topic "{topic}", numbered. Several may cover the same event.
Only include stories that genuinely belong to "{topic}"; skip anything that fits another topic better.
1. Group articles that are about the same event or story.
2. Keep only groups with {min_a} or more articles.
3. Compare each group with the headlines already published on earlier days (listed below as R0, R1...).
   - "seen": the R-number of an earlier headline about the same story, or null if it is a new story.
   - "dev": true only if there is a significant new development since that earlier headline
     (a decision, result, outcome, major escalation or major new fact). False if it is just
     ongoing coverage with nothing new.
   Leave out any group where seen is not null and dev is false.
   Also leave out any group about the same story as one under "Already chosen today", with no exceptions.
4. From what is left, return at most {n} of the biggest groups (fewer, or [], if fewer qualify).
5. For each group write ONE headline: under 12 words, states what happened,
   no adjectives, no opinion, no speculation, no clickbait. If dev is true, the headline
   must state the new development rather than repeat the earlier headline.
Return only JSON, no other text:
[{{"t": "headline", "i": [article numbers in the group], "seen": null, "dev": false}}]

Earlier headlines:
{earlier}

Already chosen today (other topics):
{today}

Articles:
{stories}"""

results = []
used_links = set()
ok_cats = 0
for cat, (emoji, urls) in CATEGORIES.items():
    stories = []
    for url in urls:
        feed = feedparser.parse(url)
        for e in feed.entries[:PER_FEED]:
            if e.link in used_links:
                continue
            stories.append({"title": e.title, "summary": e.get("summary", "")[:200],
                            "link": e.link, "source": source_name(url)})
    if not stories:
        print("No articles for", cat)
        continue
    prev = list(dict.fromkeys(h["t"] for h in earlier if h["c"] == cat))[-30:]
    prev_listing = "\n".join(f"R{i}: {t}" for i, t in enumerate(prev)) or "(none)"
    today_listing = "\n".join(f"- {r['t']}" for r in results) or "(none)"
    listing = "\n".join(f"{i}: {s['title']} - {s['summary']}" for i, s in enumerate(stories))
    msg = client.messages.create(
        model="claude-haiku-5-5", max_tokens=4000,
        messages=[{"role": "user", "content": PROMPT.format(
            topic=cat, min_a=MIN_ARTICLES, n=MAX_PER_CATEGORY, earlier=prev_listing, today=today_listing, stories=listing)}],
    )
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        picks = json.loads(text)
    except json.JSONDecodeError:
        print("Skipped", cat, "- could not read the model's reply")
        continue
    ok_cats += 1
    kept = 0
    for p in picks[:MAX_PER_CATEGORY]:
        idx = [i for i in dict.fromkeys(p.get("i", [])) if isinstance(i, int) and 0 <= i < len(stories)]
        if len(idx) < MIN_ARTICLES:
            continue
        if p.get("seen") is not None and not p.get("dev"):
            continue   # same story as an earlier day, nothing significant new
        lead = stories[idx[0]]
        used_links.update(stories[i]["link"] for i in idx)
        item = {"c": cat, "e": emoji, "t": p["t"], "n": len(idx),
                "s": lead["source"], "u": lead["link"]}
        if p.get("seen") is not None:
            item["upd"] = True   # a development in a story already shown on an earlier day
        results.append(item)
        kept += 1
    print(f"{cat}: {kept} stories")

results.sort(key=lambda r: -r["n"])   # biggest stories first (stable within ties)

if not ok_cats:
    raise SystemExit("Could not process any topic; keeping the previous headlines.json")

days = [d for d in days if d["date"] != today]
days.append({"date": today, "headlines": results})
cutoff = (now - timedelta(days=KEEP_DAYS - 1)).strftime("%Y-%m-%d")
days = sorted([d for d in days if d["date"] >= cutoff], key=lambda d: d["date"], reverse=True)

with open("headlines.json", "w", encoding="utf-8") as f:
    json.dump({"updated": now.isoformat(timespec="minutes"), "days": days}, f, ensure_ascii=False, indent=1)
print(f"Wrote {len(results)} headlines for today ({len(days)} days kept)")
