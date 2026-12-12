#!/usr/bin/env python3
"""One-off importer: turn the Awesome Position-Based Quantum Cryptography list
(https://github.com/rellaner/awesome-position-based-quantum-cryptography, CC0)
into papers.yaml.

Usage:  python scripts/import_awesome_list.py path/to/README.md > papers.yaml

Papers listed under several categories are merged into one entry with several
tags. Duplicates are detected by arXiv ID, then DOI, then normalised title.
"""
import re
import sys
import unicodedata

import yaml

# Category heading -> tag slug. Headings not listed fall back to a slug of the heading.
TAGS = {
    "Classical Impossibility": "classical-impossibility",
    "First Protocols": "first-protocols",
    "BB84 QPV and Generalisations": "bb84-qpv",
    "$f$-route": "f-route",
    "$f$-measure": "f-measure",
    "Bounds for concrete functions": "concrete-function-bounds",
    "Bell QPV": "bell-qpv",
    "Other protocols": "other-protocols",
    "Protocols without quantum communication": "classical-communication-protocols",
    "Universal Attacks on QPV": "universal-attacks",
    "Attacks on classes of unitaries": "attacks-on-unitary-classes",
    "Ways Around the Universal Attacks on QPV": "beyond-universal-attacks",
    "Conjectured Exponential Lower Bound": "exponential-lower-bound-conjecture",
    "Quantum Position-based Authentication": "qpa",
    "Towards Understanding NLQC": "nlqc",
    "Connection to holography": "holography",
    "Towards Practicality": "practicality",
    "Security under parallel repetition": "parallel-repetition",
    "QPV beyond one dimension": "higher-dimensions",
    "Additional Features": "additional-features",
    "Applications": "applications",
    "Experiments": "experiments",
}

ENTRY = re.compile(
    r"^-\s*(?P<authors>.+?):?\s*\[(?P<title>.+?)\]\((?P<url>(?:[^()\s]|\([^()]*\))+)\)\s*-\s*(?P<desc>.*)$"
)


def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def arxiv_id(url):
    m = re.search(r"arxiv(?:\.org/abs/|[./])(\d{4}\.\d{4,5})", url, re.I)
    return m.group(1) if m else None


def doi_of(url):
    m = re.search(r"doi\.org/(.+)$", url)
    return m.group(1).strip() if m else None


def split_authors(s):
    s = s.strip().rstrip(":").strip()
    parts = re.split(r"[,;]\s*(?:and\s+)?|\s+and\s+|\s*&\s*", s)
    return [p.strip() for p in parts if p.strip()]


def logical_lines(text):
    """Join entries that were wrapped over several lines in the README."""
    out = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if out and line and not line.lstrip().startswith(("-", "#")) and out[-1].startswith("-"):
            out[-1] += " " + line.strip()
        else:
            out.append(line.strip())
    return out


def main(path):
    text = open(path, encoding="utf-8").read()
    papers, order = {}, []
    section = sub = None
    for line in logical_lines(text):
        if line.startswith("## "):
            section, sub = line[3:].strip(), None
            continue
        if line.startswith("###"):
            sub = line.lstrip("#").strip()
            continue
        m = ENTRY.match(line)
        if not m or section in (None, "Contents"):
            continue
        title_raw, url = m["title"].strip(), m["url"].strip()
        ym = re.search(r"\s*\((\d{4})\)\s*$", title_raw)
        title = title_raw[: ym.start()].strip() if ym else title_raw
        aid, doi = arxiv_id(url), doi_of(url)
        year = int(ym.group(1)) if ym else (2000 + int(aid[:2]) if aid else None)
        key_id = ("arxiv:" + aid) if aid else ("doi:" + doi.lower()) if doi else ("title:" + slug(title))
        # also match on title so a DOI entry and an arXiv entry of one paper merge
        tkey = "title:" + slug(title)
        existing = papers.get(key_id) or papers.get(tkey)
        heading = sub or section
        tag = TAGS.get(heading) or slug(heading)
        desc = re.sub(r"\s+", " ", m["desc"]).strip()
        if existing:
            if tag not in existing["tags"]:
                existing["tags"].append(tag)
            if desc and desc not in existing["notes"] and desc != existing["summary"]:
                existing["notes"].append(desc)
            if aid and not existing.get("arxiv"):
                existing["arxiv"] = aid
            if doi and not existing.get("doi") and not doi.lower().startswith("10.48550"):
                existing["doi"] = doi
            papers[key_id] = papers[tkey] = existing
            continue
        authors = split_authors(m["authors"])
        entry = {
            "title": title,
            "authors": authors,
            "year": year,
            "url": url,
            "doi": doi,
            "arxiv": aid,
            "tags": [tag],
            "summary": desc,
            "notes": [],
        }
        papers[key_id] = papers[tkey] = entry
        order.append(entry)

    # Stable keys: first author's surname + year (+ letter on clashes)
    seen = {}
    out = {}
    for e in sorted(order, key=lambda e: (e["year"] or 0, e["authors"][0] if e["authors"] else "")):
        surname = slug(e["authors"][0].split()[-1]) if e["authors"] else "anon"
        base = f"{surname}{e['year'] or ''}"
        n = seen.get(base, 0)
        seen[base] = n + 1
        key = base if n == 0 else base + "abcdefghij"[n]
        clean = {k: v for k, v in e.items() if v not in (None, [], "")}
        out[key] = clean

    header = (
        "# Bibliography of position-based quantum cryptography.\n"
        "# Imported from the Awesome Position-Based Quantum Cryptography list\n"
        "# (https://github.com/rellaner/awesome-position-based-quantum-cryptography, CC0 1.0).\n"
        "# Keys are first-author surname + year. Add new papers with the 'Add a paper' form\n"
        "# or by editing this file (keep keys stable once results link to them).\n\n"
    )
    sys.stdout.write(header + yaml.safe_dump(out, sort_keys=False, allow_unicode=True, width=100))
    print(f"imported {len(out)} papers", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1])
