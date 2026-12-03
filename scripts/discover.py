#!/usr/bin/env python3
"""
discover.py — monthly discovery of new fair-clustering papers.

Scans arXiv + DBLP for candidate papers, filters to genuine fair-clustering
work, removes anything already in data/papers.json, auto-tags the survivors
with heuristic fairness-notion / work-nature labels, and APPENDS them to
data/papers.json with status="pending-review".

The GitHub Actions workflow commits the result to main. Pending papers show up
only in the site's admin "Review new papers" queue, where each is accepted
(published + queued for the survey) or rejected (removed + blacklisted).

No third-party packages — urllib + xml/json from the stdlib only.
Run locally with:  python scripts/discover.py
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from fc_lib import (
    load_papers, save_papers, existing_title_index, normalize_title,
    new_record, is_fair_clustering, load_blacklist, find_near_duplicate,
)

UA = {"User-Agent": "fair-clustering-repo-bot/1.0 (+https://github.com/vakiliana/alg-fair-cluster-repo)"}

# Search queries — broad enough to catch new work, the relevance gate trims noise.
ARXIV_QUERIES = [
    'all:"fair clustering"',
    'all:"fairness" AND all:"clustering"',
    'all:"socially fair" AND all:"clustering"',
    'all:"individual fairness" AND all:"clustering"',
]

ARXIV_MAX = 60
DBLP_MAX = 200


DBLP_SUFFIX = re.compile(r"\s+\d{4}$")
ARXIV_ID = re.compile(r"(\d{4}\.\d{4,5})(?:v\d+)?")


def arxiv_base(s):
    """'http://arxiv.org/abs/2609.07974v3' -> '2609.07974' (None if no arXiv id)."""
    s = s or ""
    # Only trust the pattern on arXiv URLs/DOIs or a bare id: DOIs such as
    # 10.1016/J.INS.2026.124320 would otherwise look like arXiv ids.
    if "arxiv" not in s.lower() and not ARXIV_ID.fullmatch(s):
        return None
    m = ARXIV_ID.search(s)
    return m.group(1) if m else None


def fetch(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


# --------------------------------------------------------------------------
# arXiv  (Atom API)
# --------------------------------------------------------------------------
def search_arxiv():
    out, ok = [], 0
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for q in ARXIV_QUERIES:
        url = ("http://export.arxiv.org/api/query?search_query="
               + urllib.parse.quote(q)
               + f"&start=0&max_results={ARXIV_MAX}&sortBy=submittedDate&sortOrder=descending")
        try:
            xml = fetch(url)
        except Exception as e:
            print(f"  arXiv query failed ({q}): {e}", file=sys.stderr)
            continue
        try:
            root = ET.fromstring(xml)
        except ET.ParseError as e:
            print(f"  arXiv returned unparseable XML ({q}): {e}", file=sys.stderr)
            continue
        ok += 1
        for e in root.findall("a:entry", ns):
            title = " ".join((e.find("a:title", ns).text or "").split())
            summary = " ".join((e.find("a:summary", ns).text or "").split())
            if not is_fair_clustering(title, summary):
                continue
            arxiv_url = e.find("a:id", ns).text or ""
            arxiv_id = arxiv_url.rstrip("/").split("/")[-1]
            pdf = ""
            for link in e.findall("a:link", ns):
                if link.get("title") == "pdf":
                    pdf = link.get("href", "")
            authors = ", ".join((a.find("a:name", ns).text or "") for a in e.findall("a:author", ns))
            published = e.find("a:published", ns)
            year = int(published.text[:4]) if published is not None and published.text else None
            out.append(dict(id=arxiv_id, title=title, authors=authors, year=year,
                            venue="arXiv", link=arxiv_url, pdf=pdf, bib_link=""))
        time.sleep(3)  # be polite to arXiv
    return out if ok else None


# --------------------------------------------------------------------------
# DBLP  (SPARQL endpoint)
# --------------------------------------------------------------------------
# dblp.org's search API (/search/publ/api) now sits behind a bot challenge and
# returns an HTML page instead of JSON, so we query DBLP's public SPARQL
# endpoint instead. Records keep the same dblp.org/rec/<key> identifiers.
DBLP_SPARQL = "https://sparql.dblp.org/sparql"
DBLP_QUERY = """PREFIX dblp: <https://dblp.org/rdf/schema#>
SELECT ?pub ?title ?year ?venue ?ee
       (GROUP_CONCAT(CONCAT(STR(?ord), "|", ?aname); separator="\\t") AS ?authors)
WHERE {
  ?pub dblp:title ?title ; dblp:yearOfPublication ?year .
  FILTER(?year >= "%(since)d"^^<http://www.w3.org/2001/XMLSchema#gYear>)
  FILTER(CONTAINS(LCASE(?title), "fair") && CONTAINS(LCASE(?title), "cluster"))
  OPTIONAL { ?pub dblp:publishedIn ?venue }
  OPTIONAL { ?pub dblp:primaryDocumentPage ?ee }
  OPTIONAL { ?pub dblp:hasSignature ?sig .
             ?sig dblp:signatureOrdinal ?ord ; dblp:signatureDblpName ?aname }
}
GROUP BY ?pub ?title ?year ?venue ?ee
ORDER BY DESC(?year)
LIMIT %(limit)d"""


def search_dblp():
    since = datetime.date.today().year - 1
    query = DBLP_QUERY % {"since": since, "limit": DBLP_MAX}
    url = DBLP_SPARQL + "?" + urllib.parse.urlencode({"query": query})
    req = urllib.request.Request(
        url, headers={**UA, "Accept": "application/sparql-results+json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        print(f"  DBLP SPARQL query failed: {e}", file=sys.stderr)
        return None
    out = []
    for row in data.get("results", {}).get("bindings", []):
        v = {k: b.get("value", "") for k, b in row.items()}
        title = " ".join(v.get("title", "").rstrip(".").split())
        if not is_fair_clustering(title):
            continue
        signed = []
        for s in filter(None, v.get("authors", "").split("\t")):
            ord_, _, name = s.partition("|")
            signed.append((int(ord_) if ord_.isdigit() else 0, name))
        # Drop DBLP homonym suffixes ("Peng Zhang 0008" -> "Peng Zhang"); left in,
        # they also break the surname-based record id ("unknown2026...").
        authors = ", ".join(DBLP_SUFFIX.sub("", name) for _, name in sorted(signed))
        year = int(v["year"][:4]) if v.get("year", "")[:4].isdigit() else None
        pub = v.get("pub", "")             # https://dblp.org/rec/conf/nips/Foo24
        key = pub.split("/rec/", 1)[1] if "/rec/" in pub else ""
        short = key.split("/")[-1] if key else normalize_title(title)[:32]
        out.append(dict(id=short, title=title, authors=authors, year=year,
                        venue=v.get("venue", ""), link=v.get("ee", ""),
                        pdf="", bib_link=pub if key else ""))
    return out


def main():
    papers = load_papers()
    seen = existing_title_index(papers)
    blacklist = load_blacklist()
    today = datetime.date.today().isoformat()

    candidates, failed = [], []
    for name, search in (("arXiv", search_arxiv), ("DBLP", search_dblp)):
        found = search()
        if found is None:
            failed.append(name)
            # Surface as a warning annotation on the Actions run.
            print(f"::warning::{name} search failed entirely; no candidates from {name} this run.")
            continue
        print(f"  {name}: {len(found)} relevant candidate(s).")
        candidates += found
    print(f"Fetched {len(candidates)} raw candidates from arXiv + DBLP.")
    if len(failed) == 2:
        sys.exit("Every source failed; nothing scanned.")

    added, blocked, dup_flagged = [], [], []
    local_seen = set(seen.keys())
    # arXiv ids without version: a retitled preprint (new version, new title)
    # is still the same paper and must not be queued again.
    seen_arxiv = {a for p in papers
                  for a in (arxiv_base(p.get("id")), arxiv_base(p.get("link")), arxiv_base(p.get("pdf"))) if a}
    for c in candidates:
        nt = normalize_title(c["title"])
        if not nt or nt in local_seen:
            continue
        ax = arxiv_base(c.get("link")) or arxiv_base(c.get("id"))
        if ax and ax in seen_arxiv:
            continue
        # Skip anything an admin previously removed (blacklist).
        if c.get("id") in blacklist["ids"] or nt in blacklist["titles"]:
            blocked.append(c["title"])
            continue
        local_seen.add(nt)
        if ax:
            seen_arxiv.add(ax)
        # Near-duplicate check against the existing database.
        dup, sim = find_near_duplicate(c["title"], papers, threshold=0.8)
        dup_of = ""
        if dup and sim < 1.0:
            dup_of = f"{dup.get('id','')} — {dup.get('title','')}"
            dup_flagged.append((c["title"], dup.get("title", ""), sim))
        rec = new_record(c["title"], id=c["id"], authors=c["authors"], year=c["year"],
                         venue=c["venue"], link=c["link"], pdf=c["pdf"],
                         bib_link=c["bib_link"], added=today, status="pending-review",
                         possible_duplicate_of=dup_of)
        # Keep gscholar-style ids unique across the database.
        existing_ids = {p.get("id") for p in papers}
        if rec["id"] in existing_ids:
            for suf in "abcdefgh":
                if rec["id"] + suf not in existing_ids:
                    rec["id"] += suf
                    break
        papers.append(rec)
        added.append(rec)

    if blocked:
        print(f"Skipped {len(blocked)} blacklisted (previously-removed) candidate(s).")

    if not added:
        print("No new fair-clustering papers found. Nothing to do.")
        # Signal "no changes" to the workflow.
        with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as gh:
            gh.write("changed=false\n")
        return


    save_papers(papers)
    print(f"Added {len(added)} candidate(s):")
    lines = [f"- **{r['title']}** ({r['venue'] or '?'} {r['year'] or ''}) — "
             f"`{r['fairness_notion']}`" for r in added]
    print("\n".join(lines))

    # Hand a Markdown summary + change flag to the workflow for the PR body.
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as gh:
        gh.write("changed=true\n")
        gh.write(f"count={len(added)}\n")
    with open("discovery_summary.md", "w", encoding="utf-8") as f:
        f.write(f"### {len(added)} new fair-clustering candidate(s)\n\n")
        f.write("Review each entry below, refine its **fairness notion** / **work nature** tags, "
                "optionally add Definition / Contribution / Open-problems notes, delete anything "
                "off-topic, then merge.\n\n")
        f.write("\n".join(lines) + "\n")
        if dup_flagged:
            f.write(f"\n### ⚠️ Possible duplicates ({len(dup_flagged)})\n\n")
            f.write("These candidates closely match a paper already in the database. Check before "
                    "merging — delete the block if it's the same paper (each carries a "
                    "`possible_duplicate_of` field).\n\n")
            f.write("| similarity | candidate | existing paper |\n|---:|---|---|\n")
            for cand, exist, sim in dup_flagged:
                f.write(f"| {int(sim*100)}% | {cand[:70]} | {exist[:70]} |\n")
        if blocked:
            f.write(f"\n_Skipped {len(blocked)} previously-removed (blacklisted) candidate(s)._\n")


if __name__ == "__main__":
    main()
