#!/usr/bin/env python3
"""Build the static website from the repository's data.

    python site/build.py                      # real data only, writes _site/
    python site/build.py --notices notices.json
    python site/build.py --demo               # adds the examples/ folder and sample notices

Needs: pyyaml, jinja2, markdown (see requirements.txt).
"""
import argparse
import datetime as dt
import html
import json
import re
import shutil
import sys
from pathlib import Path

import markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data as D  # noqa: E402

HERE = Path(__file__).resolve().parent

STATUS_LABELS = [
    # key, short label, long label
    ("ai_output", "AI", "AI output attached"),
    ("lean_statement", "Lean stmt", "Statement formalised in Lean"),
    ("lean_proof", "Lean proof", "Proof formalised in Lean"),
    ("has_writing", "Writing", "Has human writing (original paper or exposition)"),
]


def short_authors(authors):
    names = [a.split()[-1] for a in authors]
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return f"{names[0]} et al."


def render_md(text, papers, root, results):
    """Markdown -> HTML, keeping $...$ math intact for KaTeX and expanding
    [@paperkey] citations and (R-001) result links."""
    stash = []

    def keep(m):
        stash.append(m.group(0))
        return f"\x00{len(stash) - 1}\x00"

    text = re.sub(r"\$\$.+?\$\$|\$[^$\n]+?\$", keep, text, flags=re.S)

    def cite(m):
        k = m.group(1)
        p = papers.get(k)
        label = f"{short_authors(p['authors'])} {p.get('year', '')}" if p else k
        return f'<a class="cite" href="{root}papers.html#{k}">{html.escape(label)}</a>'

    text = re.sub(r"\[@([a-z0-9-]+)\]", lambda m: "[" + cite(m) + "]", text)
    text = re.sub(r"\]\((R-\d{3,})\)", lambda m: f"]({root}results/{m.group(1)}.html)", text)
    out = markdown.markdown(text, extensions=["extra", "sane_lists"])
    out = re.sub(r"\x00(\d+)\x00", lambda m: html.escape(stash[int(m.group(1))], quote=False), out)
    return Markup(out)


def enrich(data):
    papers, results = data["papers"], data["results"]
    today = dt.date.today()
    ai_by_result = {}
    for a in data["ai_outputs"]:
        ai_by_result.setdefault(a["result"], []).append(a)
    notices_by_result = {}
    for n in data["notices"]:
        notices_by_result.setdefault(n.get("result"), []).append(n)
    cited_by = {}
    for rid, r in results.items():
        for k in r.get("papers") or []:
            cited_by.setdefault(k, []).append(rid)
    for rid, r in results.items():
        st = dict(r.get("status") or {})
        r["ai"] = sorted(ai_by_result.get(rid, []), key=lambda a: str(a.get("date")))
        r["notices"] = sorted(notices_by_result.get(rid, []), key=lambda n: n.get("inactive", False))
        r["expositions"] = r.get("expositions") or []
        r["papers"] = r.get("papers") or []
        r["tags"] = r.get("tags") or []
        r["kind"] = r.get("kind", "result")
        r["outcome"] = (r.get("outcome") or "open") if r["kind"] == "open-question" else None
        flags = {
            "ai_output": bool(r["ai"]),
            "lean_statement": bool(st.get("lean_statement")),
            "lean_proof": bool(st.get("lean_proof")),
            "has_writing": bool(r["papers"] or r["expositions"]),
        }
        r["flags"] = flags
        r["status_rows"] = [
            {"key": k, "short": s, "label": l, "on": flags[k], "entry": st.get(k)} for k, s, l in STATUS_LABELS
        ]
        r["active_notices"] = [n for n in r["notices"] if not n.get("inactive")]
    for k, p in papers.items():
        p["key"] = k
        p["cited_by"] = sorted(cited_by.get(k, []))
        p["short"] = short_authors(p["authors"])
    data["today"] = today
    return data


def search_index(data):
    # Searching for a topic's label or any alias finds results with that topic
    tag_words = {}
    for name, key in data["tag_aliases"].items():
        tag_words[key] = (tag_words.get(key, "") + " " + name).strip()
    rows = []
    for rid, r in sorted(data["results"].items()):
        plain = re.sub(r"<[^>]+>|\$", " ", r["_body"])
        rows.append({
            "id": rid,
            "title": r["title"],
            "kind": r["kind"],
            "outcome": r["outcome"],
            "tags": r["tags"],
            "flags": r["flags"],
            "notices": len(r["active_notices"]),
            "example": bool(r.get("example")),
            "text": (r["title"] + " " + (r["outcome"] or "") + " " + " ".join(str(a.get("hexagon") or "") for a in r["ai"]) + " " + " ".join(r["tags"]) + " " + " ".join(tag_words.get(t, "") for t in r["tags"]) + " " + " ".join(r["papers"]) + " " + plain).lower(),
        })
    return rows


def build(out, include_examples, notices_path):
    data = enrich(D.load_all(include_examples=include_examples, notices_path=notices_path))
    errs = D.check(data)
    if errs:
        print("Data problems (run site/validate.py for details):", *errs, sep="\n  ", file=sys.stderr)
        sys.exit(1)
    site, papers, results, tags = data["site"], data["papers"], data["results"], data["tags"]
    repo = site.get("repo", "OWNER/REPO")
    env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=select_autoescape(["html"]))
    env.filters["date"] = lambda v: D.as_date(v).strftime("%-d %b %Y") if v else ""
    env.globals.update(
        site=site, tags=tags, papers=papers, byid=results, repo=repo,
        gh=f"https://github.com/{repo}", demo=include_examples, built=data["today"],
        status_labels=STATUS_LABELS, hexagon_url=D.HEXAGON_URL,
    )
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    (out / "results").mkdir(parents=True)
    shutil.copytree(HERE / "static", out / "static")

    def page(template, path, root, **kw):
        html_text = env.get_template(template).render(root=root, **kw)
        (out / path).write_text(html_text, encoding="utf-8")

    ordered = [results[k] for k in sorted(results)]
    for r in ordered:
        r["html"] = render_md(r["_body"], papers, "../", results)
        r["outcome_html"] = render_md(r.get("outcome_note") or "", papers, "../", results)
        for a in r["ai"]:
            a["html"] = render_md(a["_body"], papers, "../", results)
    for p in papers.values():
        p["summary_html"] = render_md(p.get("summary", ""), papers, "", results)

    nav = dict(results=ordered)
    # Front page: newest results first (by date added, then by ID)
    newest = sorted(ordered, key=lambda r: (str(D.as_date(r.get("added")) or ""), r["id"]), reverse=True)
    page("index.html", "index.html", "", page_id="results", index_json=Markup(json.dumps(search_index(data)).replace("</", "<\\/")),
         **{**nav, "results": newest})
    by_year = {}
    def newest_first(p):
        # Newest year first; within a year, highest arXiv number first (it tracks the posting date).
        # Papers without an arXiv ID come after those with one, by first author.
        ax = re.fullmatch(r"(\d{4})\.(\d{4,5})", str(p.get("arxiv") or ""))
        axkey = (-int(ax.group(1)), -int(ax.group(2))) if ax else (1, 0)
        return (-int(p.get("year") or 0), axkey, p["short"])

    for p in sorted(papers.values(), key=newest_first):
        by_year.setdefault(p.get("year"), []).append(p)
    page("papers.html", "papers.html", "", page_id="papers", by_year=by_year, **nav)
    page("how.html", "how-it-works.html", "", page_id="how", **nav)
    page("about.html", "about.html", "", page_id="about", **nav)
    for r in ordered:
        page("result.html", f"results/{r['id']}.html", "../", page_id="results", r=r, **nav)
    print(f"Built {len(ordered)} result pages, {len(papers)} papers, {len(data['notices'])} notices -> {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="_site")
    ap.add_argument("--notices", help="JSON file of 'working on this' notices (made by scripts/fetch_notices.py)")
    ap.add_argument("--demo", action="store_true", help="include examples/ and sample notices")
    a = ap.parse_args()
    notices = a.notices or (D.ROOT / "examples" / "notices.json" if a.demo else None)
    build(a.out, a.demo, notices)


if __name__ == "__main__":
    main()
