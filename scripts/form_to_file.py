#!/usr/bin/env python3
"""Turn a submitted GitHub issue form into changes to the repository's files.

Run by .github/workflows/form-to-pr.yml. Reads the issue from the GitHub event file,
edits files in the working tree, and writes the pull request's title and body to
$GITHUB_OUTPUT. Never runs anything taken from the issue text.

Local test:  python scripts/form_to_file.py --event path/to/event.json
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "site"))
import data as D  # noqa: E402

import yaml  # noqa: E402

NO_RESPONSE = "_No response_"
STATUS_MAP = {
    "Lean: statement formalised": "lean_statement",
    "Lean: proof formalised": "lean_proof",
}


class FormError(Exception):
    pass


# ---------- parsing ----------

def parse_form(body):
    """Issue forms arrive as '### Label\\n\\nvalue' sections. Returns {label: value}."""
    fields, label, buf = {}, None, []
    for line in (body or "").splitlines():
        m = re.match(r"^###\s+(.*\S)\s*$", line)
        if m:
            if label is not None:
                fields[label] = "\n".join(buf).strip()
            label, buf = m.group(1), []
        else:
            buf.append(line)
    if label is not None:
        fields[label] = "\n".join(buf).strip()
    return {k: ("" if v == NO_RESPONSE else v) for k, v in fields.items()}


def need(fields, label):
    v = fields.get(label, "").strip()
    if not v:
        raise FormError(f"The field “{label}” is empty.")
    return v


def norm_rid(s):
    m = re.fullmatch(r"\s*(?:R-?)?0*(\d{1,4})\s*", s or "", re.I)
    if not m:
        raise FormError(f"“{s}” is not a result ID (they look like R-003).")
    return f"R-{int(m.group(1)):03d}"


def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "x"


def split_list(s):
    return [x.strip() for x in re.split(r"[,\n;]", s or "") if x.strip()]


# ---------- data helpers ----------

def load():
    return D.load_all(include_examples=False)


def result_path(rid):
    return ROOT / "results" / f"{rid}.md"


def read_result(rid):
    p = result_path(rid)
    if not p.exists():
        raise FormError(f"There is no result {rid} on the site.")
    meta, body = D.split_front_matter(p.read_text(encoding="utf-8"), p)
    return p, meta, body


def write_result(p, meta, body):
    p.write_text(D.dump_front_matter(meta, body), encoding="utf-8")


def map_tags(raw, tags, aliases=None):
    """Match typed topics to keys: by key, label or alias, ignoring case."""
    aliases = aliases or {D.tag_name(k): k for k in tags}
    ok, unknown = [], []
    for t in split_list(raw):
        k = aliases.get(D.tag_name(t)) or (slug(t) if slug(t) in tags else None)
        (ok if k else unknown).append(k or t)
    return list(dict.fromkeys(ok)), unknown


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "qpv-site-form-bot (mailto:none)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def lookup_paper(ident):
    """Best-effort metadata from arXiv or Crossref. Returns a dict (title may be a placeholder)."""
    ident = ident.strip()
    ax = re.search(r"(\d{4}\.\d{4,5})", ident)
    doi = None if ax and "10.48550" not in ident else re.search(r"(10\.\d{4,9}/\S+)", ident)
    entry = {"title": None, "authors": [], "year": None}
    try:
        if ax and not doi:
            aid = ax.group(1)
            xml = fetch(f"https://export.arxiv.org/api/query?id_list={aid}")
            ns = {"a": "http://www.w3.org/2005/Atom"}
            e = ET.fromstring(xml).find("a:entry", ns)
            entry.update(
                title=re.sub(r"\s+", " ", e.findtext("a:title", "", ns)).strip(),
                authors=[a.findtext("a:name", "", ns) for a in e.findall("a:author", ns)],
                year=int(e.findtext("a:published", "0000", ns)[:4]),
            )
            entry.update(url=f"https://arxiv.org/abs/{aid}", arxiv=aid)
        elif doi:
            d = doi.group(1).rstrip(".")
            msg = json.loads(fetch("https://api.crossref.org/works/" + urllib.parse.quote(d)))["message"]
            parts = (msg.get("issued") or {}).get("date-parts") or [[None]]
            entry.update(
                title=(msg.get("title") or [None])[0],
                authors=[f"{a.get('given', '')} {a.get('family', '')}".strip() for a in msg.get("author", [])],
                year=parts[0][0],
                url=f"https://doi.org/{d}",
                doi=d,
            )
            m = re.search(r"arxiv\.(\d{4}\.\d{4,5})", d, re.I)
            if m:
                entry["arxiv"] = m.group(1)
    except Exception as e:  # noqa: BLE001
        entry["lookup_error"] = f"{e.__class__.__name__}: {e}"
    if not entry.get("url"):
        entry["url"] = f"https://arxiv.org/abs/{ax.group(1)}" if ax else ("https://doi.org/" + ident)
    return entry


def lookup_hexagon(hid):
    """Title, contributors and date from Hexagon's arXiv-compatible query API (best effort)."""
    try:
        xml = fetch(f"https://hexagonmath.org/api/query?id_list={hid}")
        ns = {"a": "http://www.w3.org/2005/Atom"}
        e = ET.fromstring(xml).find("a:entry", ns)
        if e is None:
            return {}
        pub = e.findtext("a:published", "", ns)[:10]
        return {
            "title": re.sub(r"\s+", " ", e.findtext("a:title", "", ns)).strip() or None,
            "authors": [a.findtext("a:name", "", ns) for a in e.findall("a:author", ns)],
            "date": dt.date.fromisoformat(pub) if pub else None,
        }
    except Exception:  # noqa: BLE001
        return {}


def paper_key(entry, papers):
    first = (entry.get("authors") or ["anon"])[0].split()[-1] if entry.get("authors") else "anon"
    base = f"{slug(first)}{entry.get('year') or ''}"
    key, n = base, 1
    while key in papers:
        key = base + "abcdefghijklmnopqrstuvwxyz"[n]
        n += 1
    return key


def find_paper(ident, papers):
    ident = ident.strip()
    if ident in papers:
        return ident
    ax = re.search(r"(\d{4}\.\d{4,5})", ident)
    for k, p in papers.items():
        if ax and p.get("arxiv") == ax.group(1):
            return k
        if p.get("doi") and p["doi"].lower() == ident.lower().removeprefix("https://doi.org/"):
            return k
    return None


def add_papers(idents, papers, notes, summary=None, tags=None):
    """Resolve identifiers to paper keys, adding unknown papers to papers.yaml."""
    keys, added = [], {}
    for ident in idents:
        k = find_paper(ident, papers)
        if k:
            keys.append(k)
            continue
        if not re.search(r"\d{4}\.\d{4,5}|10\.\d{4,9}/", ident):
            notes.append(f"Could not interpret “{ident}” as a paper key, arXiv ID or DOI; left out.")
            continue
        e = lookup_paper(ident)
        if e.pop("lookup_error", None) or not e.get("title"):
            notes.append(f"Could not fetch details for {ident}; please fill in title, authors and year by hand.")
            e["title"] = e.get("title") or "(title to fill in)"
            e["authors"] = e.get("authors") or ["(authors to fill in)"]
            e["year"] = e.get("year") or dt.date.today().year
        e["tags"] = tags or []
        e["summary"] = summary or ""
        clean = {k2: v for k2, v in e.items() if v not in (None, [], "")}
        k = paper_key(clean, {**papers, **added})
        added[k] = clean
        papers[k] = clean
        keys.append(k)
    if added:
        with open(ROOT / "papers.yaml", "a", encoding="utf-8") as f:
            f.write("\n" + yaml.safe_dump(added, sort_keys=False, allow_unicode=True, width=100))
    return list(dict.fromkeys(keys)), list(added)


# ---------- handlers ----------

def handle_result(f, issue, data, notes):
    title = need(f, "Title")
    kind = "open-question" if f.get("Kind") == "Open question" else "result"
    statement = need(f, "Statement")
    tags, unknown = map_tags(f.get("Topics", ""), data["tags"], data["tag_aliases"])
    if unknown:
        notes.append("Unknown topics left out: " + ", ".join(unknown) + ". A moderator can add them to tags.yaml (as a topic or as an alias of one).")
    keys, new = add_papers(split_list(f.get("Papers that establish it", "")), data["papers"], notes)
    rel, new_rel = add_papers(split_list(f.get("Related papers", "")), data["papers"], notes)
    rel = [k for k in rel if k not in keys]
    new = new + [k for k in new_rel if k not in new]
    rid = D.next_result_id(data["results"])
    meta = {
        "id": rid, "title": title, "kind": kind, "tags": tags, "papers": keys,
        "added": issue["date"], "added_by": issue["user"], "source": f.get("Where does this result come from?", ""),
        "submitted_in": issue["url"],
        "status": {k: None for k in D.STATUS_KEYS}, "expositions": [],
    }
    if rel:
        meta["related"] = rel
    write_result(result_path(rid), meta, statement)
    return f"Add {rid}: {title}", f"Adds result **{rid}**: {title}." + (f" Adds papers: {', '.join(new)}." if new else "")


def handle_ai(f, issue, data, notes):
    rid_raw = f.get("Result ID", "").strip()
    hx_raw = f.get("Hexagon ID or link", "").strip()
    hx, hxmeta = None, {}
    transcript = f.get("Link to the full transcript", "").strip()
    if hx_raw:
        m = re.search(r"(\d{4}\.\d{4,5}(?:v\d+)?)", hx_raw)
        if not m:
            raise FormError(f"“{hx_raw}” doesn't look like a Hexagon ID (they look like 2612.00223v1).")
        hx = m.group(1)
        hxmeta = lookup_hexagon(hx)
    elif not transcript:
        raise FormError("Give either a Hexagon ID or a link to the transcript; the output itself is not pasted into the site.")
    elif not transcript.startswith(("http://", "https://")):
        raise FormError(f"The transcript link should start with https:// (got “{transcript}”).")
        if not hxmeta:
            notes.append(f"Could not fetch details for hexagon:{hx}; check the title, prompter and date by hand.")
    summary = (f.get("One-sentence summary", "").strip() or hxmeta.get("title")
               or (f"See hexagon:{hx}." if hx else need(f, "One-sentence summary")))
    if rid_raw:
        rid = norm_rid(rid_raw)
        if rid not in data["results"]:
            raise FormError(f"There is no result {rid} on the site.")
        created = ""
    else:
        title = (f.get("Title for a new result", "").strip() or hxmeta.get("title")
                 or (f"Result from hexagon:{hx} (title to fill in)" if hx else need(f, "Title for a new result")))
        rid = D.next_result_id(data["results"])
        meta = {
            "id": rid, "title": title, "kind": "result", "tags": [], "papers": [],
            "added": issue["date"], "added_by": issue["user"], "source": "AI output",
            "submitted_in": issue["url"],
            "status": {k: None for k in D.STATUS_KEYS}, "expositions": [],
        }
        write_result(result_path(rid), meta, summary + "\n\n*Statement to be written by a person; see the AI output below.*")
        created = f" Creates new result **{rid}**: {title}."
    date_raw = f.get("Date of the output", "").strip()
    date = D.as_date(date_raw) if date_raw else hxmeta.get("date") or (issue["date"] if hx else D.as_date(need(f, "Date of the output")))
    prompter = (f.get("Prompter", "").strip() or ", ".join(hxmeta.get("authors") or [])
                or (issue["user"] if hx else need(f, "Prompter")))
    out_dir = ROOT / "ai-outputs" / rid
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"{date.isoformat()}-{slug(prompter)}.md"
    n = 2
    while p.exists():
        p = out_dir / f"{date.isoformat()}-{slug(prompter)}-{n}.md"
        n += 1
    meta = {
        "result": rid, "hexagon": hx, "title": hxmeta.get("title"), "prompter": prompter,
        "model": f.get("Model", "").strip() or (None if hx else need(f, "Model")), "date": date,
        "transcript_url": transcript or None, "summary": summary,
        "submitted_by": issue["user"], "submitted_in": issue["url"],
    }
    meta = {k: v for k, v in meta.items() if v is not None}
    p.write_text(D.dump_front_matter(meta, ""), encoding="utf-8")
    what = f"hexagon:{hx}" if hx else "an AI output"
    return f"AI output for {rid} ({prompter})", f"Attaches {what} by {prompter} to **{rid}**.{created}"


def handle_exposition(f, issue, data, notes):
    rids = [norm_rid(x) for x in split_list(need(f, "Result ID(s)"))]
    entry = {"title": need(f, "Title"), "authors": need(f, "Authors"), "url": need(f, "Link")}
    if f.get("Date"):
        entry["date"] = D.as_date(f["Date"].strip())
    entry["added_by"] = issue["user"]
    for rid in rids:
        p, meta, body = read_result(rid)
        exps = meta.get("expositions") or []
        if any(e.get("url") == entry["url"] for e in exps):
            notes.append(f"{rid} already lists this link; not added twice.")
            continue
        meta["expositions"] = exps + [entry]
        write_result(p, meta, body)
    return f"Exposition: {entry['title']}", f"Adds the exposition “{entry['title']}” by {entry['authors']} to {', '.join(rids)}."


def handle_paper(f, issue, data, notes):
    ident = need(f, "arXiv ID or DOI")
    if find_paper(ident, data["papers"]):
        raise FormError(f"{ident} is already in the bibliography as “{find_paper(ident, data['papers'])}”.")
    tags, unknown = map_tags(f.get("Topics", ""), data["tags"], data["tag_aliases"])
    if unknown:
        notes.append("Unknown topics left out: " + ", ".join(unknown) + ". A moderator can add them to tags.yaml (as a topic or as an alias of one).")
    keys, _ = add_papers([ident], data["papers"], notes, summary=need(f, "Summary"), tags=tags)
    if not keys:
        raise FormError(f"Could not read “{ident}” as an arXiv ID or DOI.")
    key = keys[0]
    rids = [norm_rid(x) for x in split_list(f.get("Results it establishes", ""))]
    for rid in rids:
        p, meta, body = read_result(rid)
        if key not in (meta.get("papers") or []):
            meta["papers"] = (meta.get("papers") or []) + [key]
            meta["related"] = [k for k in (meta.get("related") or []) if k != key]
            if not meta["related"]:
                meta.pop("related")
            write_result(p, meta, body)
    rel_ids = [norm_rid(x) for x in split_list(f.get("Results it relates to", "")) if norm_rid(x) not in rids]
    for rid in rel_ids:
        p, meta, body = read_result(rid)
        if key not in (meta.get("related") or []) and key not in (meta.get("papers") or []):
            meta["related"] = (meta.get("related") or []) + [key]
            write_result(p, meta, body)
    title = data["papers"][key]["title"]
    msg = f"Adds **{key}**: {title}."
    if rids: msg += f" Establishes {', '.join(rids)}."
    if rel_ids: msg += f" Related to {', '.join(rel_ids)}."
    return f"Paper: {title}", msg


def handle_prove2me(f, issue, data, notes):
    rid = norm_rid(need(f, "Result ID"))
    raw = f.get("Prove2Me link") or f.get("Prove2Me mission link") or ""
    if not raw.strip():
        raise FormError("Please give the Prove2Me mission or campaign link.")
    url = raw.split("?")[0].split("#")[0].strip()
    kind = D.prove2me_kind(url)
    if not kind:
        raise FormError(f"“{url}” is not a Prove2Me mission or campaign page (they look like "
                        "https://prove2.me/missions/Mission_Name or https://prove2.me/campaigns/name).")
    p, meta, body = read_result(rid)
    links = meta.get("prove2me") or []
    if any(str(m.get("url", "")).rstrip("/") == url.rstrip("/") for m in links):
        raise FormError(f"{rid} already links this {kind}.")
    entry = {"kind": kind, "url": url, "by": (f.get("Your name") or "").strip() or issue["user"], "date": issue["date"]}
    if f.get("Note"):
        entry["note"] = re.sub(r"\s+", " ", f["Note"]).strip()
    entry["source"] = issue["url"]
    links.append(entry)
    meta["prove2me"] = links
    write_result(p, meta, body)
    name = url.rstrip("/").rsplit("/", 1)[-1].replace("_", " ").replace("-", " ")
    return f"{rid}: Prove2Me {kind} {name}", f"Links the Prove2Me {kind} [{name}]({url}) to **{rid}**."


def handle_status(f, issue, data, notes):
    if f.get("Prove2Me link") or f.get("Prove2Me mission link"):
        return handle_prove2me(f, issue, data, notes)
    rid = norm_rid(need(f, "Result ID"))
    p, meta, body = read_result(rid)
    by = (f.get("Formalised by") or "").strip()
    url = (f.get("Link") or "").strip()
    completes = bool(re.search(r"-\s*\[[xX]\]", f.get("Complete?", "")))
    if f.get("What was formalised?"):  # the older form
        proved = "proof" in f["What was formalised?"].lower()
        covers = re.sub(r"\s+", " ", f.get("Note") or "").strip() or ("Proof" if proved else "Statement")
        note = ""
    else:
        proved = (f.get("Proved?") or "").lower().startswith("proved")
        covers = re.sub(r"\s+", " ", f.get("What it covers") or "").strip()
        note = re.sub(r"\s+", " ", f.get("Note") or "").strip()
    lean = meta.get("lean") or {}
    items = lean.get("items") or []
    added = None
    if url:
        if not url.startswith(("https://", "http://")):
            raise FormError("The link should be a web address, ideally a permalink to the Lean declaration.")
        if not by:
            raise FormError("Please say who formalised it.")
        if not covers:
            raise FormError("Please say in a line or two what the Lean result covers.")
        added = {"covers": covers, "url": url}
        if f.get("Declaration names"):
            added["names"] = re.sub(r"\s+", " ", f["Declaration names"]).strip()
        added.update({"proved": proved, "by": by, "date": issue["date"]})
        if note:
            added["note"] = note
        added["source"] = issue["url"]
        items.append(added)
    elif not completes:
        raise FormError("Please give a link to the Lean code, or tick the box if this completes the formalisation.")
    if completes:
        if not any(it.get("proved") for it in items) and not meta.get("status", {}).get("lean_proof"):
            raise FormError("A formalisation can only be complete once at least one Lean result is proved.")
        lean["complete"] = True
        notes.append(f"The submitter marks the formalisation of {rid} as **complete**. "
                     "Moderator: check that the Lean results cover the whole statement on the page before merging.")
    lean["items"] = items
    meta["lean"] = {"complete": bool(lean.get("complete")), "items": items}
    write_result(p, meta, body)
    parts = []
    if added:
        parts.append(("a proved Lean result" if proved else "a Lean statement") + f" by {by}")
    if completes:
        parts.append("marks the formalisation complete")
    title = f"{rid}: Lean, " + " and ".join(parts)
    return title, f"Records on **{rid}**: " + "; ".join(parts) + "."


HANDLERS = {
    "submission:result": handle_result,
    "submission:ai-output": handle_ai,
    "submission:exposition": handle_exposition,
    "submission:paper": handle_paper,
    "submission:status": handle_status,
}


def set_output(name, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        print(f"[{name}]\n{value}\n")
        return
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"{name}<<__EOF__\n{value}\n__EOF__\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--event", default=os.environ.get("GITHUB_EVENT_PATH"))
    a = ap.parse_args()
    ev = json.load(open(a.event, encoding="utf-8"))
    iss = ev["issue"]
    labels = [l["name"] for l in iss.get("labels", [])]
    kind = next((l for l in labels if l in HANDLERS), None)
    issue = {
        "user": iss["user"]["login"],
        "url": iss["html_url"],
        "number": iss["number"],
        "date": dt.date.fromisoformat(iss["created_at"][:10]),
    }
    notes = []
    try:
        if not kind:
            raise FormError("This issue has no submission label, so there is nothing to convert.")
        title, summary = HANDLERS[kind](parse_form(iss.get("body", "")), issue, load(), notes)
        errs = D.check(load())
        if errs:
            notes += ["Validation: " + e for e in errs]
    except (FormError, D.DataError, ValueError) as e:
        set_output("ok", "false")
        set_output("error", str(e))
        print(f"Form could not be converted: {e}", file=sys.stderr)
        return
    body = (f"{summary}\n\nFrom #{issue['number']}, submitted by @{issue['user']}. Closes #{issue['number']}.\n\n"
            "Moderator checklist: in scope · not already known in the literature · described accurately · names and links right. "
            "(Moderators do not certify the mathematics.)")
    if notes:
        body += "\n\n**Notes for the moderator**\n" + "\n".join(f"- {n}" for n in notes)
    set_output("ok", "true")
    set_output("title", title)
    set_output("body", body)
    print(title)
    print(body)


if __name__ == "__main__":
    main()
