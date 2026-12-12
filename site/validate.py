#!/usr/bin/env python3
"""Check the repository's data. Run before opening a pull request; CI runs it on every PR.

    python site/validate.py            # real data
    python site/validate.py --demo     # also the examples/ folder
    python site/validate.py --check-links   # also try to open every paper/exposition link (slow)
"""
import argparse
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data as D  # noqa: E402


def check_links(data):
    urls = {p["url"] for p in data["papers"].values() if p.get("url")}
    for r in data["results"].values():
        urls |= {e["url"] for e in r.get("expositions") or [] if e.get("url")}
    bad = []
    for u in sorted(urls):
        req = urllib.request.Request(u, method="HEAD", headers={"User-Agent": "qpv-site-link-check"})
        try:
            urllib.request.urlopen(req, timeout=20)
        except urllib.error.HTTPError as e:
            if e.code not in (403, 405, 429):  # many publishers refuse HEAD or bots; don't count those
                bad.append(f"{u}: HTTP {e.code}")
        except Exception as e:  # noqa: BLE001
            bad.append(f"{u}: {e.__class__.__name__}")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--check-links", action="store_true")
    a = ap.parse_args()
    try:
        data = D.load_all(include_examples=a.demo)
    except D.DataError as e:
        print(f"ERROR: {e}")
        sys.exit(1)
    errs = D.check(data)
    for e in errs:
        print(f"ERROR: {e}")
    if a.check_links:
        for w in check_links(data):
            print(f"WARNING (link): {w}")
    n = data
    print(f"Checked {len(n['results'])} results, {len(n['papers'])} papers, {len(n['ai_outputs'])} AI outputs: "
          + ("OK" if not errs else f"{len(errs)} problem(s)"))
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
