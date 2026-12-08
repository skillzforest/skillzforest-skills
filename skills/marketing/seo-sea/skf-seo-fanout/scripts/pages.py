#!/usr/bin/env python3
"""Read the site's pages and find, for each fan-out query, the pages that come closest to answering it.

Usage:
    pages.py fetch --sitemap https://example.com/sitemap.xml --out RUN_DIR [--max 300] [--prefix /en/]
    pages.py fetch --urls urls.txt --out RUN_DIR
    pages.py match --dir RUN_DIR [--top 3]

fetch writes pages.csv (url, lang, title, description, h1, headings, words) and pages.jsonl (the same plus the
visible text). match reads queries.csv (from fanout.py summarize) and writes candidates.csv: for each query, the
best pages by word overlap, with the headings that matched. It is a shortlist for the agent, never a verdict: the
agent reads the page before saying a query is covered. Standard library only.
"""

import argparse
import csv
import gzip
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engines import SSL  # noqa: E402
from fanout import read_csv, write_csv  # noqa: E402

AGENT = "Mozilla/5.0 (compatible; skf-seo-fanout/0.1)"
SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "nav", "footer"}
STOP = set("""
a au aux avec ce ces dans de des du en et est il elle la le les leur mais ne ou par pas plus pour qu que qui sa se
ses son sur un une vos votre nous vous on y comment quel quelle quels quelles quoi est-ce faut peut sont etre avoir
the and for with what how which who why when where are can does your you our from into best top vs versus
of to in on is it as at by or an be this that these those do
""".split())


def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(request, timeout=30, context=SSL) as response:
        body = response.read()
        if response.headers.get("Content-Encoding") == "gzip" or url.endswith(".gz"):
            body = gzip.decompress(body)
        return body.decode(response.headers.get_content_charset() or "utf-8", "replace")


def sitemap_urls(url, limit, seen=None):
    """Every <loc> of a sitemap, following sitemap indexes."""
    seen = seen if seen is not None else set()
    if url in seen:
        return []
    seen.add(url)
    xml = get(url)
    locs = [loc.strip() for loc in re.findall(r"<loc>\s*([^<]+?)\s*</loc>", xml)]
    if "<sitemapindex" in xml:
        urls = []
        for child in locs:
            urls.extend(sitemap_urls(child, limit - len(urls), seen))
            if len(urls) >= limit:
                break
        return urls[:limit]
    return [u for u in locs if not re.search(r"\.(pdf|jpe?g|png|gif|webp|svg|zip|xml)$", u, re.I)][:limit]


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.description, self.lang = "", "", ""
        self.h1, self.headings, self.text = [], [], []
        self._skip, self._tag, self._buffer = 0, None, []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "html":
            self.lang = (attrs.get("lang") or "")[:2].lower()
        if tag == "meta" and (attrs.get("name") or "").lower() == "description":
            self.description = attrs.get("content") or ""
        if tag == "br":  # a line break separates words
            (self._buffer if self._tag else self.text).append(" ")
        if tag in SKIP_TAGS:
            self._skip += 1
        if tag in ("title", "h1", "h2", "h3"):
            self._tag, self._buffer = tag, []

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1
        if tag == self._tag:
            value = " ".join("".join(self._buffer).split())
            if tag == "title":
                self.title = value
            elif tag == "h1":
                self.h1.append(value)
            elif value:
                self.headings.append(value)
            self._tag = None

    def handle_data(self, data):
        if self._tag:
            self._buffer.append(data)
        if not self._skip and self._tag != "title":
            self.text.append(data)


def parse_page(url, html):
    parser = PageParser()
    parser.feed(html)
    text = " ".join(" ".join(parser.text).split())
    return {"url": url, "lang": parser.lang, "title": parser.title, "description": parser.description,
            "h1": " | ".join(parser.h1), "headings": " | ".join(parser.headings), "words": len(text.split()),
            "text": text}


def tokens(text):
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return {w for w in re.findall(r"[a-z0-9]+", text) if len(w) > 2 and w not in STOP}


def cmd_fetch(args):
    if args.sitemap:
        try:
            urls = sitemap_urls(args.sitemap, args.max)
        except Exception as exc:
            raise SystemExit(f"sitemap {args.sitemap}: {exc}") from None
    else:
        with open(args.urls, encoding="utf-8") as handle:
            urls = [line.strip() for line in handle if line.strip()][: args.max]
    if args.prefix:
        urls = [u for u in urls if urllib.parse.urlsplit(u).path.startswith(args.prefix)]
    os.makedirs(args.out, exist_ok=True)
    pages, failed = [], []
    for url in urls:
        try:
            pages.append(parse_page(url, get(url)))
        except Exception as exc:  # one broken page must not stop the reading
            failed.append({"url": url, "error": str(exc)[:200]})
    write_csv(os.path.join(args.out, "pages.csv"),
              ["url", "lang", "title", "description", "h1", "headings", "words"], pages)
    with open(os.path.join(args.out, "pages.jsonl"), "w", encoding="utf-8") as handle:
        for page in pages:
            handle.write(json.dumps(page, ensure_ascii=False) + "\n")
    print(json.dumps({"pages": len(pages), "failed": failed[:20]}, ensure_ascii=False, indent=2))


def match(queries, pages, top):
    prepared = []
    for page in pages:
        heads = page.get("title", "") + " " + page.get("h1", "") + " " + page.get("headings", "")
        prepared.append((page, tokens(page.get("text", "") + " " + heads), tokens(heads),
                         [h for h in page.get("headings", "").split(" | ") if h]))
    rows = []
    for query in queries:
        wanted = tokens(query["query"])
        if not wanted:
            continue
        scored = []
        for page, body, heads, headings in prepared:
            if query.get("langs") and page.get("lang") and page["lang"] not in query["langs"].split("|"):
                continue
            body_hits, head_hits = len(wanted & body), len(wanted & heads)
            if not body_hits:
                continue
            score = round((body_hits + head_hits) / (2 * len(wanted)), 2)
            close = [h for h in headings if tokens(h) & wanted][:3]
            scored.append((score, page["url"], close))
        scored.sort(key=lambda s: -s[0])
        best = scored[:top]
        rows.append({"query": query["query"], "answers": query.get("answers", ""), "langs": query.get("langs", ""),
                     "best_score": best[0][0] if best else 0,
                     "pages": " ; ".join(f"{u} ({s})" for s, u, _ in best),
                     "headings": " ; ".join(" | ".join(c) for _, _, c in best if c)})
    return rows


def cmd_match(args):
    queries = read_csv(os.path.join(args.dir, "queries.csv"))
    if not os.path.exists(os.path.join(args.dir, "pages.jsonl")):
        raise SystemExit(f"{args.dir}/pages.jsonl: run `pages.py fetch --out {args.dir}` first")
    with open(os.path.join(args.dir, "pages.jsonl"), encoding="utf-8") as handle:
        pages = [json.loads(line) for line in handle if line.strip()]
    rows = match(queries, pages, args.top)
    write_csv(os.path.join(args.dir, "candidates.csv"),
              ["query", "answers", "langs", "best_score", "pages", "headings"], rows)
    weak = sum(1 for r in rows if float(r["best_score"]) < 0.5)
    print(json.dumps({"queries": len(rows), "weakOrNoPage": weak}, indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch")
    source = fetch.add_mutually_exclusive_group(required=True)
    source.add_argument("--sitemap")
    source.add_argument("--urls")
    fetch.add_argument("--out", required=True)
    fetch.add_argument("--max", type=int, default=300)
    fetch.add_argument("--prefix")
    m = sub.add_parser("match")
    m.add_argument("--dir", required=True)
    m.add_argument("--top", type=int, default=3)
    args = parser.parse_args(argv)
    return {"fetch": cmd_fetch, "match": cmd_match}[args.command](args) or 0


if __name__ == "__main__":
    sys.exit(main())
