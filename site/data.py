"""Load and check the repository's data: results, papers, tags, AI outputs, notices.

Used by build.py (to make the site), validate.py (to check pull requests) and
scripts/form_to_file.py (to turn issue forms into files).
"""
import datetime as dt
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
RESULT_ID = re.compile(r"^R-\d{3,}$")
HEXAGON_ID = re.compile(r"^\d{4}\.\d{4,5}(v\d+)?$")
HEXAGON_URL = "https://hexagonmath.org/"
# A Prove2Me mission or campaign page, e.g. https://prove2.me/missions/Weak_Goldbach_Conjecture
# or https://prove2.me/campaigns/perfect-cds-exponent
PROVE2ME_LINK = re.compile(r"^https://(?:beta\.)?prove2\.me/(missions|campaigns)/[^\s?#/]+/?$")
PROVE2ME_KINDS = {"missions": "mission", "campaigns": "campaign"}


def prove2me_kind(url):
    """'mission' or 'campaign' for a Prove2Me link, else None."""
    m = PROVE2ME_LINK.match(str(url or ""))
    return PROVE2ME_KINDS[m.group(1)] if m else None
STATUS_KEYS = ["lean_statement", "lean_proof"]
# Status keys used by earlier versions of the site. Still accepted in files, but ignored.
RETIRED_STATUS_KEYS = {"human_checked", "literature_checked"}
# Lean formalisations live in a `lean:` block: {complete: bool, items: [...]}. The older
# status.lean_statement / status.lean_proof entries are still read, as one item each.
LEAN_ITEM_KEYS = {"covers", "url", "names", "proved", "by", "date", "review", "note", "source"}


def lean_items(r):
    """All Lean items of a result, the legacy status entries included."""
    lean = r.get("lean") or {}
    items = [dict(i) for i in (lean.get("items") or []) if isinstance(i, dict)]
    st = r.get("status") or {}
    for k, proved in (("lean_statement", False), ("lean_proof", True)):
        e = st.get(k)
        if isinstance(e, dict):
            items.append({"covers": e.get("note") or ("Proof" if proved else "Statement"), "url": e.get("url"),
                          "proved": proved, "by": e.get("by"), "date": e.get("date"), "legacy": True})
    return items


def lean_state(r):
    """'complete', 'partial' or None."""
    items = lean_items(r)
    if not items:
        return None
    if (r.get("lean") or {}).get("complete") and any(i.get("proved") for i in items):
        return "complete"
    return "partial"
KINDS = {"result", "open-question"}
# What became of an open question (conjecture). Only used with kind: open-question.
OUTCOMES = {"open", "proven", "disproven"}


class DataError(Exception):
    pass


def split_front_matter(text, path):
    m = re.match(r"^---[ \t]*\n(.*?)\n---[ \t]*(?:\n(.*))?$", text, re.S)
    if not m:
        raise DataError(f"{path}: file must start with a metadata block between two '---' lines")
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as e:
        raise DataError(f"{path}: metadata block is not valid YAML ({e})")
    return meta, (m.group(2) or "").strip()


def dump_front_matter(meta, body):
    head = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=100)
    return f"---\n{head}---\n{body.rstrip()}\n"


def as_date(v):
    if v in (None, ""):
        return None
    if isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(str(v))


def load_yaml(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def tag_name(s):
    """Normalise a topic name for matching: ignore capitals, $ signs, and whether words are
    joined by spaces, hyphens, underscores or slashes ("f-routing" = "f routing" = "$f$-Routing")."""
    s = str(s).lower().replace("$", "")
    return re.sub(r"[\s\-_/]+", " ", s).strip()


def load_tags(path):
    """Read tags.yaml. Each entry is either `key: Label` or
    `key: {label: Label, aliases: [other name, ...]}`.
    Returns (labels, aliases, clashes): labels maps key -> label; aliases maps every
    normalised key, label and alias -> key, so that "CDS", "cds" and
    "conditional disclosure of secrets" can all mean the same topic; clashes lists
    names given to two different topics."""
    raw = load_yaml(path)
    labels, aliases, clashes = {}, {}, []
    for key, v in raw.items():
        key = str(key)
        if isinstance(v, dict):
            label = str(v.get("label") or key)
            names = [str(a) for a in (v.get("aliases") or [])]
        else:
            label, names = str(v), []
        labels[key] = label
        for name in [key, label, *names]:
            n = tag_name(name)
            if n in aliases and aliases[n] != key:
                clashes.append(f"tags.yaml: “{name}” is a name of both '{aliases[n]}' and '{key}'")
            aliases.setdefault(n, key)
    return labels, aliases, clashes


def canonical_tags(values, aliases):
    """Map each tag to its key (case and aliases ignored); unknown tags are kept as typed."""
    out = []
    for t in values or []:
        k = aliases.get(tag_name(t), t)
        if k not in out:
            out.append(k)
    return out


def load_results(dirs):
    results = {}
    for d in dirs:
        for p in sorted(Path(d).glob("R-*.md")):
            meta, body = split_front_matter(p.read_text(encoding="utf-8"), p)
            meta["_path"] = p
            meta["_body"] = body
            rid = meta.get("id")
            if rid in results:
                raise DataError(f"{p}: duplicate result id {rid}")
            results[rid] = meta
    return results


def load_ai_outputs(dirs):
    outs = []
    for d in dirs:
        for p in sorted(Path(d).glob("R-*/*.md")):
            meta, body = split_front_matter(p.read_text(encoding="utf-8"), p)
            meta["_path"] = p
            meta["_body"] = body
            meta.setdefault("result", p.parent.name)
            outs.append(meta)
    return outs


def load_notices(path):
    if not path or not Path(path).exists():
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_all(include_examples=False, notices_path=None):
    rdirs = [ROOT / "results"] + ([ROOT / "examples" / "results"] if include_examples else [])
    adirs = [ROOT / "ai-outputs"] + ([ROOT / "examples" / "ai-outputs"] if include_examples else [])
    tag_labels, tag_aliases, tag_clashes = load_tags(ROOT / "tags.yaml")
    data = {
        "site": load_yaml(ROOT / "site.yaml"),
        "tags": tag_labels,
        "tag_aliases": tag_aliases,
        "tag_clashes": tag_clashes,
        "papers": load_yaml(ROOT / "papers.yaml"),
        "results": load_results(rdirs),
        "ai_outputs": load_ai_outputs(adirs),
        "notices": load_notices(notices_path),
    }
    for r in data["results"].values():
        if r.get("tags"):
            r["tags"] = canonical_tags(r["tags"], tag_aliases)
    for p in data["papers"].values():
        if p.get("tags"):
            p["tags"] = canonical_tags(p["tags"], tag_aliases)
    return data


def check(data):
    """Return a list of human-readable problems (empty list = all good)."""
    errs = list(data.get("tag_clashes") or [])
    tags, papers, results = data["tags"], data["papers"], data["results"]
    for key, p in papers.items():
        where = f"papers.yaml: {key}"
        if not re.fullmatch(r"[a-z0-9-]+", str(key)):
            errs.append(f"{where}: key should be lowercase letters, digits and hyphens")
        for f in ("title", "authors", "year", "url"):
            if not p.get(f):
                errs.append(f"{where}: missing '{f}'")
        if p.get("url") and not str(p["url"]).startswith(("http://", "https://")):
            errs.append(f"{where}: url should start with https://")
        if p.get("eprint") and not re.fullmatch(r"\d{4}/\d{1,5}", str(p["eprint"])):
            errs.append(f"{where}: eprint should look like 2014/118 (IACR Cryptology ePrint Archive)")
        for t in p.get("tags", []):
            if t not in tags:
                errs.append(f"{where}: unknown tag '{t}' (add it to tags.yaml)")
    for rid, r in results.items():
        where = str(Path(r["_path"]).relative_to(ROOT))
        if not rid or not RESULT_ID.match(str(rid)):
            errs.append(f"{where}: id must look like R-001")
        elif Path(r["_path"]).stem != rid:
            errs.append(f"{where}: file name must match id {rid}")
        if not r.get("title"):
            errs.append(f"{where}: missing title")
        if r.get("kind", "result") not in KINDS:
            errs.append(f"{where}: kind must be one of {sorted(KINDS)}")
        if not r["_body"]:
            errs.append(f"{where}: the statement (text below the metadata) is empty")
        if r.get("outcome") is not None:
            if r.get("kind", "result") != "open-question":
                errs.append(f"{where}: 'outcome' is only for entries with kind: open-question")
            elif r["outcome"] not in OUTCOMES:
                errs.append(f"{where}: outcome must be one of {sorted(OUTCOMES)} (got {r['outcome']!r})")
        for t in r.get("tags", []) or []:
            if t not in tags:
                errs.append(f"{where}: unknown tag '{t}' (add it to tags.yaml)")
        for k in r.get("papers", []) or []:
            if k not in papers:
                errs.append(f"{where}: unknown paper key '{k}' (add it to papers.yaml)")
        rel = r.get("related", []) or []
        if not isinstance(rel, list):
            errs.append(f"{where}: related should be a list of paper keys")
            rel = []
        for k in rel:
            if k not in papers:
                errs.append(f"{where}: unknown related paper key '{k}' (add it to papers.yaml)")
            elif k in (r.get("papers") or []):
                errs.append(f"{where}: '{k}' is listed both as establishing and as related; keep one")
        for k in re.findall(r"\[@([a-z0-9-]+)\]", r["_body"]):
            if k not in papers:
                errs.append(f"{where}: citation [@{k}] is not in papers.yaml")
        for k in re.findall(r"\]\((R-\d{3,})\)", r["_body"]):
            if k not in results:
                errs.append(f"{where}: link to unknown result {k}")
        st = r.get("status") or {}
        for k in st:
            if k not in STATUS_KEYS and k not in RETIRED_STATUS_KEYS:
                errs.append(f"{where}: unknown status '{k}' (allowed: {', '.join(STATUS_KEYS)})")
        for k in STATUS_KEYS:
            v = st.get(k)
            if v is None:
                continue
            if not isinstance(v, dict) or not v.get("by") or not v.get("date"):
                errs.append(f"{where}: status '{k}' needs 'by' (who) and 'date'")
            else:
                try:
                    as_date(v["date"])
                except ValueError:
                    errs.append(f"{where}: status '{k}' has a bad date (use YYYY-MM-DD)")
        lean = r.get("lean")
        if lean is not None:
            if not isinstance(lean, dict):
                errs.append(f"{where}: lean should be a block with 'items' (and optionally 'complete: true')")
                lean = {}
            for k in lean:
                if k not in ("complete", "items"):
                    errs.append(f"{where}: lean has an unknown field '{k}' (allowed: complete, items)")
            items = lean.get("items") or []
            if not isinstance(items, list):
                errs.append(f"{where}: lean.items should be a list")
                items = []
            for i, it in enumerate(items):
                w = f"{where}: Lean item #{i + 1}"
                if not isinstance(it, dict):
                    errs.append(f"{w} should be a block of fields"); continue
                for k in it:
                    if k not in LEAN_ITEM_KEYS:
                        errs.append(f"{w} has an unknown field '{k}' (allowed: {', '.join(sorted(LEAN_ITEM_KEYS))})")
                for k in ("covers", "url", "by", "date"):
                    if not it.get(k):
                        errs.append(f"{w} needs '{k}'")
                if "proved" in it and not isinstance(it["proved"], bool):
                    errs.append(f"{w}: 'proved' should be true or false")
                if it.get("url") and not str(it["url"]).startswith(("https://", "http://")):
                    errs.append(f"{w}: 'url' should be a web link")
                if it.get("date"):
                    try:
                        as_date(it["date"])
                    except ValueError:
                        errs.append(f"{w} has a bad date (use YYYY-MM-DD)")
            if lean.get("complete") not in (None, True, False):
                errs.append(f"{where}: lean.complete should be true or false")
            if lean.get("complete") and not any(i.get("proved") for i in lean_items(r)):
                errs.append(f"{where}: lean.complete is set, but no Lean item is marked proved")
        p2m = r.get("prove2me") or []
        if not isinstance(p2m, list):
            errs.append(f"{where}: prove2me should be a list of links (each with a url)")
            p2m = []
        for i, m in enumerate(p2m):
            url = m.get("url") if isinstance(m, dict) else None
            if not url:
                errs.append(f"{where}: Prove2Me link #{i + 1} is missing 'url'")
            elif not prove2me_kind(url):
                errs.append(f"{where}: Prove2Me link #{i + 1} should be a mission or campaign page, like "
                            f"https://prove2.me/missions/Mission_Name or https://prove2.me/campaigns/name (got {url!r})")
            elif m.get("kind") and m["kind"] != prove2me_kind(url):
                errs.append(f"{where}: Prove2Me link #{i + 1} says kind '{m['kind']}' but the link is a "
                            f"{prove2me_kind(url)} page")
            if isinstance(m, dict) and m.get("date"):
                try:
                    as_date(m["date"])
                except ValueError:
                    errs.append(f"{where}: Prove2Me link #{i + 1} has a bad date (use YYYY-MM-DD)")
        for i, e in enumerate(r.get("expositions", []) or []):
            for f in ("title", "authors", "url"):
                if not e.get(f):
                    errs.append(f"{where}: exposition #{i + 1} is missing '{f}'")
    for a in data["ai_outputs"]:
        where = str(Path(a["_path"]).relative_to(ROOT))
        if a.get("result") not in results:
            errs.append(f"{where}: belongs to unknown result '{a.get('result')}'")
        hx = a.get("hexagon")
        if hx is not None and not HEXAGON_ID.match(str(hx)):
            errs.append(f"{where}: hexagon should be an ID like 2612.00223v1 (got {hx!r})")
        for f in ("prompter", "date") + (() if hx else ("model",)):
            if not a.get(f):
                errs.append(f"{where}: missing '{f}'")
        if not a["_body"] and not a.get("transcript_url") and not hx:
            errs.append(f"{where}: needs a hexagon ID or a transcript_url")
    return errs


def next_result_id(results):
    nums = [int(r[2:]) for r in results if r and RESULT_ID.match(r) and int(r[2:]) < 900]
    return f"R-{(max(nums) + 1 if nums else 1):03d}"
