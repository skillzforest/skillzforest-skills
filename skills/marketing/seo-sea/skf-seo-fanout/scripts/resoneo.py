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

The GEO capture bookmark (skf-seo-resoneo/capture/geo-capture.js) downloads one ChatGPT conversation as ChatGPT's
own page reads it (« geo-chatgpt-<date>-<id>.json »): fan-out searches, every source, the cited ones and the
answer's text. from_chatgpt() turns it into the same dict, with format « chatgpt ».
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
    text = re.sub(r"[ \t]*\ue200cite\ue202[^\ue201]*\ue201", "", text)
    text = re.sub(r"\ue200entity\ue202([^\ue201]*)\ue201", _entity, text)
    text = re.sub(r"\ue200\w+\ue202[^\ue201]*\ue201", "", text)
    text = re.sub(r"[\ue200-\ue2ff]", "", text)
    return re.sub(r"[ \t]+\n", "\n", text).strip()


def _entity(match):
    """An entity tag of ChatGPT's answer (\ue200entity\ue202["company","Qualifio",…]\ue201): its display name."""
    try:
        value = json.loads(match.group(1))
        return str(value[1]) if isinstance(value, list) and len(value) > 1 else ""
    except ValueError:
        return ""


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


CAPTURE_FORMAT = "geo-capture/chatgpt-conversation"


def is_chatgpt_capture(text):
    """A conversation downloaded by the GEO capture bookmark."""
    if not text.lstrip().startswith("{"):
        return False
    try:
        data = json.loads(text)
    except ValueError:
        return False
    return isinstance(data, dict) and data.get("format") == CAPTURE_FORMAT and isinstance(data.get("conversation"), dict)


def capture_payload(text):
    """The capture as it is kept: the account's hidden context (custom instructions, memory) removed."""
    data = json.loads(text)
    for node in (data["conversation"].get("mapping") or {}).values():
        m = node.get("message") if isinstance(node, dict) else None
        if not isinstance(m, dict):
            continue
        kind = (m.get("content") or {}).get("content_type", "")
        if ((m.get("author") or {}).get("role") == "system" or (m.get("metadata") or {}).get("is_user_system_message")
                or kind in ("user_editable_context", "model_editable_context")):
            node["message"] = None
    return json.dumps(data, ensure_ascii=False) + "\n"


def _branch(conv):
    """The messages of the conversation as shown (current branch), oldest first, hidden context left out."""
    mapping = conv.get("mapping") or {}
    node, path = conv.get("current_node"), []
    while node in mapping and len(path) <= len(mapping):
        path.append(mapping[node])
        node = mapping[node].get("parent")
    messages = []
    for item in reversed(path):
        m = item.get("message")
        if not isinstance(m, dict):
            continue
        meta = m.get("metadata") or {}
        kind = (m.get("content") or {}).get("content_type", "")
        if ((m.get("author") or {}).get("role") == "system" or meta.get("is_user_system_message")
                or kind in ("user_editable_context", "model_editable_context")):
            continue
        messages.append(m)
    return messages


def _text(message):
    content = message.get("content") or {}
    parts = content.get("parts")
    if isinstance(parts, list):
        return "\n".join(p for p in parts if isinstance(p, str)).strip()
    return (content.get("text") or "").strip() if isinstance(content.get("text"), str) else ""


def _queries_in(value, found):
    """Fan-out searches anywhere in a message: search_queries / search_query [{q}], search_model_queries {queries}."""
    if isinstance(value, list):
        for v in value:
            _queries_in(v, found)
        return
    if not isinstance(value, dict):
        return
    for key, v in value.items():
        if key in ("search_queries", "search_query") and isinstance(v, list):
            for q in v:
                q = q.get("q") if isinstance(q, dict) else q
                if isinstance(q, str) and q.strip() and q.strip() not in found:
                    found.append(q.strip())
        elif key == "search_model_queries" and isinstance(v, dict):
            for q in v.get("queries") or []:
                if isinstance(q, str) and q.strip() and q.strip() not in found:
                    found.append(q.strip())
        else:
            _queries_in(v, found)


def _domain(url, fallback=""):
    match = re.match(r"^https?://(?:www\.)?([^/?#:]+)", url or "")
    return match.group(1).lower() if match else fallback


def from_chatgpt(capture):
    """A conversation of the GEO capture bookmark, as parse() returns a « Copy all data » report.

    The first question of the conversation is the prompt; the answer is the last visible assistant text after it.
    Sources: every search result the engine saw (search_result_groups), in order, and the pages the answer cites
    (content_references, citations); « top » = cited in the answer, « footnote » = in its list of sources."""
    conv = capture.get("conversation") or {}
    messages = _branch(conv)
    users = [m for m in messages if (m.get("author") or {}).get("role") == "user" and _text(m)]
    prompt = _text(users[0]) if users else ""
    after = messages[messages.index(users[0]) + 1:] if users else messages
    if len(users) > 1:
        after = after[:after.index(users[1])]
    answers = [m for m in after if (m.get("author") or {}).get("role") == "assistant"
               and (m.get("content") or {}).get("content_type") == "text" and m.get("recipient", "all") == "all"
               and _text(m)]
    answer = answers[-1] if answers else {}
    meta = answer.get("metadata") or {}

    queries = []
    for m in after:
        _queries_in(m.get("metadata") or {}, queries)
        content = m.get("content") or {}
        if content.get("content_type") == "code" and str(m.get("recipient", "")).startswith("web"):
            try:
                _queries_in(json.loads(content.get("text") or "{}"), queries)
            except ValueError:
                pass

    urls, by_key = [], {}

    def source(url, title="", snippet="", attribution="", nature=""):
        key = _url_key(url)
        if not url or not url.startswith("http"):
            return None
        if key not in by_key:
            by_key[key] = {"rank": len(urls) + 1, "url": url, "domain": _domain(url, attribution), "title": title or "",
                           "snippet": snippet or "", "result_types": [nature] if nature else [], "link_types": [],
                           "refs": [], "top": 0, "footnote": 0, "widget": 0, "more": 0, "opened": 0,
                           "attribution": attribution or ""}
            urls.append(by_key[key])
        return by_key[key]

    for m in after:
        m_meta = m.get("metadata") or {}
        for group in m_meta.get("search_result_groups") or []:
            for entry in group.get("entries") or []:
                if isinstance(entry, dict):
                    source(entry.get("url"), entry.get("title"), entry.get("snippet"),
                           entry.get("attribution") or group.get("domain", ""), entry.get("type", ""))
        if (m.get("author") or {}).get("role") == "tool":
            content = m.get("content") or {}
            opened = source(content.get("url") or m_meta.get("url"), content.get("title") or m_meta.get("title"))
            if opened and content.get("content_type") in ("tether_quote", "tether_browsing_display"):
                opened["opened"] = 1

    def mark(item, flag, link):
        if item:
            item[flag] = 1
            if link not in item["link_types"]:
                item["link_types"].append(link)

    for ref in meta.get("content_references") or []:
        if not isinstance(ref, dict):
            continue
        kind = ref.get("type", "")
        if kind == "sources_footnote":
            for s in ref.get("sources") or []:
                mark(source(s.get("url"), s.get("title"), "", s.get("attribution", "")), "footnote", "footnote")
            continue
        items = list(ref.get("items") or [])
        if ref.get("url"):
            items.append(ref)
        for item in items:
            mark(source(item.get("url"), item.get("title"), item.get("snippet", ""), item.get("attribution", "")),
                 "top", "citations")
            for site in item.get("supporting_websites") or []:
                mark(source(site.get("url"), site.get("title"), "", site.get("attribution", "")), "top", "citations")
    for citation in meta.get("citations") or []:
        c_meta = citation.get("metadata") or {} if isinstance(citation, dict) else {}
        mark(source(c_meta.get("url"), c_meta.get("title"), c_meta.get("text", "")), "top", "citations")

    by_domain = {}
    for u in urls:
        d = by_domain.setdefault(u["domain"], {"domain": u["domain"], "types": [], "urls": 0})
        d["urls"] += 1
        for t in u["result_types"]:
            if t not in d["types"]:
                d["types"].append(t)
    stamp = capture.get("capturedAt") or ""
    created = conv.get("create_time")
    date = (datetime.datetime.fromtimestamp(created, datetime.timezone.utc).date().isoformat()
            if isinstance(created, (int, float)) else stamp[:10] or None)
    cited = [u for u in urls if u["top"]]
    thinking = meta.get("finished_duration_sec")
    response = _text(answer)
    return {
        "app": "chatgpt", "engine": ENGINES["chatgpt"], "format": "chatgpt",
        "date": date, "copied": stamp, "conversation": conv.get("conversation_id") or conv.get("id", ""),
        "prompt": prompt, "title": conv.get("title", ""),
        "carousels": {"product": "", "images": "", "news": "", "map": ""},
        "queries": queries, "model": meta.get("model_slug") or conv.get("default_model_slug", ""),
        "plan": "", "experience": "", "use_case": "", "search_turns": None,
        "thinking": f"{thinking}s" if thinking else "",
        "funnel": {"panel": len(urls), "more": None, "top": len(cited), "lead": None,
                   "opened": sum(u["opened"] for u in urls), "more_only": None},
        "unique_domains": len(by_domain), "unique_urls": len(urls), "region": "", "effort": "",
        "domains": sorted(by_domain.values(), key=lambda d: -d["urls"]), "urls": urls, "natures": [],
        "thinking_steps": [], "inline_links": inline_links(clean(response)), "response": response,
    }


def load(text):
    """Every answer a file holds: one for a « Copy all data » text report or a GEO capture, one per conversation
    for a Résoneo JSON export."""
    if is_report(text):
        return [parse(text)]
    if is_chatgpt_capture(text):
        return [from_chatgpt(json.loads(text))]
    if is_json_export(text):
        return [from_conversation(c, e) for c, e in conversations(text)]
    return []
