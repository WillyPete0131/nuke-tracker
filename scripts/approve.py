"""
Runs when an issue gets the "confirmed" label.
Adds the threat to data/incidents.json, which resets the counter on the site.

Works with issues the bot opened AND issues you open yourself:
to add a threat by hand, open a new issue, paste the article link(s) in the
body (optionally a line like "Date: 2026-12-06"), then add the "confirmed" label.
"""

import json
import os
import re
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILE = os.path.join(ROOT, "data", "incidents.json")


def main():
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as f:
        event = json.load(f)
    issue = event["issue"]
    body = issue.get("body") or ""

    m = re.search(r"<!-- TRACKER-DATA\s*(\{.*?\})\s*TRACKER-DATA -->", body, re.S)
    if m:
        entry = json.loads(m.group(1))
    else:
        # hand-made issue: pull links and an optional date out of the text
        urls = re.findall(r"https?://[^\s)\]>]+", body)
        d = re.search(r"date:\s*(\d{4}-\d{2}-\d{2})", body, re.I)
        date = d.group(1) if d else issue["created_at"][:10]
        title = re.sub(r"^🚨 Possible threat:\s*", "", issue["title"]).strip()
        entry = {"date": date, "summary": title,
                 "articles": [{"title": title if i == 0 else u, "url": u, "source": re.sub(r"^https?://(www\.)?", "", u).split("/")[0]}
                              for i, u in enumerate(urls)]}

    datetime.strptime(entry["date"], "%Y-%m-%d")  # sanity check

    with open(DATA_FILE, encoding="utf-8") as f:
        data = json.load(f)

    # Same day already logged? Merge the articles into it instead of adding a duplicate.
    existing = next((i for i in data["incidents"] if i["date"] == entry["date"]), None)
    if existing:
        have = {a["url"] for a in existing["articles"]}
        existing["articles"] += [a for a in entry["articles"] if a["url"] not in have]
    else:
        entry.setdefault("who", "")
        entry["issue"] = issue["number"]
        data["incidents"].append(entry)

    data["incidents"].sort(key=lambda i: i["date"])
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print("Logged threat for", entry["date"], "-", entry["summary"])


if __name__ == "__main__":
    main()
