#!/usr/bin/env python3
"""Capture and summarize the search fan-out of AI engines for a list of prompts. Everything is CSV.

Usage:
    fanout.py engines
    fanout.py plan      --prompts prompts.csv --engines gemini,openai [--runs 3]
    fanout.py run       --prompts prompts.csv --dir RUN_DIR --site example.com --engines gemini [--runs 3]
                        [--model gemini=gemini-2.5-flash] [--only P01,P02] [--delay 1]
    fanout.py import    --file capture.csv --dir RUN_DIR --site example.com [--since YYYY-MM-DD]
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

PROMPT_COLUMNS = ["id", "lang", "intent", "prompt", "source"]
RUN_COLUMNS = ["date", "engine", "model", "prompt_id", "lang", "attempt", "status", "queries", "citations",
               "site_cited", "answer_chars", "error"]
FANOUT_COLUMNS = ["date", "engine", "model", "prompt_id", "lang", "intent", "attempt", "position", "query"]
CITATION_COLUMNS = ["date", "engine", "model", "prompt_id", "attempt", "kind", "url", "domain", "title", "site"]
CLUSTER_COLUMNS = ["cluster_id", "label", "intent", "langs", "queries", "frequency", "engines", "prompts",
                   "coverage", "page", "file", "evidence", "cited_instead", "proposal"]
COVERAGE = {"covered", "partial", "missing", "out-of-scope"}
CAPTURE_COLUMNS = ["date", "engine", "prompt_id", "attempt", "query", "url"]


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
               "capture-template": cmd_capture_template, "trend": cmd_trend}[args.command]
    return handler(args) or 0


if __name__ == "__main__":
    sys.exit(main())
