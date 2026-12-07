"""
Searches the news for possible Russian nuclear threats against the West.

Runs on a schedule in GitHub Actions. It does NOT change the counter by itself:
each possible threat is opened as a GitHub Issue for a human to review.
Add the label "confirmed" to an issue to count it; close it to dismiss it.

Only uses the Python standard library, so there is nothing to install.
"""

import json
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILE = os.path.join(ROOT, "data", "incidents.json")
SEEN_FILE = os.path.join(ROOT, "data", "seen.json")

# ---------------------------------------------------------------------------
# STRICT RULES - edit these lists to tune what gets flagged.
# A headline must contain at least one word from EACH of the three lists,
# and none of the words in EXCLUDE.
# ---------------------------------------------------------------------------
WHO = [
    "russia", "russian", "kremlin", "moscow", "putin", "medvedev", "peskov",
    "lavrov", "zakharova", "ryabkov", "shoigu", "belousov", "naryshkin",
    "karaganov", "solovyov", "solovyev", "kiselyov", "kiselev", "simonyan",
    "state tv", "russian tv", "kremlin tv",
]
NUCLEAR = [
    "nuclear", "nuke", "nukes", "atomic", "radioactive", "sarmat", "poseidon",
    "burevestnik", "oreshnik", "satan-2", "satan 2", "warhead",
]
THREAT = [
    "threat", "threaten", "threatens", "threatened", "warn", "warns", "warned",
    "warning", "strike", "attack", "wipe", "annihilat", "obliterat", "destroy",
    "ash", "retaliat", "red line", "apocalypse", "armageddon", "all means",
    "all weapons", "arsenal", "world war", "ww3", "wwiii", "crosshairs",
    "off the map", "cease to exist", "preventive", "preemptive", "pre-emptive",
    "first strike", "doomsday",
]
EXCLUDE = [
    "power plant", "nuclear plant", "reactor", "zaporizhzhia", "chernobyl",
    "rosatom", "nuclear energy", "nuclear power", "uranium import",
    "iran nuclear deal", "north korea", "analysis", "opinion", "explainer",
    "explained", "podcast", "quiz",
]

# How far back to look each run (hours). Runs every 6 hours; the overlap is harmless
# because anything already flagged is skipped.
LOOKBACK_HOURS = 36
# Most issues to open in a single run (keeps your inbox sane).
MAX_ISSUES_PER_RUN = 5

GOOGLE_QUERIES = [
    "Russia nuclear threat West",
    "Medvedev nuclear",
    "Kremlin nuclear warning NATO",
    "Putin nuclear warning",
    "Russian state TV nuclear strike",
    "Russia nuclear Britain OR France OR Germany OR Poland OR Baltic",
]

UA = "Mozilla/5.0 (compatible; NukeThreatTracker/1.0)"


def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def word_hit(text, words):
    for w in words:
        # whole-word-ish match so "ash" doesn't match "Washington"
        if re.search(r"(?<![a-z])" + re.escape(w), text):
            return w
    return None


def passes_rules(title):
    t = title.lower()
    if word_hit(t, EXCLUDE):
        return False
    return bool(word_hit(t, WHO) and word_hit(t, NUCLEAR) and word_hit(t, THREAT))


def google_news(query):
    q = urllib.parse.quote(f"{query} when:2d")
    url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
    out = []
    root = ET.fromstring(fetch(url))
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        source = (item.findtext("source") or "").strip()
        pub = item.findtext("pubDate")
        try:
            when = parsedate_to_datetime(pub).astimezone(timezone.utc)
        except Exception:
            when = datetime.now(timezone.utc)
        # Google appends " - Source Name" to titles
        if source and title.endswith(" - " + source):
            title = title[: -len(" - " + source)]
        out.append({"title": title, "url": link, "source": source, "when": when})
    return out


def gdelt():
    q = '(russia OR kremlin OR medvedev OR putin OR peskov) nuclear (threat OR warns OR strike) sourcelang:english'
    url = ("https://api.gdeltproject.org/api/v2/doc/doc?mode=artlist&format=json"
           "&maxrecords=75&sort=datedesc&timespan=2d&query=" + urllib.parse.quote(q))
    data = json.loads(fetch(url) or b"{}")
    out = []
    for a in data.get("articles", []):
        try:
            when = datetime.strptime(a["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except Exception:
            when = datetime.now(timezone.utc)
        out.append({"title": a.get("title", "").strip(), "url": a.get("url", ""),
                    "source": a.get("domain", ""), "when": when})
    return out


def tokens(title):
    stop = {"the", "a", "an", "of", "to", "in", "on", "and", "for", "with", "says", "over", "if", "is", "as", "at", "by"}
    return {w for w in re.findall(r"[a-z0-9']+", title.lower()) if w not in stop and len(w) > 2}


def cluster(articles):
    """Group near-duplicate headlines (same story from many outlets)."""
    groups = []
    for a in articles:
        tk = tokens(a["title"])
        for g in groups:
            gt = g["tokens"]
            if tk and len(tk & gt) / max(1, len(tk | gt)) >= 0.35:
                g["articles"].append(a)
                g["tokens"] |= tk
                break
        else:
            groups.append({"tokens": set(tk), "articles": [a]})
    return groups


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")


def github(method, path, body=None):
    token = os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        return None
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "User-Agent": UA, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        if e.code == 422:  # e.g. label already exists
            return None
        raise


def open_issue(group):
    arts = sorted(group["articles"], key=lambda a: a["when"])
    first = arts[0]
    date = first["when"].astimezone(timezone(timedelta(hours=-6))).strftime("%Y-%m-%d")
    lines = [
        "The bot found a **possible** Russian nuclear threat. Please check it.",
        "",
        "- ✅ **It's a real threat against the West** → add the label `confirmed`. The counter resets.",
        "- ❌ **False alarm** (analysis piece, old news, not aimed at the West, etc.) → just close this issue.",
        "",
        f"**Date found:** {date}",
        "",
        "**Articles:**",
    ]
    for a in arts[:10]:
        lines.append(f"- [{a['title']}]({a['url']}) — {a['source']}")
    payload = {"date": date, "summary": first["title"],
               "articles": [{"title": a["title"], "url": a["url"], "source": a["source"]} for a in arts[:10]]}
    lines += ["", "<!-- TRACKER-DATA", json.dumps(payload, ensure_ascii=False), "TRACKER-DATA -->"]
    title = "🚨 Possible threat: " + first["title"][:200]
    return github("POST", "/issues", {"title": title, "body": "\n".join(lines), "labels": ["needs-review"]})


def main():
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=LOOKBACK_HOURS)

    found, errors = [], []
    for q in GOOGLE_QUERIES:
        try:
            found += google_news(q)
        except Exception as e:
            errors.append(f"google '{q}': {e}")
    try:
        found += gdelt()
    except Exception as e:
        errors.append(f"gdelt: {e}")
    for e in errors:
        print("WARN", e, file=sys.stderr)

    seen = load_json(SEEN_FILE, {"urls": [], "titles": []})
    seen_urls, seen_titles = set(seen["urls"]), set(seen["titles"])

    # also treat already-confirmed articles as seen
    data = load_json(DATA_FILE, {"incidents": []})
    for inc in data.get("incidents", []):
        for a in inc.get("articles", []):
            seen_urls.add(a["url"])
            seen_titles.add(a["title"].lower())

    fresh, uniq = [], set()
    for a in found:
        key = a["title"].lower()
        if not a["title"] or a["when"] < cutoff or key in uniq:
            continue
        if a["url"] in seen_urls or key in seen_titles:
            continue
        uniq.add(key)
        if passes_rules(a["title"]):
            fresh.append(a)

    groups = cluster(fresh)
    print(f"Fetched {len(found)} articles; {len(fresh)} passed the strict rules; {len(groups)} stories.")

    github("POST", "/labels", {"name": "confirmed", "color": "d73a4a", "description": "Real threat - resets the counter"})
    github("POST", "/labels", {"name": "needs-review", "color": "fbca04", "description": "Bot found a possible threat"})

    for g in groups[:MAX_ISSUES_PER_RUN]:
        print("  ->", g["articles"][0]["title"])
        open_issue(g)

    # remember everything that passed the rules so we don't re-flag it tomorrow
    for a in fresh:
        seen_urls.add(a["url"])
        seen_titles.add(a["title"].lower())
    seen["urls"] = sorted(seen_urls)[-3000:]
    seen["titles"] = sorted(seen_titles)[-3000:]
    save_json(SEEN_FILE, seen)

    # The very first run marks launch day: the count starts here.
    if not data.get("tracking_since"):
        data["tracking_since"] = now.astimezone(timezone(timedelta(hours=-6))).strftime("%Y-%m-%d")
    data["last_checked"] = now.isoformat(timespec="seconds")
    save_json(DATA_FILE, data)

    if errors and not found:
        sys.exit("All news sources failed.")


if __name__ == "__main__":
    main()
