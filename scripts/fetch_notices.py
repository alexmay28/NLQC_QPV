#!/usr/bin/env python3
"""Collect open "I'm working on this" issues into notices.json for the site build.

Run by the deploy workflow:  python scripts/fetch_notices.py > notices.json
Needs GITHUB_TOKEN and GITHUB_REPOSITORY (both set automatically in GitHub Actions).
"""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from form_to_file import parse_form, norm_rid, FormError  # noqa: E402


def get(url, token):
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "User-Agent": "qpv-site-build"})
    with urllib.request.urlopen(req, timeout=30) as r:
        link = r.headers.get("Link", "")
        nxt = re.search(r'<([^>]+)>;\s*rel="next"', link)
        return json.load(r), (nxt.group(1) if nxt else None)


def main():
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        print("[]")
        print("GITHUB_TOKEN/GITHUB_REPOSITORY not set; writing no notices.", file=sys.stderr)
        return
    url = f"https://api.github.com/repos/{repo}/issues?labels=working-on&state=open&per_page=100"
    out = []
    while url:
        items, url = get(url, token)
        for it in items:
            if "pull_request" in it:
                continue
            f = parse_form(it.get("body") or "")
            try:
                rid = norm_rid(f.get("Result ID", ""))
            except FormError:
                rid = None
            out.append({
                "number": it["number"],
                "result": rid,
                "activity": f.get("What are you doing?") or it["title"],
                "details": (f.get("Details") or "")[:400],
                "author": it["user"]["login"],
                "created": it["created_at"][:10],
                "updated": it["updated_at"][:10],
                "inactive": any(l["name"] == "inactive" for l in it.get("labels", [])),
                "url": it["html_url"],
            })
    json.dump(out, sys.stdout, indent=1)
    print(f"{len(out)} notices", file=sys.stderr)


if __name__ == "__main__":
    main()
