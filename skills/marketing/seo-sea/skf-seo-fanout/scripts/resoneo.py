#!/usr/bin/env python3
"""Parse the « Copy all data » report of Résoneo's « Search & fan-out capture » Chrome extension.

The report is plain text: a header (« Search & fan-out capture · ChatGPT report », « Copied on <date> »), then
sections opened by « ## <name> ». Inside a section, « key:<TAB>value » lines, tab-separated tables with a header
row, and free text (the « Response text » section). parse() turns one report into a dict; nothing is guessed: a
field the report does not hold stays empty.
"""

import datetime
import re

ENGINES = {"chatgpt": "chatgpt-app", "gemini": "gemini-app", "perplexity": "perplexity-app", "claude": "claude-app"}
FUNNEL = {"side panel": "panel", "under « more »": "more", "top section": "top", "lead citation": "lead",
          "opened & read": "opened"}


def _sections(text):
    sections, name, lines = {}, "_header", []
    for line in text.splitlines():
        if line.startswith("## "):
            sections[name] = lines
            name, lines = line[3:].strip().lower(), []
        else:
            lines.append(line)
    sections[name] = lines
    return sections


def _pairs(lines):
    """« key:<TAB>value » lines of a section, keys lowercased without the colon."""
    pairs = {}
    for line in lines:
        key, sep, value = line.partition("\t")
        if sep and key.strip().endswith(":"):
            pairs[key.strip()[:-1].strip().lower()] = value.strip()
    return pairs


def _table(lines, first_column):
    """The tab-separated table whose header row starts with first_column; short rows are padded."""
    rows, header = [], None
    for line in lines:
        cells = [c.strip() for c in line.split("\t")]
        if header is None:
            if cells and cells[0].lower() == first_column.lower():
                header = [c.lower() for c in cells]
            continue
        if not line.strip() or len(cells) < 2:
            break
        rows.append(dict(zip(header, cells + [""] * (len(header) - len(cells)))))
    return rows


def _int(value):
    match = re.search(r"-?\d+", value or "")
    return int(match.group()) if match else None


def _date(value):
    value = (value or "").strip()
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m/%d/%Y %H:%M:%S"):
        try:
            return datetime.datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _split(value):
    return [v.strip() for v in (value or "").split(",") if v.strip()]


def is_report(text):
    return text.lstrip().startswith("Search & fan-out capture")


def parse(text):
    if not is_report(text):
        raise ValueError("not a « Search & fan-out capture » report (« Copy all data » of the extension)")
    sections = _sections(text)
    header = sections.get("_header", [])
    first = header[0] if header else text.lstrip().splitlines()[0]
    app = re.search(r"·\s*(\w+)\s+report", first)
    app = (app.group(1).lower() if app else "chatgpt")
    head = {k.strip().lower(): v.strip() for k, _, v in (l.partition("\t") for l in header) if v}
    general = _pairs(sections.get("general information", []))
    technical = _pairs(sections.get("technical information", []))
    stats = _pairs(sections.get("global statistics", []))

    queries = []
    for line in sections.get("query fan-out", []):
        match = re.match(r"^\s*\d+[.)]\s+(.+)$", line)
        if match:
            queries.append(match.group(1).strip())

    funnel = {}
    for line in sections.get("listed, promoted, cited: this answer", []):
        key, sep, value = line.partition("\t")
        name = FUNNEL.get(key.strip().lower())
        if sep and name and name not in funnel:
            funnel[name] = _int(value)
    more_only = technical.get("more-only links", "")

    domains = [{"domain": r.get("domain", ""), "types": _split(r.get("type")), "urls": _int(r.get("number of urls")) or 0}
               for r in _table(sections.get("top domains", []), "Domain") if r.get("domain")]
    urls = []
    for r in _table(sections.get("top urls", []), "Rank"):
        if not r.get("url", "").startswith("http"):
            continue
        links = [t.lower() for t in _split(r.get("link type"))]
        urls.append({"rank": _int(r.get("rank")), "url": r["url"], "domain": r.get("domain", ""),
                     "title": r.get("title", ""), "snippet": r.get("snippet", ""),
                     "result_types": _split(r.get("type")), "link_types": links,
                     "refs": _split(r.get("ref")),
                     "top": int(any(t.startswith("citations") for t in links)),
                     "footnote": int(any(t.startswith("footnote") for t in links)),
                     "widget": int(any(t.startswith("widget") for t in links)),
                     "more": int(any(t.startswith("more") for t in links))})

    natures = []
    for r in _table(sections.get("listed, promoted, cited: this answer", []), "Result nature"):
        natures.append({"nature": r.get("result nature", ""), "panel": _int(r.get("panel")), "top": _int(r.get("top")),
                        "lead": _int(r.get("lead")), "opened": _int(r.get("opened"))})
    thinking = [re.sub("[\u2066-\u2069]", "", l).strip() for l in sections.get("thinking summaries", []) if l.strip()]

    response = "\n".join(sections.get("response text", [])).strip()
    return {
        "app": app, "engine": ENGINES.get(app, f"{app}-app"),
        "date": _date(head.get("copied on")), "copied": head.get("copied on", ""),
        "prompt": general.get("user prompt", ""), "title": general.get("generated title", ""),
        "carousels": {k: general.get(f"{k} carousel", general.get(k, "")) for k in ("product", "images", "news", "map")},
        "queries": queries,
        "model": technical.get("model", ""), "plan": technical.get("plan type", ""),
        "experience": technical.get("requested experience", ""), "use_case": technical.get("turn use case", ""),
        "search_turns": _int(technical.get("search turns")), "thinking": technical.get("thinking duration", ""),
        "funnel": {**{k: funnel.get(k) for k in ("panel", "more", "top", "lead", "opened")},
                   "more_only": _int(more_only)},
        "unique_domains": _int(stats.get("unique domains")), "unique_urls": _int(stats.get("unique urls")),
        "region": technical.get("cluster region", ""), "effort": technical.get("thinking effort", ""),
        "domains": domains, "urls": urls, "natures": natures, "thinking_steps": thinking,
        "inline_links": inline_links(response), "response": response,
    }


def clean(text):
    """The answer as the reader sees it: without the app's citation markup ([genui: …], citeturn…)."""
    text = re.sub(r"\s*\[genui:[^\n]*?\}\]", "", text)
    text = re.sub(r"\ue200cite\ue202[^\ue201]*\ue201", "", text)
    return re.sub(r"[ \t]+\n", "\n", text).strip()


def inline_links(text):
    """The URLs written in the answer itself (Markdown links or bare), in order, without duplicates."""
    seen = []
    for url in re.findall(r"\]\((https?://[^)\s]+)\)|(?<![(\[])(https?://[^\s)\]>]+)", text):
        url = (url[0] or url[1]).rstrip(".,;")
        if url not in seen:
            seen.append(url)
    return seen


def mentions(text, brands):
    """Brands named in the answer, links left out: [(name as written, count, first position)], in order."""
    text = re.sub(r"https?://[^\s)\]>]+", lambda m: " " * len(m.group()), text)
    found = []
    for brand in brands:
        brand = brand.strip()
        if not brand:
            continue
        hits = [m.start() for m in re.finditer(r"(?<!\w)" + re.escape(brand) + r"(?!\w)", text, re.IGNORECASE)]
        if hits:
            found.append((text[hits[0]:hits[0] + len(brand)], len(hits), hits[0]))
    return sorted(found, key=lambda f: f[2])
