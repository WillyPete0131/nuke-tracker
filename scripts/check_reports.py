"""
Checks reader "hazard reports" sent through the Google Form.

Free checks only (no AI). A report must:
  1. be a working web link
  2. come from a known news outlet (NEWS_SITES below)
  3. be recent (published in the last MAX_AGE_DAYS days, when the date can be found)
  4. pass the same strict rules as the news checker (Russian official + nuclear + threat)
  5. not already be flagged or logged

Reports that pass become GitHub issues for you to confirm or close, exactly like
the news checker's. Everything else is quietly dropped (the reason is printed in
the Actions log, and every submission is still in your Google Sheet).
"""

import csv
import io
import json
import os
import re
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from html import unescape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_news as cn  # noqa: E402  (reuses the strict rules and helpers)

CONFIG_FILE = os.path.join(cn.ROOT, "data", "config.json")
MAX_AGE_DAYS = 7
MAX_ISSUES_PER_RUN = 5
# Google Sheets stamps form responses in the sheet's own time zone (yours: Central).
CENTRAL = timezone(timedelta(hours=-6))

# Known news outlets. A link must come from one of these (subdomains count).
# Add more any time - one per line, inside quotes, followed by a comma.
NEWS_SITES = [
    # wire services and US
    "reuters.com", "apnews.com", "bloomberg.com", "cnn.com", "nytimes.com",
    "washingtonpost.com", "wsj.com", "npr.org", "nbcnews.com", "cbsnews.com",
    "abcnews.go.com", "foxnews.com", "newsweek.com", "usatoday.com",
    "thehill.com", "politico.com", "axios.com", "cnbc.com", "latimes.com",
    "nypost.com", "washingtontimes.com", "time.com", "fortune.com",
    "theatlantic.com", "businessinsider.com", "yahoo.com", "msn.com",
    "voanews.com", "military.com", "defensenews.com", "armscontrol.org",
    # UK and Europe
    "bbc.com", "bbc.co.uk", "theguardian.com", "ft.com", "economist.com",
    "telegraph.co.uk", "independent.co.uk", "thetimes.co.uk", "sky.com",
    "express.co.uk", "dailymail.co.uk", "mirror.co.uk", "ibtimes.co.uk",
    "politico.eu", "euronews.com", "dw.com", "france24.com", "lemonde.fr",
    "spiegel.de", "militaeraktuell.at", "brusselstimes.com", "lrt.lt", "notesfrompoland.com",
    # Ukraine, Russia and region
    "kyivindependent.com", "kyivpost.com", "pravda.com.ua", "ukrinform.net",
    "euromaidanpress.com", "meduza.io", "themoscowtimes.com", "novayagazeta.eu",
    "rferl.org", "tass.com", "tass.ru", "ria.ru", "rt.com", "interfax.com",
    "kommersant.ru", "aljazeera.com",
]

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def domain_ok(host):
    host = host.lower().split(":")[0]
    return any(host == d or host.endswith("." + d) for d in NEWS_SITES)


def slug_words(url):
    path = urllib.parse.urlparse(url).path
    return re.sub(r"[-_/.]+", " ", re.sub(r"\.(html?|php|aspx?)$", "", path))


def read_article(url):
    """Returns (headline, published_datetime_or_None, fetched_ok)."""
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en"})
        with urllib.request.urlopen(req, timeout=20) as r:
            html = r.read(800_000).decode("utf-8", "replace")
    except Exception as e:
        # Many big sites block robots (403) - fall back to the words in the link itself.
        print(f"    (couldn't open page: {e}; using the link text instead)")
        return "", None, False

    def meta(prop):
        m = re.search(r'<meta[^>]+(?:property|name)=["\']%s["\'][^>]*content=["\']([^"\']+)' % re.escape(prop), html, re.I) \
            or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']%s["\']' % re.escape(prop), html, re.I)
        return unescape(m.group(1)).strip() if m else ""

    title = meta("og:title") or meta("twitter:title")
    if not title:
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        title = unescape(re.sub(r"\s+", " ", m.group(1))).strip() if m else ""

    raw = meta("article:published_time") or meta("og:published_time") or meta("pubdate") or meta("date")
    if not raw:
        m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', html)
        raw = m.group(1) if m else ""
    when = None
    if raw:
        try:
            when = datetime.fromisoformat(raw.replace("Z", "+00:00")[:25])
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return title, when, True


def safe(text, limit=500):
    """Reader text goes into a GitHub issue: trim it and stop @mentions pinging people."""
    text = (text or "").strip()[:limit]
    return text.replace("@", "@​").replace("<", "&lt;")


def parse_time(s):
    for fmt in ("%m/%d/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S"):
        try:
            return datetime.strptime(s.strip(), fmt).replace(tzinfo=CENTRAL)
        except ValueError:
            pass
    return datetime.now(CENTRAL)


def check(row, known_urls):
    """Returns (ok, reason, article_dict)."""
    link = (row.get("link") or "").strip()
    m = re.search(r"https?://\S+", link)
    if not m:
        return False, "not a web link", None
    url = m.group(0).rstrip(").,]")
    parsed = urllib.parse.urlparse(url)
    if not parsed.netloc or "." not in parsed.netloc:
        return False, "not a web link", None
    if not domain_ok(parsed.netloc):
        return False, f"not a known news site ({parsed.netloc})", None
    clean = url.split("#")[0]
    if clean in known_urls or clean.split("?")[0] in known_urls:
        return False, "already flagged or logged", None

    title, when, fetched = read_article(clean)
    text = f"{title} {slug_words(clean)}"
    if when and when < datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS):
        return False, f"too old (published {when.date()})", None
    if not cn.passes_rules(text):
        return False, "doesn't pass the strict rules (needs a Russian official + nuclear + threat)", None

    date = (when or row["submitted"]).astimezone(timezone.utc).strftime("%Y-%m-%d")  # GMT
    segs = [s for s in parsed.path.split("/") if s and not s.isdigit()]
    longest = max(segs, key=len) if segs else parsed.netloc
    headline = title or " ".join(w for w in slug_words(longest).split() if not w.isdigit())[:150].strip().capitalize()
    host = re.sub(r"^www\.", "", parsed.netloc.lower())
    return True, ("ok" if fetched else "ok (page blocked robots; judged on the link text)"), {
        "title": headline, "url": clean, "source": host, "date": date,
        "date_known": bool(when), "fetched": fetched,
    }


def open_issue(art, row):
    lines = [
        "A **reader** sent in a hazard report, and it passed the automatic checks. Please check it.",
        "",
        "- ✅ **Real threat against the West** → add the label `confirmed`. The counter resets.",
        "- ❌ **Not real / not aimed at the West / old news** → just close this issue.",
        "",
        f"**Article:** [{art['title']}]({art['url']}) — {art['source']}",
        f"**Date:** {art['date']}" + ("" if art["date_known"] else " (publish date not found; this is the day it was reported)"),
    ]
    if not art["fetched"]:
        lines.append("**Note:** the site blocked the robot, so it was judged on the words in the link only. Open it and read it before confirming.")
    if row.get("who"):
        lines.append(f"**Reader says the threat came from:** {safe(row['who'], 120)}")
    if row.get("notes"):
        lines += ["", "**Reader's note:**", "> " + safe(row["notes"]).replace("\n", "\n> ")]
    payload = {"date": art["date"], "summary": art["title"], "who": safe(row.get("who"), 120),
               "articles": [{"title": art["title"], "url": art["url"], "source": art["source"]}]}
    lines += ["", "<!-- TRACKER-DATA", json.dumps(payload, ensure_ascii=False), "TRACKER-DATA -->"]
    return cn.github("POST", "/issues", {
        "title": "📝 Reader report: " + art["title"][:200],
        "body": "\n".join(lines),
        "labels": ["needs-review", "reader-report"],
    })


def main():
    cfg = cn.load_json(CONFIG_FILE, {})
    csv_url = (cfg.get("responses_csv_url") or "").strip()
    if not csv_url:
        print("No Google Form hooked up yet (responses_csv_url is empty in data/config.json). Skipping.")
        return

    try:
        text = cn.fetch(csv_url).decode("utf-8-sig", "replace")
    except Exception as e:
        print("WARN could not read the Google Sheet:", e)
        return

    rows = list(csv.reader(io.StringIO(text)))[1:]  # skip the header row
    seen = cn.load_json(cn.SEEN_FILE, {"urls": [], "titles": []})
    done = set(seen.get("reports", []))
    known = set(seen.get("urls", []))
    data = cn.load_json(cn.DATA_FILE, {"incidents": []})
    for inc in data.get("incidents", []):
        known |= {a["url"] for a in inc.get("articles", [])}

    cn.github("POST", "/labels", {"name": "reader-report", "color": "0e8a16", "description": "Sent in by a site visitor"})
    cn.github("POST", "/labels", {"name": "needs-review", "color": "fbca04", "description": "Bot found a possible threat"})
    cn.github("POST", "/labels", {"name": "confirmed", "color": "d73a4a", "description": "Real threat - resets the counter"})

    opened = 0
    for cols in rows:
        if len(cols) < 2 or not cols[1].strip():
            continue
        key = f"{cols[0].strip()}|{cols[1].strip()}"
        if key in done:
            continue
        done.add(key)
        row = {"submitted": parse_time(cols[0]), "link": cols[1],
               "who": cols[2] if len(cols) > 2 else "", "notes": cols[3] if len(cols) > 3 else ""}
        if opened >= MAX_ISSUES_PER_RUN:
            done.discard(key)  # leave it for next run
            continue
        ok, reason, art = check(row, known)
        print(f"  {'PASS' if ok else 'drop'}: {cols[1].strip()[:90]} -> {reason}")
        if ok:
            open_issue(art, row)
            known.add(art["url"])
            opened += 1

    seen["reports"] = sorted(done)[-5000:]
    seen["urls"] = sorted(known)[-3000:]
    cn.save_json(cn.SEEN_FILE, seen)
    print(f"Reader reports: {opened} sent to you for review.")


if __name__ == "__main__":
    main()
