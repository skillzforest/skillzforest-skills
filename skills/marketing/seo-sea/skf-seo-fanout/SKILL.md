---
name: skf-seo-fanout
description: "GEO audit of what AI answer engines really search for — writes the buyer prompts a site's customers ask ChatGPT, Gemini, Claude or Perplexity, asks them to the engines whose API key is set (Gemini with Google Search grounding, OpenAI web search, Claude web search) several times each, captures every search query the engine fans out to and every page it cites, or imports the captures the owner makes by hand with a browser extension, from Résoneo reports dropped in a folder or a Google Drive folder, or from a local CSV or a Google Sheet, all in CSV; groups the fan-out queries by intent, compares them with the site's pages, shows who gets cited instead, and writes a report with before/after text proposals for the owner to choose from; then opens one ticket per page to change (GitHub issues, Jira or a Google Sheet) for skf-github-issue-fix or the owner. Re-run every week, every month or on demand, it measures what changed and how often the site is cited, run after run. Use it whenever someone wants to optimize for AI search (GEO, AEO, LLMO), understand query fan-out, see what ChatGPT, Gemini or Claude search for and cite, find why AI answers cite competitors, adapt site wording to AI answers, or runs /skf-seo-fanout."
---

# SEO fan-out (GEO)

**Which site**: the one whose workspace you are in; when that is not obvious, ask the owner first —
`../skf-seo-profile/references/profile.md`, Which site.

When an AI engine answers a question with web search, it does not search the question: it **fans it out** into
several searches (« prix », « comparatif », « avis », « RGPD »…), reads the pages those searches return and cites a
few. A page is cited when it answers one of those sub-questions plainly. This skill finds those searches for the
questions the site's buyers ask, shows which the site answers and which it does not, and turns the gaps into
precise changes the owner chooses.

```text
skf-seo-fanout  1. engines ─ 2. prompts ◀ owner validates ─ 3. capture (API, or the owner's inbox: Résoneo reports, CSV or Google Sheet)
                ─ 4. analysis ─ 5. report ◀ owner chooses ─ 6. tickets → skf-github-issue-fix (pull request ◀ owner
                reviews) or the owner (CMS) ─ 7. what changed, at geo.cadence: every week, every month or on demand
```

Everything about the site is in `.seo/profile.json` (`../skf-seo-profile/references/profile.md`); no profile → run
`skf-seo-profile` first. Read [`references/engines.md`](references/engines.md) (engines, keys, costs),
[`references/files.md`](references/files.md) (the CSV files), [`references/analysis.md`](references/analysis.md)
(grouping and coverage), [`references/report.md`](references/report.md) and
[`references/ticket.md`](references/ticket.md). Scripts are in `scripts/` (standard-library Python, no install):
`fanout.py` (engines, plan, run, import, summarize, check, compare) and `pages.py` (fetch, match).

Write the report, tickets and messages in `style.reportLanguage`; prompts and proposed texts in each site language.

## Guardrails

- **Keys never in the conversation.** The scripts read `GEMINI_API_KEY` (or `GOOGLE_API_KEY`), `OPENAI_API_KEY`,
  `ANTHROPIC_API_KEY` from the environment and never print them. Never ask the owner to paste a key, never write one
  in a file of the workspace, the profile, a report or a ticket: tell them the variable name and where to set it.
- **Paid calls only with the owner's yes.** Before a run, show `fanout.py plan` (calls per engine) and, for a paid
  engine, the order of magnitude of its cost from `engines.md`; run only what the owner accepted.
- **No automated use of consumer chat apps.** chatgpt.com, perplexity.ai, gemini.google.com and claude.ai are read
  by the owner, by hand, with a capture extension or the GEO capture bookmark, then imported (`fanout.py import`). Never drive them with a
  browser automation.
- **Nothing invented.** Every query in the report comes from `fanouts.csv`; every "cited instead" from
  `citations.csv`; every product claim in a proposal from `facts`. A query the engines never ran is not a finding.
- **This skill proposes, it does not edit the site.** No commit, no pull request: the changes go through the
  tickets (`skf-github-issue-fix`, or the owner in their CMS). Never target `topics.exclude`.
- An engine's fan-out is a **sample**: engines vary from one answer to the next. Ask each prompt several times
  (`geo.runsPerPrompt`, default 3) and weigh a query by how many answers ran it, never by one answer.

## 1. Engines

1. `python3 scripts/fanout.py engines`: which engines have a key here. Say it to the owner in one line each.
2. None: propose, in this order — a **Gemini** key (free quota, the closest to Google's AI Overviews and AI Mode;
   created in two minutes on aistudio.google.com, « Get API key »), then OpenAI and Anthropic keys for ChatGPT- and
   Claude-like fan-outs (paid). Tell them where to set it (`engines.md`, Where keys go). Meanwhile, or for an engine
   without a key, the **manual capture** (`engines.md`, Manual capture) is always possible.
3. Keep the engines chosen in the profile's `geo.engines` (`profile.md`, section `geo`).
4. Manual captures: ask where the owner wants to drop them — `folder` (Résoneo « Copy all data » reports in a
   workspace folder, the preferred one), `drive` (the same reports in a Google Drive folder), or CSV rows: `local`
   (a CSV in the workspace) or `sheet` (a Google Sheet) — and set it up (`engines.md`, Where the captures arrive): create
   the inbox, put the prompts to ask in it (the sheet's `Questions` tab, or the list in your answer), give the
   extension's link, and say to capture in a temporary chat. Keep the choice in `geo.capture`.
5. Ask how often to measure (`geo.cadence`): `weekly`, `monthly` or `on-demand`.

## 2. Prompts (the owner validates)

Write `<paths.reports>fanout-<YYYY-MM-DD>/prompts.csv` (`files.md`): `geo.prompts` prompts (default 30), spread
over the site's languages and over the buyer's intents — discovery (« quel outil pour… »), comparison and
alternatives (« X ou Y », « alternative à X »), price, integration with the platforms in `facts`, trust and
compliance (RGPD, données, support), results (« est-ce que ça marche », « exemples »). Sources, in order:

1. the previous run's prompts (`<paths.reports>fanout-*/prompts.csv`), kept with the same ids so runs compare;
2. Search Console: the « Generative AI features » query groups of the Insights report when the owner sees them
   (Google does not show single queries there), and long, question-like queries of the Performance report
   (regex `^(\S+\s){5,}`) — through `sources.searchConsole`;
3. `topics.target` themes and seeds, `topics.competitors`, `site.audience`, `facts`;
4. the owner's own questions.

Prompts are written as a buyer types them to a chatbot (a full question, with their context: « je vends des
chaussures sur Shopify, 200 commandes par mois… »), never as keywords, and never name the site unless the intent is
about it (« avis LIKYLY »: at most two prompts). Show the list (a table: id, language, intent, prompt) and wait for
the owner's changes before any call.

## 3. Capture

```bash
python3 scripts/fanout.py plan --prompts <dir>/prompts.csv --engines gemini,openai --runs 3
python3 scripts/fanout.py run  --prompts <dir>/prompts.csv --dir <dir> --site <site domain> --engines gemini,openai --runs 3
```

A run can be stopped and started again: answers already captured are skipped. A bad key or an unknown model stops
that engine only (`stoppedEngines`): say so; HTTP 429 on every Gemini call is a key without grounded quota
(`engines.md`, Costs). Résoneo reports: `fanout.py import-resoneo --file <folder> --dir <dir> --site <domain>
--brand "<names>"`, then `fanout.py answers --dir <dir> --site <domain> --lang <report language>` for the sheets
(`engines.md`, Where the captures arrive). CSV rows: read the inbox (`geo.capture`: the local CSV, or the sheet's `Captures`
tab saved as `<dir>/inbox.csv`) and import the rows since the previous run: `fanout.py import --file <inbox>
--dir <dir> --site <domain> --since <date>` (`engines.md`, Where the captures arrive). No row since the previous
run and no engine with a key: say so and stop there, nothing to measure. Then:

```bash
python3 scripts/fanout.py summarize --dir <dir> --site <domain>
```

## 4. Analysis

Follow `references/analysis.md`:

1. Read `stats.json`, `queries.csv`, `domains.csv`.
2. Read the site: mode `repo`, the files of `repo.pages` and the content folders; and in every mode
   `python3 scripts/pages.py fetch --sitemap <site>/sitemap.xml --out <dir>` then `pages.py match --dir <dir>` for a
   shortlist of candidate pages per query.
3. Group the queries into **clusters** of one intent each, decide each cluster's coverage on the site after reading
   the candidate page (`covered`, `partial`, `missing`, `out-of-scope`), and note who is cited instead.
4. Write `clusters.csv`, then `python3 scripts/fanout.py check --dir <dir>` until it passes.
5. For every `partial` or `missing` cluster worth it (frequency, intent close to buying, fit with `site.pitch`),
   write a **proposal**: the page to change (or a page to create), the exact current text when there is one, and
   the new heading and passage in every site language, from `facts` only.

## 5. Report (the owner chooses)

Write `<dir>/report.md` following `references/report.md` and show it: what the engines search, what the site
answers, who is cited instead, then the proposals numbered **A1, A2…** with their before/after. Ask the owner which
proposals to keep (all, some, with changes). Nothing is ticketed before that answer. When the runtime can show a
page (an artifact, a document), offer it for the report; the Markdown file stays the reference.

## 6. Tickets

One ticket per **page** for the proposals kept (several proposals on one page are one ticket), in the profile's
tracker (`../skf-seo-profile/references/tracker.md`), body from `references/ticket.md`:

- id `geo:<page path>` (or `geo:new:<slug>` for a page to create), who `agent` when the page lives in the repository
  (mode `repo`), `owner` otherwise; priority `P2` (`P1` when the page is the one a buying-intent cluster points to
  and the site is never cited);
- GitHub: `python3 ../skf-seo-profile/scripts/tracker_github.py upsert --repo <tracker.repo> --id geo:<path>
  --title "…" --who agent --priority P2 --body-file <file>`; the ticket is then ready for `skf-github-issue-brief`
  and `skf-github-issue-fix` (with the profile's `fix` feature, the owner adds `claude:fix` to start it).

Proposals not kept are listed at the end of the report as « non retenues », with the reason the owner gave.

## 7. Next run: what changed

Run the skill again at `geo.cadence`, with the same prompts and ids:

- **`weekly`**: a short run every week. Capture (API engines, and the inbox rows since the previous run), analyse
  only what is new, and write a short report: « Évolution », « En bref », the new or changed clusters, and
  proposals only for a gap not already in an open `geo:` ticket (a gap already ticketed is updated, never doubled).
  A week is a sample, and engines take more than a week to read a changed page: judge a change on the trend over
  three runs or more (`fanout.py trend`), never on one week. With API engines only, a scheduled task can do it
  (`skf-seo-setup`, key as the environment's secret); with manual captures, remind the owner the day before
  (`notify`) to fill the inbox.
- **`monthly`** or **`on-demand`**: run again 4 to 6 weeks after the changes are online.

Then, whatever the cadence:

- `python3 scripts/fanout.py compare --old <previous dir> --new <dir>`: how often the site is cited, per engine;
  searches that appeared or vanished; `python3 scripts/fanout.py trend --reports <paths.reports>`: the share of
  answers citing the site, run after run (the last 8);
- Search Console, « Generative AI features » report (AI Overviews and AI Mode together): impressions and clicks of
  the changed pages, before and after their change date (Pages tab, filter on the URL) — through
  `sources.searchConsole` when its API returns that report, otherwise ask the owner for a screenshot or an export;
- open `geo:` tickets: done, waiting, abandoned.

Add a « Évolution » section at the top of the report, and close `geo:` tickets whose page is now cited.

## 8. Wrap up

Update the profile's `geo` block (`lastRun`, engines, prompts count, `cadence`, `capture`) and validate it
(`../skf-seo-profile/scripts/validate_profile.py`). Commit `<dir>` (CSV, report; not `raw/` when the profile's
repository is public — it holds full answers) and the profile: mode `repo` on a branch
`<repo.branchPrefix>fanout-<date>` with a pull request, otherwise on the workspace's base branch. Notify
(`notify`) and answer in a few lines: engines and answers captured, how often the site is cited per engine, the
three clusters that matter most, the tickets opened (links), and the date of the next run (`geo.cadence`).
