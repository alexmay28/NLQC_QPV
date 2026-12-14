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
import subprocess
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
    ("lean", "Lean", "Formalised in Lean"),
    ("prove2me", "P2M", "Prove2Me linked"),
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


def git_last_changed(repo):
    """Map each file under results/ and ai-outputs/ to the time of the last commit that changed it.

    Returns {} when git history is unavailable or shallow, so the caller falls back to `added`."""
    def git(*args):
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout
    try:
        if git("rev-parse", "--is-shallow-repository").strip() == "true":
            print("note: shallow git history; ordering results by date added", file=sys.stderr)
            return {}
        log = git("log", "--format=%x00%cI", "--name-only", "--", "results", "ai-outputs")
    except (OSError, subprocess.CalledProcessError):
        return {}
    last, when = {}, None
    for line in log.splitlines():
        if line.startswith("\x00"):
            when = dt.datetime.fromisoformat(line[1:])
        elif line.strip() and when is not None:
            last.setdefault(line.strip(), when)
    return last


def updated_at(rid, r, changed):
    """Latest of: the date added, the last change to the result's file, the last change to its AI outputs."""
    times = [t for path, t in changed.items()
             if path == f"results/{rid}.md" or path.startswith(f"ai-outputs/{rid}/")]
    added = D.as_date(r.get("added"))
    if added:
        times.append(dt.datetime(added.year, added.month, added.day, tzinfo=dt.timezone.utc))
    return max(times, key=lambda t: t.astimezone(dt.timezone.utc)) if times else None


def prove2me_title(url):
    """Readable name from a Prove2Me URL: .../missions/Weak_Goldbach_Conjecture -> Weak Goldbach Conjecture,
    .../campaigns/perfect-cds-exponent -> Perfect cds exponent."""
    from urllib.parse import unquote
    name = unquote(url.rstrip("/").rsplit("/", 1)[-1])
    if D.prove2me_kind(url) == "campaign":
        name = name.replace("-", " ")
        return name[:1].upper() + name[1:]
    return name.replace("_", " ")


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
        # papers that establish the result, and papers cited in its text (e.g. partial progress)
        for k in (list(r.get("papers") or []) + list(r.get("related") or [])
                  + re.findall(r"\[@([a-z0-9-]+)\]", r.get("_body") or "")):
            if rid not in cited_by.setdefault(k, []):
                cited_by[k].append(rid)
    for rid, r in results.items():
        st = dict(r.get("status") or {})
        r["ai"] = sorted(ai_by_result.get(rid, []), key=lambda a: str(a.get("date")))
        r["notices"] = sorted(notices_by_result.get(rid, []), key=lambda n: n.get("inactive", False))
        r["expositions"] = r.get("expositions") or []
        r["papers"] = r.get("papers") or []
        r["tags"] = r.get("tags") or []
        r["related"] = r.get("related") or []
        r["prove2me"] = [dict(m, title=m.get("title") or prove2me_title(str(m["url"])),
                              kind=D.prove2me_kind(m["url"]) or m.get("kind") or "mission")
                         for m in (r.get("prove2me") or []) if isinstance(m, dict) and m.get("url")]
        # campaigns first, then missions, each in the order linked
        r["prove2me"].sort(key=lambda m: m["kind"] != "campaign")
        r["kind"] = r.get("kind", "result")
        r["lean_items"] = sorted(D.lean_items(r), key=lambda i: not i.get("proved"))
        r["lean_state"] = D.lean_state(r)
        r["outcome"] = (r.get("outcome") or "open") if r["kind"] == "open-question" else None
        flags = {
            "ai_output": bool(r["ai"]),
            "lean": bool(r["lean_state"]),
            "lean_complete": r["lean_state"] == "complete",
            "prove2me": bool(r["prove2me"]),
            "has_writing": bool(r["papers"] or r["expositions"]),
        }
        # an unsettled open question has nothing to expound yet
        flags["needs_writing"] = not flags["has_writing"] and r["outcome"] in (None, "proven", "disproven")
        r["flags"] = flags
        r["status_rows"] = [
            {"key": k, "short": s, "label": l, "on": flags[k], "entry": st.get(k),
             "half": k == "lean" and r["lean_state"] == "partial"} for k, s, l in STATUS_LABELS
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
            "text": (r["title"] + " " + (r["outcome"] or "") + " " + " ".join(str(a.get("hexagon") or "") for a in r["ai"]) + " " + " ".join(r["tags"]) + " " + " ".join(tag_words.get(t, "") for t in r["tags"]) + " " + " ".join(r["papers"]) + " " + " ".join(r["related"]) + " " + " ".join(str(i.get("covers", "")) + " " + str(i.get("names", "")) for i in r["lean_items"]) + " " + " ".join(m["title"] for m in r["prove2me"]) + (" prove2me" if r["prove2me"] else "") + " " + plain).lower(),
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
    for r in results.values():  # Lean items: Markdown with maths, rendered for result pages
        for i in r.get("lean_items") or []:
            i["covers_html"] = render_md(str(i.get("covers") or ""), papers, "../", results)
            i["note_html"] = render_md(str(i.get("note") or ""), papers, "../", results) if i.get("note") else ""

    nav = dict(results=ordered)
    # Front page: most recently updated results first (last change to the result or its AI outputs,
    # from git history; falls back to the date added), then by ID
    changed = git_last_changed(HERE.parent)
    epoch = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)
    for r in ordered:
        u = updated_at(r["id"], r, changed)
        r["updated"] = u.date() if u else None
        r["_updated_sort"] = u.astimezone(dt.timezone.utc) if u else epoch
    newest = sorted(ordered, key=lambda r: (r["_updated_sort"], r["id"]), reverse=True)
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
