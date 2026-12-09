#!/usr/bin/env python3
"""The owner's weekly ChatGPT session with Résoneo's « Search & fan-out capture » extension.

Usage:
    session.py todo --dir RUN_DIR --folder CAPTURES_DIR [--count 10] [--only P01,P02] [--json]
    session.py save --dir RUN_DIR --folder CAPTURES_DIR --site example.com [--brand "Example"] [--file EXPORT.txt]

todo  the prompts still to ask this week (not in RUN_DIR/answers.csv nor among the reports already in the folder),
      as a Markdown checklist for the owner: the text to paste, the file name to save the report as.
save  one « Copy all data » report (a file, or stdin when the owner pasted it in the conversation) checked and
      saved in the captures folder under a stable name (<date>-<prompt id>-<n>.txt), with warnings to pass on.
Standard library only; the report parser and the import are skf-seo-fanout's (scripts/resoneo.py, fanout.py).
"""

import argparse
import json
import os
import re
import sys

FANOUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "skf-seo-fanout", "scripts")
sys.path.insert(0, os.path.abspath(FANOUT))
import fanout  # noqa: E402
import resoneo  # noqa: E402


def reports(folder):
    """The reports already in the captures folder: [(path, parsed)]."""
    found = []
    if not os.path.isdir(folder):
        return found
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if name.startswith(".") or not name.lower().endswith((".txt", ".md")) or not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        if resoneo.is_report(text):
            found.append((path, resoneo.parse(text)))
    return found


def captured(directory, folder):
    """Normalized prompt texts already captured: imported in the run, or waiting in the folder."""
    done = {fanout.normalize(a["prompt"]) for a in fanout.read_csv(os.path.join(directory, "answers.csv"))}
    return done | {fanout.normalize(d["prompt"]) for _, d in reports(folder)}


def cmd_todo(args):
    prompts = fanout.load_prompts(os.path.join(args.dir, "prompts.csv"))
    prompts = [p for p in prompts if p.get("source") != "adhoc"]
    if args.only:
        wanted = args.only.split(",")
        prompts = [p for p in prompts if p["id"] in wanted]
    done = captured(args.dir, args.folder)
    asked = [p for p in prompts if fanout.normalize(p["prompt"]) in done]
    todo = [p for p in prompts if fanout.normalize(p["prompt"]) not in done]
    if not args.only:
        todo = todo[:max(0, args.count - len(asked))]
    if args.json:
        print(json.dumps({"done": [p["id"] for p in asked], "todo": [
            {"id": p["id"], "prompt": p["prompt"]} for p in todo]}, ensure_ascii=False, indent=2))
        return 0
    lines = [f"Déjà capturées : {len(asked)} · à faire : {len(todo)}", ""]
    for p in todo:
        lines += [f"- [ ] **{p['id']}** ({p.get('intent') or '–'})", "", "  ```", f"  {p['prompt']}", "  ```", ""]
    print("\n".join(lines) if todo else f"Déjà capturées : {len(asked)} · rien à faire cette semaine.")
    return 0


def cmd_save(args):
    if args.file and args.file != "-":
        with open(args.file, encoding="utf-8") as handle:
            text = handle.read()
    else:
        text = sys.stdin.read()
    if not resoneo.is_report(text):
        raise SystemExit("not a « Copy all data » report: it starts with « Search & fan-out capture »")
    data = resoneo.parse(text)
    if not data["prompt"]:
        raise SystemExit("the report has no « User prompt »: copy it again once the answer is complete")
    for path, other in reports(args.folder):
        if (other["copied"], fanout.normalize(other["prompt"])) == (data["copied"], fanout.normalize(data["prompt"])):
            print(json.dumps({"saved": None, "alreadyThere": path}, ensure_ascii=False, indent=2))
            return 0
    prompts = fanout.read_csv(os.path.join(args.dir, "prompts.csv"))
    prompt = next((p for p in prompts if fanout.normalize(p["prompt"]) == fanout.normalize(data["prompt"])), None)
    warnings = []
    if prompt:
        pid = prompt["id"]
    else:
        pid = "adhoc-" + re.sub(r"[^a-z0-9]+", "-", fanout.normalize(data["prompt"]))[:40].strip("-")
        warnings.append("prompt not in the week's list: typed differently? It will be imported as an ad-hoc prompt")
    date = data["date"] or "undated"
    os.makedirs(args.folder, exist_ok=True)
    n = 1
    while os.path.exists(os.path.join(args.folder, f"{date}-{pid}-{n}.txt")):
        n += 1
    path = os.path.join(args.folder, f"{date}-{pid}-{n}.txt")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text if text.endswith("\n") else text + "\n")
    if not data["queries"]:
        warnings.append(f"no fan-out search shown (model {data['model'] or 'unknown'}): some models hide them")
    if not data["urls"]:
        warnings.append("no sources: the answer did not search the web")
    links = [u for u in data["urls"] if fanout.is_site(u["domain"], args.site)]
    named = resoneo.mentions(resoneo.clean(data["response"]), fanout.brand_names(args.site, args.brand))
    if named and not links:
        warnings.append("the site is named but in no source: the account's memory? capture in a temporary chat")
    print(json.dumps({"saved": path, "prompt_id": prompt["id"] if prompt else None, "model": data["model"],
                      "queries": len(data["queries"]), "sources": data["funnel"].get("panel"),
                      "siteListed": bool(links), "siteNamed": bool(named), "warnings": warnings},
                     ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    todo = sub.add_parser("todo")
    todo.add_argument("--dir", required=True)
    todo.add_argument("--folder", required=True)
    todo.add_argument("--count", type=int, default=10)
    todo.add_argument("--only")
    todo.add_argument("--json", action="store_true")
    save = sub.add_parser("save")
    save.add_argument("--dir", required=True)
    save.add_argument("--folder", required=True)
    save.add_argument("--site", required=True)
    save.add_argument("--brand", action="append")
    save.add_argument("--file")
    args = parser.parse_args(argv)
    return {"todo": cmd_todo, "save": cmd_save}[args.command](args) or 0


if __name__ == "__main__":
    sys.exit(main())
