#!/usr/bin/env python3
"""Parse the « Copy all data » report of Résoneo's « Search & fan-out capture » Chrome extension.

The report is plain text: a header (« Search & fan-out capture · ChatGPT report », « Copied on <date> »), then
sections opened by « ## <name> ». Inside a section, « key:<TAB>value » lines, tab-separated tables with a header
row, and free text (the « Response text » section). parse() turns one report into a dict; nothing is guessed: a
field the report does not hold stays empty.

The extension also exports JSON (« chatgpt_analysis_export_….json »): every conversation it analysed, with the same
data but without the answer's text. from_conversation() turns one of them into the same dict (response left empty);
load() reads either format and returns a list of dicts. A JSON export holds every chat the extension saw, private
ones included: callers keep only the conversations whose prompt is in their list.
"""

import datetime
import json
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


def is_json_export(text):
    text = text.lstrip()
    if not text.startswith("{"):
        return False
    try:
        data = json.loads(text)
    except ValueError:
        return False
    return isinstance(data, dict) and isinstance(data.get("conversations"), list)


def conversations(text):
    """The raw conversations of a JSON export, each with the export's date: [(conversation, exportedAt)]."""
    data = json.loads(text)
    return [(c, data.get("exportedAt", "")) for c in data.get("conversations") or [] if isinstance(c, dict)]


def export_of(conversation, exported_at=""):
    """A one-conversation JSON export, the form the captures folder keeps."""
    return json.dumps({"exportedAt": exported_at, "totalConversations": 1, "conversations": [conversation]},
                      ensure_ascii=False, indent=2) + "\n"


def _url_key(url):
    url = re.sub(r"[?#].*$", "", (url or "").strip().lower())
    return re.sub(r"^https?://(www\.)?", "", url).rstrip("/")


def from_conversation(conv, exported_at=""):
    """One conversation of a JSON export, as parse() returns a text report (no answer text in this format)."""
    items = conv.get("items") or {}
    server = conv.get("serverMetadata") or {}
    reasoning = conv.get("reasoning") or {}
    tech = conv.get("techInfo") or {}
    funnel = conv.get("retrievalFunnel") or {}
    stamp = conv.get("timestamp") or ""
    queries = list((conv.get("fanouts") or {}).get("search") or conv.get("fanoutQueries") or [])

    def keys(kind):
        return {_url_key(i.get("url")) for i in items.get(kind) or []}
    cited, footnote, widget, more = keys("citations"), keys("footnote"), keys("widgets"), keys("more")
    urls = []
    for i in items.get("sources") or []:
        key = _url_key(i.get("url"))
        top = bool(i.get("inCitations")) or key in cited
        links = [name for name, on in (("citations", top), ("footnote", key in footnote),
                                       ("widgets", key in widget), ("more", key in more)) if on]
        urls.append({"rank": i.get("rank"), "url": i.get("url", ""), "domain": i.get("domain", ""),
                     "title": i.get("title", ""), "snippet": i.get("snippet", ""),
                     "result_types": [i.get("nature")] if i.get("nature") else [], "link_types": links,
                     "refs": [], "top": int(top), "footnote": int(key in footnote), "widget": int(key in widget),
                     "more": int(key in more), "opened": int(bool(i.get("opened"))),
                     "attribution": i.get("attribution", "")})
    by_domain = {}
    for u in urls:
        d = by_domain.setdefault(u["domain"], {"domain": u["domain"], "types": [], "urls": 0})
        d["urls"] += 1
        for t in u["result_types"]:
            if t not in d["types"]:
                d["types"].append(t)
    natures = [{"nature": name, "panel": n.get("panel"), "top": n.get("top"), "lead": n.get("lead"),
                "opened": n.get("opened")} for name, n in (funnel.get("byNature") or {}).items()]
    steps = [re.sub("[\u2066-\u2069]", "", m.get("content") or m.get("summary") or "").strip()
             for m in (reasoning.get("commentaryMessages") or []) + (reasoning.get("thoughtSummaries") or [])]
    seconds = reasoning.get("reasoningDurationSec")
    return {
        "app": "chatgpt", "engine": ENGINES["chatgpt"], "format": "json",
        "date": stamp[:10] or None, "copied": stamp, "exported": exported_at,
        "prompt": conv.get("userPrompt", ""), "title": conv.get("generatedTitle", ""),
        "carousels": {"product": "yes" if conv.get("productEntities") else "",
                      "images": "yes" if conv.get("hasImages") else "", "news": "yes" if conv.get("hasNews") else "",
                      "map": "yes" if conv.get("hasMap") else ""},
        "queries": queries, "model": conv.get("modelSlug", ""), "plan": conv.get("planType", ""),
        "experience": server.get("requestedModelExperience", ""), "use_case": server.get("turnUseCase", ""),
        "search_turns": tech.get("searchTurnsCount"), "thinking": f"{seconds}s" if seconds else "",
        "funnel": {"panel": funnel.get("panel"), "more": funnel.get("more"), "top": funnel.get("sectionTop"),
                   "lead": funnel.get("leadCitation"), "opened": funnel.get("opened"),
                   "more_only": funnel.get("moreOnly")},
        "unique_domains": conv.get("totalDomains"), "unique_urls": conv.get("totalUrls"),
        "region": server.get("clusterRegion", ""), "effort": reasoning.get("thinkingEffort", ""),
        "domains": sorted(by_domain.values(), key=lambda d: -d["urls"]), "urls": urls, "natures": natures,
        "thinking_steps": [s for s in steps if s], "inline_links": [], "response": "",
    }


def load(text):
    """Every answer a file holds: one for a « Copy all data » text report, one per conversation for a JSON export."""
    if is_report(text):
        return [parse(text)]
    if is_json_export(text):
        return [from_conversation(c, e) for c, e in conversations(text)]
    return []
