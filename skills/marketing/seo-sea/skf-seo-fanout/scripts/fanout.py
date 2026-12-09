#!/usr/bin/env python3
"""Capture and summarize the search fan-out of AI engines for a list of prompts. Everything is CSV.

Usage:
    fanout.py engines
    fanout.py plan      --prompts prompts.csv --engines gemini,openai [--runs 3]
    fanout.py run       --prompts prompts.csv --dir RUN_DIR --site example.com --engines gemini [--runs 3]
                        [--model gemini=gemini-2.5-flash] [--only P01,P02] [--delay 1]
    fanout.py import    --file capture.csv --dir RUN_DIR --site example.com [--since YYYY-MM-DD]
    fanout.py import-resoneo --file EXPORT.txt|EXPORTS_DIR [...] --dir RUN_DIR --site example.com
                        [--brand "Example,Ex ample"] [--lang fr]
    fanout.py answers   --dir RUN_DIR --site example.com [--brand ...] [--prompt P01]
    fanout.py capture-template --out captures.csv
    fanout.py summarize --dir RUN_DIR --site example.com
    fanout.py check     --dir RUN_DIR
    fanout.py compare   --old OLD_RUN_DIR --new NEW_RUN_DIR
    fanout.py trend     --reports REPORTS_DIR [--last 8]

Files of a run directory (references/files.md):
    prompts.csv    the prompts asked (copied from --prompts)
    runs.csv       one line per question asked: engine, model, prompt, attempt, status, counts
    fanouts.csv    one line per search query an engine ran
    citations.csv  one line per page an engine read or cited
    raw/           the engines' raw JSON answers, for checking
    queries.csv    (summarize) unique queries with how often and where they came back
    domains.csv    (summarize) cited domains, the site's own marked
    stats.json     (summarize) per engine: attempts, queries per answer, how often the site is cited
    clusters.csv   written by the agent (references/analysis.md); `check` validates it
    capture.csv    (import) the manual capture rows this run imported, kept as they were captured
    answers.csv    (import-resoneo) one line per captured answer: model, plan, funnel, the site listed/cited/named
    links.csv      (import-resoneo) one line per link of the answer's sources panel: rank, title, snippet, link type
    answers/       (import-resoneo) the answer's text, as the reader saw it (Markdown)
Standard library only. Output on stdout is JSON, except `compare` and `trend`, which print Markdown.
"""

import argparse
import csv
import datetime
import json
import os
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engines as eng  # noqa: E402
import resoneo  # noqa: E402

PROMPT_COLUMNS = ["id", "lang", "intent", "prompt", "source"]
RUN_COLUMNS = ["date", "engine", "model", "prompt_id", "lang", "attempt", "status", "queries", "citations",
               "site_cited", "answer_chars", "error"]
FANOUT_COLUMNS = ["date", "engine", "model", "prompt_id", "lang", "intent", "attempt", "position", "query"]
CITATION_COLUMNS = ["date", "engine", "model", "prompt_id", "attempt", "kind", "url", "domain", "title", "site"]
CLUSTER_COLUMNS = ["cluster_id", "label", "intent", "langs", "queries", "frequency", "engines", "prompts",
                   "coverage", "page", "file", "evidence", "cited_instead", "proposal"]
COVERAGE = {"covered", "partial", "missing", "out-of-scope"}
CAPTURE_COLUMNS = ["date", "engine", "prompt_id", "attempt", "query", "url"]
ANSWER_COLUMNS = ["date", "copied", "engine", "model", "plan", "prompt_id", "attempt", "prompt", "queries", "panel",
                  "more", "top", "lead", "opened", "more_only", "unique_domains", "unique_urls", "inline",
                  "site_listed", "site_top", "site_inline", "site_named", "brands", "file"]
LINK_COLUMNS = ["date", "engine", "model", "prompt_id", "attempt", "rank", "url", "domain", "title", "snippet",
                "result_types", "link_types", "refs", "top", "footnote", "widget", "more", "inline", "site"]


def brand_names(site, brands):
    """The names the site goes by: --brand values, else the site's domain name (example.com → example)."""
    names = [b.strip() for value in brands or [] for b in value.split(",") if b.strip()]
    return names or [(site or "").lower().removeprefix("www.").split(".")[0]]


def domain_brand(domain):
    """The name a domain stands for: ecosystem.hubspot.com → hubspot, impartner.com → impartner."""
    parts = (domain or "").lower().removeprefix("www.").split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "net", "gouv"):
        return parts[-3]
    return parts[-2] if len(parts) >= 2 else parts[0]


# --- CSV helpers ------------------------------------------------------------------------------------------------


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def append_csv(path, columns, rows):
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        if new:
            writer.writeheader()
        writer.writerows(rows)


def write_csv(path, columns, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def load_prompts(path):
    rows = read_csv(path)
    if not rows:
        raise SystemExit(f"{path}: no prompts")
    missing = [c for c in ("id", "lang", "prompt") if c not in rows[0]]
    if missing:
        raise SystemExit(f"{path}: missing columns {', '.join(missing)} (expected {', '.join(PROMPT_COLUMNS)})")
    ids = [r["id"] for r in rows]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise SystemExit(f"{path}: duplicate ids {', '.join(duplicates)}")
    return rows


def parse_date(value):
    """A capture date as ISO (2026-12-09) or as a French spreadsheet writes it (09/12/2026); None when empty."""
    value = (value or "").strip()
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%Y/%m/%d"):
        try:
            return datetime.datetime.strptime(value[:10] if fmt == "%Y-%m-%d" else value, fmt).date().isoformat()
        except ValueError:
            continue
    raise SystemExit(f"capture date {value!r}: expected YYYY-MM-DD or DD/MM/YYYY")


def normalize(query):
    """Lowercase, no accents, no punctuation, single spaces: two spellings of one search become one."""
    text = unicodedata.normalize("NFKD", query.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def is_site(domain, site):
    domain, site = (domain or "").lower(), (site or "").lower().removeprefix("www.")
    return bool(site) and (domain == site or domain.endswith("." + site))


def parse_models(values):
    models = {}
    for value in values or []:
        engine, _, model = value.partition("=")
        if engine not in eng.ENGINES or not model:
            raise SystemExit(f"--model {value}: expected engine=model, engine among {', '.join(eng.ENGINES)}")
        models[engine] = model
    return models


def parse_engines(value):
    names = [e.strip() for e in (value or "").split(",") if e.strip()]
    unknown = [e for e in names if e not in eng.ENGINES]
    if unknown or not names:
        raise SystemExit(f"--engines: among {', '.join(eng.ENGINES)}")
    return names


# --- Commands ---------------------------------------------------------------------------------------------------


def cmd_engines(_args):
    print(json.dumps(eng.available(), indent=2))


def cmd_plan(args):
    prompts = load_prompts(args.prompts)
    if args.only:
        prompts = [p for p in prompts if p["id"] in set(args.only.split(","))]
    plan = []
    for engine in parse_engines(args.engines):
        name, _ = eng.key_for(engine)
        plan.append({"engine": engine, "calls": len(prompts) * args.runs, "paid": eng.ENGINES[engine]["paid"],
                     "keySet": bool(name)})
    print(json.dumps({"prompts": len(prompts), "runs": args.runs, "engines": plan,
                      "paidCalls": sum(p["calls"] for p in plan if p["paid"])}, indent=2))


def cmd_run(args):
    prompts = load_prompts(args.prompts)
    if args.only:
        wanted = set(args.only.split(","))
        prompts = [p for p in prompts if p["id"] in wanted]
    engines = parse_engines(args.engines)
    models = parse_models(args.model)
    os.makedirs(os.path.join(args.dir, "raw"), exist_ok=True)
    prompts_copy = os.path.join(args.dir, "prompts.csv")
    if os.path.abspath(args.prompts) != os.path.abspath(prompts_copy):
        write_csv(prompts_copy, PROMPT_COLUMNS, load_prompts(args.prompts))
    runs_path = os.path.join(args.dir, "runs.csv")
    done = {(r["engine"], r["prompt_id"], r["attempt"]) for r in read_csv(runs_path) if r["status"] == "ok"}
    today = datetime.date.today().isoformat()
    stopped, summary = {}, Counter()
    for engine in engines:
        for prompt in prompts:
            for attempt in range(1, args.runs + 1):
                if engine in stopped:
                    break
                if (engine, prompt["id"], str(attempt)) in done:
                    summary["skipped"] += 1
                    continue
                base = {"date": today, "engine": engine, "prompt_id": prompt["id"], "lang": prompt["lang"],
                        "attempt": attempt}
                try:
                    answer = eng.ask(engine, prompt["prompt"], models.get(engine))
                except eng.EngineError as exc:
                    append_csv(runs_path, RUN_COLUMNS, [{**base, "model": models.get(engine, ""),
                                                         "status": "error", "error": str(exc)[:300]}])
                    summary["errors"] += 1
                    if exc.fatal:
                        stopped[engine] = str(exc)[:300]
                    continue
                model = answer["model"]
                raw_path = os.path.join(args.dir, "raw", f"{engine}-{prompt['id']}-{attempt}.json")
                with open(raw_path, "w", encoding="utf-8") as handle:
                    json.dump(answer["raw"], handle, ensure_ascii=False, indent=1)
                append_csv(os.path.join(args.dir, "fanouts.csv"), FANOUT_COLUMNS, [
                    {**base, "model": model, "intent": prompt.get("intent", ""), "position": i, "query": q}
                    for i, q in enumerate(answer["queries"], 1)])
                cites = [{**base, "model": model, "kind": c.get("kind", "cited"), "url": c["url"],
                          "domain": c["domain"], "title": c.get("title", ""),
                          "site": int(is_site(c["domain"], args.site))} for c in answer["citations"]]
                append_csv(os.path.join(args.dir, "citations.csv"), CITATION_COLUMNS, cites)
                append_csv(runs_path, RUN_COLUMNS, [{
                    **base, "model": model, "status": "ok", "queries": len(answer["queries"]),
                    "citations": len(cites), "site_cited": int(any(c["site"] for c in cites)),
                    "answer_chars": len(answer["text"])}])
                summary["ok"] += 1
                time.sleep(args.delay)
    print(json.dumps({"dir": args.dir, **summary, "stoppedEngines": stopped}, indent=2))
    return 1 if stopped and not summary["ok"] else 0


def cmd_import(args):
    """Fan-outs captured by hand (a browser extension, the network tab) for engines without an API here.

    The file is either a capture of this run or the site's capture inbox (a local CSV, or the rows of the Google
    Sheet saved as CSV), which grows every week: --since keeps the rows captured on or after a date, and an answer
    (engine, prompt, attempt, date) already in runs.csv is never imported twice."""
    rows = read_csv(args.file)
    if not rows or not {"engine", "query"} <= set(rows[0]):
        raise SystemExit(f"{args.file}: expected columns [date,] engine, prompt_id (or prompt), query[, attempt, url]")
    since = parse_date(args.since) if args.since else None
    prompts = {p["id"]: p for p in read_csv(os.path.join(args.dir, "prompts.csv"))}
    by_text = {p["prompt"].strip().lower(): p for p in prompts.values()}
    today = datetime.date.today().isoformat()
    done = {(r["engine"], r["prompt_id"], r["attempt"], r["date"]) for r in read_csv(os.path.join(args.dir, "runs.csv"))}
    fanouts, cites, runs, kept = [], [], {}, []
    skipped = {"beforeSince": 0, "undated": 0, "alreadyImported": 0}
    for row in rows:
        if not (row.get("query", "").strip() or row.get("url", "").strip()):
            continue
        date = parse_date(row.get("date"))
        if since and not date:
            skipped["undated"] += 1
            continue
        if since and date < since:
            skipped["beforeSince"] += 1
            continue
        date = date or today
        prompt = prompts.get(row.get("prompt_id", "")) or by_text.get(row.get("prompt", "").strip().lower())
        if not prompt:
            raise SystemExit(f"{args.file}: prompt not found in {args.dir}/prompts.csv: "
                             f"{row.get('prompt_id') or row.get('prompt')}")
        engine = row["engine"].strip()
        attempt = (row.get("attempt") or "1").strip()
        if (engine, prompt["id"], attempt, date) in done:
            skipped["alreadyImported"] += 1
            continue
        kept.append({**row, "date": date, "prompt_id": prompt["id"], "attempt": attempt})
        base = {"date": date, "engine": engine, "model": row.get("model") or "manual",
                "prompt_id": prompt["id"], "lang": prompt["lang"], "attempt": attempt}
        key = (engine, prompt["id"], attempt, date)
        run = runs.setdefault(key, {**base, "status": "ok", "queries": 0, "citations": 0, "site_cited": 0,
                                    "answer_chars": 0, "error": "manual capture"})
        if row.get("query", "").strip():
            run["queries"] += 1
            fanouts.append({**base, "intent": prompt.get("intent", ""), "position": run["queries"],
                            "query": row["query"].strip()})
        if row.get("url", "").strip():
            domain = eng.domain_of(row["url"].strip())
            site = int(is_site(domain, args.site))
            run["citations"] += 1
            run["site_cited"] = max(run["site_cited"], site)
            cites.append({**base, "kind": "cited", "url": row["url"].strip(), "domain": domain, "title": "",
                          "site": site})
    append_csv(os.path.join(args.dir, "fanouts.csv"), FANOUT_COLUMNS, fanouts)
    append_csv(os.path.join(args.dir, "citations.csv"), CITATION_COLUMNS, cites)
    append_csv(os.path.join(args.dir, "runs.csv"), RUN_COLUMNS, list(runs.values()))
    archive = os.path.join(args.dir, "capture.csv")
    if kept and os.path.abspath(args.file) != os.path.abspath(archive):
        append_csv(archive, CAPTURE_COLUMNS, kept)
    result = {"answers": len(runs), "queries": len(fanouts), "citations": len(cites)}
    if any(skipped.values()):
        result["skipped"] = {k: v for k, v in skipped.items() if v}
    print(json.dumps(result, indent=2))


GENERIC_HOSTS = {"youtube", "google", "linkedin", "wikipedia", "reddit", "medium", "facebook", "x", "twitter",
                 "instagram", "github", "quora", "amazon", "apple"}


def resoneo_files(paths):
    files = []
    for path in paths:
        if os.path.isdir(path):
            files += sorted(os.path.join(path, f) for f in os.listdir(path)
                            if f.lower().endswith((".txt", ".md", ".json")) and not f.startswith("."))
        else:
            files.append(path)
    return files


def same_url(a, b):
    def key(url):
        url = re.sub(r"[?#].*$", "", url.strip().lower())
        return re.sub(r"^https?://(www\.)?", "", url).rstrip("/")
    return key(a) == key(b)


def cmd_import_resoneo(args):
    """Answers captured with Résoneo's « Search & fan-out capture » extension (« Copy all data », one .txt per answer).

    Each report gives the fan-out searches, every link of the sources panel with its title, snippet and link type,
    the funnel (listed → top → lead → opened) and the answer's text. A prompt that is not in prompts.csv is added as
    an ad-hoc prompt (X01, X02…); a report already imported (same app, prompt and copy time, or same prompt, day and
    sources) is skipped. A JSON export (one conversation per answer, no answer text) is read too; as it holds every
    chat the extension saw, only its conversations whose prompt is in prompts.csv are imported."""
    os.makedirs(os.path.join(args.dir, "raw"), exist_ok=True)
    os.makedirs(os.path.join(args.dir, "answers"), exist_ok=True)
    prompts_path = os.path.join(args.dir, "prompts.csv")
    prompts = read_csv(prompts_path)
    by_text = {normalize(p["prompt"]): p for p in prompts}
    answers_path = os.path.join(args.dir, "answers.csv")
    answers = read_csv(answers_path)
    seen = {(a["engine"], a["copied"], normalize(a["prompt"])) for a in answers}
    link_sets = {}
    for l in read_csv(os.path.join(args.dir, "links.csv")):
        link_sets.setdefault((l["engine"], l["prompt_id"], l["attempt"]), set()).add(resoneo._url_key(l["url"]))
    sources_seen = {}
    for a in answers:
        sources = link_sets.get((a["engine"], a["prompt_id"], a["attempt"]))
        if sources:
            sources_seen.setdefault((a["engine"], normalize(a["prompt"]), a["date"]), []).append(sources)
    attempts = Counter()
    for r in read_csv(os.path.join(args.dir, "runs.csv")):
        key = (r["engine"], r["prompt_id"])
        attempts[key] = max(attempts[key], int(r["attempt"] or 0))
    names = brand_names(args.site, args.brand)
    today = datetime.date.today().isoformat()
    result = {"answers": 0, "queries": 0, "links": 0, "adhocPrompts": [], "skipped": []}
    for path in resoneo_files(args.file):
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        if resoneo.is_report(text):
            items = [(resoneo.parse(text), text, "txt")]
        elif resoneo.is_chatgpt_capture(text):
            items = [(resoneo.from_chatgpt(json.loads(text)), resoneo.capture_payload(text), "json")]
        elif resoneo.is_json_export(text):
            items = [(resoneo.from_conversation(c, e), resoneo.export_of(c, e), "json")
                     for c, e in resoneo.conversations(text)]
        else:
            result["skipped"].append({"file": path, "reason": "not a capture (GEO capture, « Copy all data » or Résoneo JSON)"})
            continue
        unlisted = 0
        for data, raw, ext in items:
            if not data["prompt"]:
                result["skipped"].append({"file": path, "reason": "no user prompt in the report"})
                continue
            if data.get("format") == "json" and normalize(data["prompt"]) not in by_text:
                unlisted += 1
                continue
            if import_answer(args, data, raw, ext, path, prompts, prompts_path, by_text, seen, sources_seen,
                             attempts, names, today, answers_path, result):
                result["answers"] += 1
        if unlisted:
            result["skipped"].append({"file": path, "reason": f"{unlisted} conversation(s) not in prompts.csv "
                                                              "(a JSON export holds every chat): left out"})
    if not result["adhocPrompts"]:
        del result["adhocPrompts"]
    if not result["skipped"]:
        del result["skipped"]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["answers"] or "skipped" not in result else 1


def import_answer(args, data, text, ext, path, prompts, prompts_path, by_text, seen, sources_seen, attempts, names,
                  today, answers_path, result):
    """One captured answer into the run's CSV files; False when it was already there."""
    key = (data["engine"], data["copied"], normalize(data["prompt"]))
    sources = {resoneo._url_key(u["url"]) for u in data["urls"]}
    twins = sources_seen.get((data["engine"], normalize(data["prompt"]), data["date"]), [])
    if key in seen or (sources and sources in twins):
        result["skipped"].append({"file": path, "reason": "already imported"})
        return False
    seen.add(key)
    sources_seen.setdefault((data["engine"], normalize(data["prompt"]), data["date"]), []).append(sources)
    prompt = by_text.get(normalize(data["prompt"]))
    if not prompt:
        number = 1 + max([int(p["id"][1:]) for p in prompts if re.fullmatch(r"X\d+", p["id"])] or [0])
        prompt = {"id": f"X{number:02d}", "lang": args.lang, "intent": "", "prompt": data["prompt"],
                  "source": "adhoc"}
        prompts.append(prompt)
        by_text[normalize(data["prompt"])] = prompt
        append_csv(prompts_path, PROMPT_COLUMNS, [prompt])
        result["adhocPrompts"].append({"id": prompt["id"], "prompt": prompt["prompt"]})
    attempts[(data["engine"], prompt["id"])] += 1
    attempt = attempts[(data["engine"], prompt["id"])]
    date = data["date"] or today
    name = f"{data['engine']}-{prompt['id']}-{attempt}"
    with open(os.path.join(args.dir, "raw", f"{name}.{ext}"), "w", encoding="utf-8") as handle:
        handle.write(text)
    response = resoneo.clean(data["response"])
    body = response or "(no answer text: the JSON export does not hold it; « Copy all data » does)"
    with open(os.path.join(args.dir, "answers", name + ".md"), "w", encoding="utf-8") as handle:
        handle.write(f"# {data['prompt']}\n\n{data['app']} · {data['model']} · {data['copied']}\n\n{body}\n")
    model = data["model"] or "manual"
    base = {"date": date, "engine": data["engine"], "model": model, "prompt_id": prompt["id"],
            "lang": prompt.get("lang", ""), "attempt": attempt}
    append_csv(os.path.join(args.dir, "fanouts.csv"), FANOUT_COLUMNS, [
        {**base, "intent": prompt.get("intent", ""), "position": i, "query": q}
        for i, q in enumerate(data["queries"], 1)])
    links = []
    for u in data["urls"]:
        inline = int(any(same_url(u["url"], i) for i in data["inline_links"]))
        links.append({**base, **{k: u[k] for k in ("rank", "url", "domain", "title", "snippet", "top",
                                                    "footnote", "widget", "more")},
                      "result_types": "|".join(u["result_types"]), "link_types": "|".join(u["link_types"]),
                      "refs": "|".join(u["refs"]), "inline": inline,
                      "site": int(is_site(u["domain"], args.site))})
    for url in data["inline_links"]:
        if not any(same_url(url, l["url"]) for l in links):
            domain = eng.domain_of(url)
            links.append({**base, "rank": "", "url": url, "domain": domain, "title": "", "snippet": "",
                          "result_types": "", "link_types": "inline", "refs": "", "top": 0, "footnote": 0,
                          "widget": 0, "more": 0, "inline": 1, "site": int(is_site(domain, args.site))})
    append_csv(os.path.join(args.dir, "links.csv"), LINK_COLUMNS, links)
    append_csv(os.path.join(args.dir, "citations.csv"), CITATION_COLUMNS, [
        {**base, "kind": "cited" if (l["top"] or l["footnote"] or l["inline"]) else "listed", "url": l["url"],
         "domain": l["domain"], "title": l["title"], "site": l["site"]} for l in links])
    site_top = int(any(l["site"] and (l["top"] or l["footnote"]) for l in links))
    site_inline = int(any(l["site"] and l["inline"] for l in links))
    named = resoneo.mentions(response, names)
    others = sorted({domain_brand(l["domain"]) for l in links if not l["site"]} - GENERIC_HOSTS - set(
        n.lower() for n in names))
    brands = resoneo.mentions(response, others)
    funnel = data["funnel"]
    append_csv(answers_path, ANSWER_COLUMNS, [{
        **base, "copied": data["copied"], "plan": data["plan"], "prompt": data["prompt"],
        "queries": len(data["queries"]), **{k: funnel.get(k) if funnel.get(k) is not None else "" for k in
                                            ("panel", "more", "top", "lead", "opened", "more_only")},
        "unique_domains": data["unique_domains"] or "", "unique_urls": data["unique_urls"] or "",
        "inline": len(data["inline_links"]), "site_listed": int(any(l["site"] for l in links)),
        "site_top": site_top, "site_inline": site_inline,
        "site_named": sum(n[1] for n in named) if response else "",
        "brands": "|".join(f"{b[0]}:{b[1]}" for b in brands), "file": f"answers/{name}.md"}])
    append_csv(os.path.join(args.dir, "runs.csv"), RUN_COLUMNS, [{
        **base, "status": "ok", "queries": len(data["queries"]), "citations": len(links),
        "site_cited": int(site_top or site_inline), "answer_chars": len(response), "error": "resoneo export"}])
    result["queries"] += len(data["queries"])
    result["links"] += len(links)
    return True


LABELS = {
    "en": {"title": "Captured answers", "answers": "answers", "site": "The site", "listed": "listed",
           "top": "top", "cited": "cited", "named": "named in the text", "yes": "yes", "no": "no", "unknown": "not measured (no answer text)",
           "searches": "Fan-out searches", "none": "none captured", "funnel": "Funnel", "panel": "sources panel",
           "lead": "lead citation", "opened": "opened", "more_only": "never leave « More »",
           "nature": "By result nature", "domains": "Top domains", "urls": "URLs", "sources": "Cited sources",
           "all_links": "All links", "brands": "Brands named in the answer", "text": "Answer text",
           "prompt": "Prompt", "engine": "Engine", "summary": "Summary", "rank": "#", "domain": "Domain",
           "page": "Page", "link": "Link type", "in_answers": "answers"},
    "fr": {"title": "Réponses capturées", "answers": "réponses", "site": "Le site", "listed": "listé",
           "top": "en haut", "cited": "cité", "named": "nommé dans le texte", "yes": "oui", "no": "non", "unknown": "non mesuré (pas de texte)",
           "searches": "Recherches lancées (fan-out)", "none": "aucune capturée", "funnel": "Entonnoir",
           "panel": "panneau des sources", "lead": "source principale", "opened": "ouvertes",
           "more_only": "jamais sorties de « More »", "nature": "Par nature de résultat",
           "domains": "Domaines les plus présents", "urls": "URL", "sources": "Sources citées",
           "all_links": "Tous les liens", "brands": "Marques nommées dans la réponse", "text": "Texte de la réponse",
           "prompt": "Question", "engine": "Moteur", "summary": "Synthèse", "rank": "#", "domain": "Domaine",
           "page": "Page", "link": "Type de lien", "in_answers": "réponses"},
}


def pct(part, whole):
    return f"{round(100 * part / whole)} %" if whole else "–"


def num(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def cmd_answers(args):
    """The captured answers as Markdown: a summary across answers, then one sheet per answer (Résoneo-style)."""
    answers = read_csv(os.path.join(args.dir, "answers.csv"))
    if args.prompt:
        answers = [a for a in answers if a["prompt_id"] in args.prompt.split(",")]
    if not answers:
        raise SystemExit(f"{args.dir}: no answers.csv rows (import Résoneo exports with import-resoneo first)")
    t = LABELS.get(args.lang, LABELS["en"])
    links = read_csv(os.path.join(args.dir, "links.csv"))
    fanouts = read_csv(os.path.join(args.dir, "fanouts.csv"))
    site = (args.site or "").removeprefix("www.")

    def key(row):
        return row["engine"], row["prompt_id"], str(row["attempt"])

    def flag(value):
        return t["yes"] if num(value) else t["no"]

    n = len(answers)
    lines = [f"# {t['title']} · {os.path.basename(os.path.normpath(args.dir))}", ""]
    if n > 1 or args.summary_only:
        total = {k: sum(num(a[k]) for a in answers) for k in ("panel", "top", "lead", "opened", "more_only")}
        lines += [f"## {t['summary']} ({n} {t['answers']})", "",
                  f"**{site}** : {t['listed']} {sum(num(a['site_listed']) for a in answers)}/{n} · "
                  f"{t['top']} {sum(num(a['site_top']) for a in answers)}/{n} · "
                  f"{t['cited']} {sum(num(a['site_inline']) or num(a['site_top']) for a in answers)}/{n} · "
                  f"{t['named']} {sum(1 for a in answers if num(a['site_named']))}/{n}", "",
                  f"{t['funnel']} : {t['panel']} {total['panel']} → {t['top']} {total['top']} "
                  f"({pct(total['top'], total['panel'])}) → {t['lead']} {total['lead']} "
                  f"({pct(total['lead'], total['panel'])}) → {t['opened']} {total['opened']} · "
                  f"{t['more_only']} {total['more_only']} ({pct(total['more_only'], total['panel'])})", "",
                  f"| {t['prompt']} | {t['engine']} | {t['searches']} | {t['panel']} | {t['top']} | {site} | "
                  f"{t['brands']} |", "|---|---|---|---|---|---|---|"]
        for a in answers:
            mark = (t["cited"] if num(a["site_top"]) or num(a["site_inline"]) else
                    t["listed"] if num(a["site_listed"]) else "–")
            if num(a["site_named"]):
                mark += f" · {t['named']}"
            brands = ", ".join(b.replace(":", " (") + ")" for b in a["brands"].split("|") if b) or "–"
            lines.append(f"| {a['prompt_id']} · {a['prompt'][:60]} | {a['engine']} {a['model']} | {a['queries']} | "
                         f"{a['panel']} | {a['top']} | {mark} | {brands} |")
        doms = {}
        for l in links:
            if not any(key(l) == key(a) for a in answers):
                continue
            d = doms.setdefault(l["domain"], {"answers": set(), "cited": set(), "urls": set()})
            d["answers"].add(key(l))
            d["urls"].add(l["url"])
            if num(l["top"]) or num(l["inline"]) or num(l["footnote"]):
                d["cited"].add(key(l))
        lines += ["", f"### {t['domains']}", "", f"| {t['domain']} | {t['in_answers']} | {t['cited']} | "
                  f"{t['urls']} |", "|---|---|---|---|"]
        for domain, d in sorted(doms.items(), key=lambda x: (-len(x[1]["answers"]), -len(x[1]["cited"]),
                                                              -len(x[1]["urls"]), x[0]))[:15]:
            mark = " ←" if is_site(domain, site) else ""
            lines.append(f"| {domain}{mark} | {len(d['answers'])} | {len(d['cited'])} | {len(d['urls'])} |")
        queries = Counter(f["query"] for f in fanouts if any(key(f) == key(a) for a in answers))
        lines += ["", f"### {t['searches']}", ""]
        lines += [f"- {q} ({c})" for q, c in queries.most_common(30)] or [f"- {t['none']}"]
        lines.append("")
    if args.summary_only:
        print("\n".join(lines))
        return 0
    for a in answers:
        mine = [l for l in links if key(l) == key(a)]
        queries = [f["query"] for f in fanouts if key(f) == key(a)]
        panel = num(a["panel"])
        lines += [f"## {a['prompt_id']} · {a['prompt']}", "",
                  f"{a['engine']} · {a['model']} · {a['plan']} · {a['copied'] or a['date']}", "",
                  f"**{site}** : {t['listed']} {flag(a['site_listed'])} · {t['top']} {flag(a['site_top'])} · "
                  f"{t['cited']} {flag(num(a['site_inline']) or num(a['site_top']))} · "
                  f"{t['named']} {flag(a['site_named']) if a['site_named'] != '' else t['unknown']}", "",
                  f"**{t['searches']}** ({len(queries)}) : " + ("; ".join(f"« {q} »" for q in queries)
                                                                   or t["none"]), "",
                  f"**{t['funnel']}** : {t['panel']} {a['panel']} → {t['top']} {a['top']} ({pct(num(a['top']), panel)})"
                  f" → {t['lead']} {a['lead']} ({pct(num(a['lead']), panel)}) → {t['opened']} {a['opened']} · "
                  f"{t['more_only']} {a['more_only']} ({pct(num(a['more_only']), panel)})", ""]
        cited = [l for l in mine if num(l["top"]) or num(l["inline"]) or num(l["footnote"])]
        if cited:
            lines += [f"**{t['sources']}**", "", f"| {t['rank']} | {t['page']} | {t['domain']} | {t['link']} |",
                      "|---|---|---|---|"]
            for l in cited:
                kinds = l["link_types"].replace("|", ", ") + (", inline" if num(l["inline"]) and
                                                             "inline" not in l["link_types"] else "")
                title = (l["title"] or l["url"]).replace("|", "/")
                lines.append(f"| {l['rank']} | [{title}]({l['url']}) | {l['domain']} | {kinds} |")
            lines.append("")
        doms = Counter(l["domain"] for l in mine)
        lines += [f"**{t['domains']}** : " + ", ".join(f"{d} ({c})" for d, c in doms.most_common(8)), ""]
        brands = ", ".join(b.replace(":", " (") + ")" for b in a["brands"].split("|") if b)
        lines += [f"**{t['brands']}** : {brands or '–'}", "", f"{t['text']} : {a['file']}", ""]
    print("\n".join(lines))
    return 0


def cmd_capture_template(args):
    """An empty capture file (the local inbox), with the columns the owner fills."""
    if os.path.exists(args.out):
        raise SystemExit(f"{args.out}: already exists")
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    write_csv(args.out, CAPTURE_COLUMNS, [])
    print(json.dumps({"file": args.out, "columns": CAPTURE_COLUMNS}))


def summarize(directory, site):
    runs = [r for r in read_csv(os.path.join(directory, "runs.csv")) if r["status"] == "ok"]
    fanouts = read_csv(os.path.join(directory, "fanouts.csv"))
    citations = read_csv(os.path.join(directory, "citations.csv"))
    answers_per_prompt = Counter(r["prompt_id"] for r in runs)

    groups = {}
    for row in fanouts:
        key = normalize(row["query"])
        if not key:
            continue
        group = groups.setdefault(key, {"query": row["query"], "count": 0, "answers": set(), "prompts": set(),
                                        "engines": set(), "langs": set(), "intents": set()})
        group["count"] += 1
        group["answers"].add((row["engine"], row["prompt_id"], row["attempt"]))
        group["prompts"].add(row["prompt_id"])
        group["engines"].add(row["engine"])
        group["langs"].add(row["lang"])
        if row.get("intent"):
            group["intents"].add(row["intent"])
    queries = []
    for key, g in groups.items():
        possible = sum(answers_per_prompt[p] for p in g["prompts"]) or 1
        queries.append({"query": g["query"], "normalized": key, "count": g["count"],
                        "answers": len(g["answers"]), "share": round(len(g["answers"]) / possible, 2),
                        "prompts": "|".join(sorted(g["prompts"])), "engines": "|".join(sorted(g["engines"])),
                        "langs": "|".join(sorted(g["langs"])), "intents": "|".join(sorted(g["intents"]))})
    queries.sort(key=lambda q: (-q["answers"], -q["count"], q["normalized"]))
    write_csv(os.path.join(directory, "queries.csv"),
              ["query", "normalized", "count", "answers", "share", "prompts", "engines", "langs", "intents"],
              queries)

    domains = {}
    for row in citations:
        d = domains.setdefault(row["domain"], {"domain": row["domain"], "citations": 0, "cited": 0,
                                               "answers": set(), "prompts": set(), "engines": set()})
        d["citations"] += 1
        d["cited"] += row.get("kind") == "cited"
        d["answers"].add((row["engine"], row["prompt_id"], row["attempt"]))
        d["prompts"].add(row["prompt_id"])
        d["engines"].add(row["engine"])
    domain_rows = [{"domain": d["domain"], "citations": d["citations"], "cited": d["cited"],
                    "answers": len(d["answers"]), "prompts": len(d["prompts"]),
                    "engines": "|".join(sorted(d["engines"])), "site": int(is_site(d["domain"], site))}
                   for d in domains.values() if d["domain"]]
    domain_rows.sort(key=lambda d: (-d["answers"], -d["citations"], d["domain"]))
    write_csv(os.path.join(directory, "domains.csv"),
              ["domain", "citations", "cited", "answers", "prompts", "engines", "site"], domain_rows)

    stats = {}
    for engine in sorted({r["engine"] for r in runs}):
        mine = [r for r in runs if r["engine"] == engine]
        cited = [r for r in mine if r["site_cited"] == "1"]
        stats[engine] = {
            "answers": len(mine),
            "models": sorted({r["model"] for r in mine}),
            "queriesPerAnswer": round(sum(int(r["queries"] or 0) for r in mine) / len(mine), 1),
            "answersWithoutQueries": sum(1 for r in mine if not int(r["queries"] or 0)),
            "siteCitedShare": round(len(cited) / len(mine), 2),
            "promptsCitingSite": sorted({r["prompt_id"] for r in cited}),
        }
    errors = [r for r in read_csv(os.path.join(directory, "runs.csv")) if r["status"] == "error"]
    result = {"site": site, "answers": len(runs), "errors": len(errors), "uniqueQueries": len(queries),
              "domains": len(domain_rows), "engines": stats,
              "topQueries": [q["query"] for q in queries[:15]],
              "topDomains": [d["domain"] for d in domain_rows[:10]]}
    answers = read_csv(os.path.join(directory, "answers.csv"))
    if answers:
        result["captures"] = {
            "answers": len(answers),
            "siteListed": sum(num(a["site_listed"]) for a in answers),
            "siteCited": sum(1 for a in answers if num(a["site_top"]) or num(a["site_inline"])),
            "siteNamed": sum(1 for a in answers if num(a["site_named"])),
            "funnel": {k: sum(num(a[k]) for a in answers) for k in ("panel", "top", "lead", "opened", "more_only")},
        }
    with open(os.path.join(directory, "stats.json"), "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    return result


def cmd_summarize(args):
    print(json.dumps(summarize(args.dir, args.site), ensure_ascii=False, indent=2))


def cmd_check(args):
    """Validate clusters.csv, written by the agent, against the run's queries."""
    path = os.path.join(args.dir, "clusters.csv")
    rows = read_csv(path)
    problems = []
    if not rows:
        problems.append(f"{path}: missing or empty")
    else:
        missing = [c for c in CLUSTER_COLUMNS if c not in rows[0]]
        if missing:
            problems.append(f"missing columns: {', '.join(missing)}")
        known = {normalize(q["query"]) for q in read_csv(os.path.join(args.dir, "queries.csv"))}
        ids = Counter(r.get("cluster_id", "") for r in rows)
        for row in rows:
            cid = row.get("cluster_id", "")
            if not cid or ids[cid] > 1:
                problems.append(f"cluster_id {cid!r}: empty or duplicated")
            if row.get("coverage") not in COVERAGE:
                problems.append(f"{cid}: coverage must be one of {', '.join(sorted(COVERAGE))}")
            if row.get("coverage") in ("covered", "partial") and not row.get("page"):
                problems.append(f"{cid}: a covered or partial cluster names its page")
            if row.get("coverage") in ("partial", "missing") and not row.get("proposal"):
                problems.append(f"{cid}: a partial or missing cluster carries a proposal id")
            invented = [q for q in (row.get("queries") or "").split("|")
                        if q.strip() and known and normalize(q) not in known]
            if invented:
                problems.append(f"{cid}: queries not in queries.csv: {'; '.join(invented[:3])}")
    print(json.dumps({"ok": not problems, "clusters": len(rows), "problems": problems}, ensure_ascii=False,
                     indent=2))
    return 1 if problems else 0


def cmd_compare(args):
    old, new = summarize_or_load(args.old), summarize_or_load(args.new)
    old_q = {q["normalized"]: q for q in read_csv(os.path.join(args.old, "queries.csv"))}
    new_q = {q["normalized"]: q for q in read_csv(os.path.join(args.new, "queries.csv"))}
    lines = [f"# Fan-out: {os.path.basename(os.path.normpath(args.old))} → "
             f"{os.path.basename(os.path.normpath(args.new))}", "",
             "| Engine | Answers | Site cited (before) | Site cited (after) |", "|---|---|---|---|"]
    for engine in sorted(set(old["engines"]) | set(new["engines"])):
        before, after = old["engines"].get(engine, {}), new["engines"].get(engine, {})
        lines.append(f"| {engine} | {after.get('answers', 0)} | {before.get('siteCitedShare', '–')} | "
                     f"{after.get('siteCitedShare', '–')} |")
    appeared = sorted((k for k in new_q if k not in old_q), key=lambda k: -int(new_q[k]["answers"]))[:15]
    gone = sorted((k for k in old_q if k not in new_q), key=lambda k: -int(old_q[k]["answers"]))[:15]
    lines += ["", "## New frequent searches", ""]
    lines += [f"- {new_q[k]['query']} ({new_q[k]['answers']})" for k in appeared] or ["- none"]
    lines += ["", "## Searches no longer seen", ""]
    lines += [f"- {old_q[k]['query']} ({old_q[k]['answers']})" for k in gone] or ["- none"]
    print("\n".join(lines))


def cmd_trend(args):
    """How often the site is cited, run after run (the weekly view): one row per run directory, one column per engine."""
    dirs = sorted(d for d in os.listdir(args.reports)
                  if d.startswith("fanout-") and os.path.isdir(os.path.join(args.reports, d))
                  and os.path.exists(os.path.join(args.reports, d, "runs.csv")))[-args.last:]
    if not dirs:
        raise SystemExit(f"{args.reports}: no fanout-* run with a runs.csv")
    stats = {d: summarize_or_load(os.path.join(args.reports, d)) for d in dirs}
    engines = sorted({e for s in stats.values() for e in s.get("engines", {})})
    lines = ["# Site cited, run after run", "",
             "| Run | " + " | ".join(engines) + " |", "|---|" + "---|" * len(engines)]
    for d in dirs:
        cells = []
        for e in engines:
            s = stats[d]["engines"].get(e)
            cells.append(f"{round(s['siteCitedShare'] * 100)} % ({s['answers']})" if s else "–")
        lines.append(f"| {d.removeprefix('fanout-')} | " + " | ".join(cells) + " |")
    lines += ["", "Share of answers citing the site (answers). One run is a sample: read the trend over 3 runs or more."]
    print("\n".join(lines))


def summarize_or_load(directory):
    path = os.path.join(directory, "stats.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    return summarize(directory, "")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("engines")
    plan = sub.add_parser("plan")
    plan.add_argument("--prompts", required=True)
    plan.add_argument("--engines", required=True)
    plan.add_argument("--runs", type=int, default=3)
    plan.add_argument("--only")
    run = sub.add_parser("run")
    run.add_argument("--prompts", required=True)
    run.add_argument("--dir", required=True)
    run.add_argument("--site", required=True)
    run.add_argument("--engines", required=True)
    run.add_argument("--runs", type=int, default=3)
    run.add_argument("--model", action="append", help="engine=model, repeatable")
    run.add_argument("--only", help="comma-separated prompt ids")
    run.add_argument("--delay", type=float, default=1.0)
    imp = sub.add_parser("import")
    imp.add_argument("--file", required=True)
    imp.add_argument("--dir", required=True)
    imp.add_argument("--site", required=True)
    imp.add_argument("--since", help="keep the rows captured on or after this date (YYYY-MM-DD)")
    res = sub.add_parser("import-resoneo")
    res.add_argument("--file", required=True, nargs="+", help="Résoneo « Copy all data » .txt files or folders")
    res.add_argument("--dir", required=True)
    res.add_argument("--site", required=True)
    res.add_argument("--brand", action="append", help="the site's brand names, comma-separated (default: domain)")
    res.add_argument("--lang", default="fr", help="language of ad-hoc prompts")
    ans = sub.add_parser("answers")
    ans.add_argument("--dir", required=True)
    ans.add_argument("--site", required=True)
    ans.add_argument("--prompt", help="comma-separated prompt ids")
    ans.add_argument("--lang", default="en", choices=sorted(LABELS))
    ans.add_argument("--summary-only", action="store_true")
    tmpl = sub.add_parser("capture-template")
    tmpl.add_argument("--out", required=True)
    summ = sub.add_parser("summarize")
    summ.add_argument("--dir", required=True)
    summ.add_argument("--site", required=True)
    check = sub.add_parser("check")
    check.add_argument("--dir", required=True)
    comp = sub.add_parser("compare")
    comp.add_argument("--old", required=True)
    comp.add_argument("--new", required=True)
    trend = sub.add_parser("trend")
    trend.add_argument("--reports", required=True)
    trend.add_argument("--last", type=int, default=8)
    args = parser.parse_args(argv)
    handler = {"engines": cmd_engines, "plan": cmd_plan, "run": cmd_run, "import": cmd_import,
               "summarize": cmd_summarize, "check": cmd_check, "compare": cmd_compare,
               "capture-template": cmd_capture_template, "trend": cmd_trend,
               "import-resoneo": cmd_import_resoneo, "answers": cmd_answers}[args.command]
    return handler(args) or 0


if __name__ == "__main__":
    sys.exit(main())
