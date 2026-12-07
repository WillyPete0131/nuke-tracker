"""
Logs confirmed threats into data/incidents.json, which resets the counter on the site.

Two ways it runs:
  1. Right after you add the "confirmed" label to an issue (GitHub sends that event).
  2. On a schedule / by hand: it sweeps up EVERY open issue labeled "confirmed",
     so nothing is missed if GitHub drops the label event.

Works with issues the bot opened AND issues you open yourself:
to add a threat by hand, open a new issue, paste the article link(s) in the
body (optionally a line like "Date: 2026-12-06"), then add the "confirmed" label.

It writes the issue numbers it logged to /tmp/logged_issues.txt so the workflow
can close them after the change is saved.
"""

import json
import os
import re
import sys
import urllib.request
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILE = os.path.join(ROOT, "data", "incidents.json")
CLOSE_LIST = "/tmp/logged_issues.txt"


def api(path):
    token = os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}{path}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "User-Agent": "nuke-tracker"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read())


def entry_from_issue(issue):
    body = issue.get("body") or ""
    m = re.search(r"<!-- TRACKER-DATA\s*(\{.*?\})\s*TRACKER-DATA -->", body, re.S)
    if m:
        entry = json.loads(m.group(1))
    else:
        # hand-made issue: pull links and an optional date out of the text
        urls = re.findall(r"https?://[^\s)\]>]+", body)
        d = re.search(r"date:\s*(\d{4}-\d{2}-\d{2})", body, re.I)
        date = d.group(1) if d else issue["created_at"][:10]
        title = re.sub(r"^\S*\s*(Possible threat|Reader report):\s*", "", issue["title"]).strip()
        entry = {"date": date, "summary": title,
                 "articles": [{"title": title if i == 0 else u, "url": u,
                               "source": re.sub(r"^https?://(www\.)?", "", u).split("/")[0]}
                              for i, u in enumerate(urls)]}
    datetime.strptime(entry["date"], "%Y-%m-%d")  # sanity check
    entry["issue"] = issue["number"]
    return entry


def add(data, entry):
    """Same day already logged? Merge the articles in instead of adding a duplicate."""
    existing = next((i for i in data["incidents"] if i["date"] == entry["date"]), None)
    if existing:
        have = {a["url"] for a in existing["articles"]}
        existing["articles"] += [a for a in entry["articles"] if a["url"] not in have]
        existing.setdefault("issues", [existing.get("issue")]).append(entry.get("issue"))
        if not existing.get("who") and entry.get("who"):
            existing["who"] = entry["who"]
    else:
        entry.setdefault("who", "")
        data["incidents"].append(entry)


def main():
    issues = []
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    event = {}
    if event_path and os.path.exists(event_path):
        with open(event_path, encoding="utf-8") as f:
            event = json.load(f)
    if event.get("issue") and (event.get("label") or {}).get("name") == "confirmed":
        issues = [event["issue"]]
    else:
        issues = api("/issues?state=open&labels=confirmed&per_page=50")
        issues = [i for i in issues if "pull_request" not in i]

    with open(DATA_FILE, encoding="utf-8") as f:
        data = json.load(f)
    logged_already = set()
    for inc in data["incidents"]:
        logged_already |= {inc.get("issue"), *inc.get("issues", [])}

    done = []
    for issue in issues:
        if issue["number"] in logged_already:
            done.append(issue["number"])  # already in the log, just needs closing
            continue
        try:
            entry = entry_from_issue(issue)
        except Exception as e:
            print(f"Skipping #{issue['number']}: {e}", file=sys.stderr)
            continue
        add(data, entry)
        done.append(issue["number"])
        print(f"Logged #{issue['number']} for {entry['date']}: {entry['summary']}")

    data["incidents"].sort(key=lambda i: i["date"])
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with open(CLOSE_LIST, "w") as f:
        f.write("\n".join(str(n) for n in done))
    if not done:
        print("Nothing new to log.")


if __name__ == "__main__":
    main()
