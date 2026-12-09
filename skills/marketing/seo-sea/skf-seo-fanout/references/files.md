# Files of a run

One folder per run: `<paths.reports>fanout-<YYYY-MM-DD>/`. Plain UTF-8 CSV with a header line, readable in any
spreadsheet; lists inside a cell are separated by `|`. The scripts append, never rewrite, the capture files: a
stopped run is started again with the same command.

| File | Written by | One line per |
|---|---|---|
| `prompts.csv` | the agent (step 2), validated by the owner | prompt |
| `runs.csv` | `fanout.py run` / `import` | answer asked (or failed) |
| `fanouts.csv` | `fanout.py run` / `import` | search query an engine ran |
| `citations.csv` | `fanout.py run` / `import` | page an engine read (`source`) or cited (`cited`) |
| `raw/` | `fanout.py run` | — the engine's raw JSON answer, `<engine>-<prompt>-<attempt>.json` |
| `queries.csv` | `fanout.py summarize` | unique query (after normalizing case, accents, punctuation) |
| `domains.csv` | `fanout.py summarize` | cited domain |
| `stats.json` | `fanout.py summarize` | — totals per engine |
| `pages.csv`, `pages.jsonl` | `pages.py fetch` | page of the site |
| `candidates.csv` | `pages.py match` | query, with its closest pages |
| `clusters.csv` | the agent (step 4), checked by `fanout.py check` | cluster of queries |
| `report.md` | the agent (step 5) | — |
| `inbox.csv` | the agent, from the capture sheet (`geo.capture.source: sheet`) | row of the sheet's `Captures` tab, as read |
| `answers.csv` | `fanout.py import-resoneo` | captured answer: `date, copied, engine, model, plan, prompt_id, attempt, prompt, queries, panel, more, top, lead, opened, more_only, unique_domains, unique_urls, inline, site_listed, site_top, site_inline, site_named, brands, file` — the Résoneo funnel, whether the site is listed in the sources panel, in its top section, linked in the text, named in the text (count), and the other brands named (`Name:count`) |
| `links.csv` | `fanout.py import-resoneo` | link of an answer's sources panel, or linked in its text: `rank, url, domain, title, snippet, result_types, link_types, refs, top, footnote, widget, more, inline, site` |
| `answers/` | `fanout.py import-resoneo` | the answer's text as the reader saw it (`<engine>-<prompt_id>-<attempt>.md`); `raw/` keeps the report as exported |
| `capture.csv` | `fanout.py import` | manual capture row this run imported (`date, engine, prompt_id, attempt, query, url`) |

In `citations.csv`, an imported Résoneo link is `cited` when it is in the panel's top section, a footnote or linked
in the text, `listed` when it only sits in the panel (« More »). Outside the run folders, the capture **inbox** (`engines.md`, Where the captures arrive): `geo.capture.file`
(`.seo/geo-captures.csv`) or the Google Sheet `geo.capture.sheetId`, filled by the owner week after week with the
columns of `capture.csv`.

## prompts.csv

`id` (`P01`… — kept from one run to the next), `lang` (ISO 639-1), `intent` (`discovery`, `comparison`,
`alternative`, `pricing`, `integration`, `trust`, `results`, `brand`), `prompt`, `source` (`previous`,
`search-console`, `profile`, `owner`).

## runs.csv

`date`, `engine`, `model`, `prompt_id`, `lang`, `attempt`, `status` (`ok` or `error`), `queries`, `citations`,
`site_cited` (1 when a page of the site is among the citations), `answer_chars`, `error`.

## fanouts.csv

`date`, `engine`, `model`, `prompt_id`, `lang`, `intent`, `attempt`, `position` (order of the search in the
answer), `query`.

## citations.csv

`date`, `engine`, `model`, `prompt_id`, `attempt`, `kind` (`source`: returned by a search; `cited`: cited in the
answer — Gemini only gives the sources it grounded on), `url`, `domain`, `title`, `site` (1 for the site's own).

## queries.csv

`query` (first spelling seen), `normalized`, `count` (times run), `answers` (answers that ran it), `share`
(`answers` divided by all the answers to the prompts that produced it, all engines: 1.0 means every answer searched
it), `prompts`, `engines`, `langs`, `intents`. Sorted by `answers`.

## domains.csv

`domain`, `citations`, `cited`, `answers`, `prompts`, `engines`, `site`.

## clusters.csv

| Column | Meaning |
|---|---|
| `cluster_id` | `C01`, `C02`… |
| `label` | The intent in a few words, in `style.reportLanguage` (« Prix pour une petite boutique ») |
| `intent` | One of the prompt intents |
| `langs` | Languages of its queries |
| `queries` | Its queries, exactly as in `queries.csv`, `|`-separated |
| `frequency` | Sum of the `answers` of its queries |
| `engines`, `prompts` | Where it came from |
| `coverage` | `covered` (a page answers it plainly), `partial` (a page touches it without answering), `missing` (no page), `out-of-scope` (not for this site, or excluded) |
| `page`, `file` | The page that answers or should answer it (URL), and its source file in mode `repo` |
| `evidence` | Why this coverage: the heading or sentence found, or what is missing |
| `cited_instead` | Domains cited for these queries when the site is not |
| `proposal` | The proposal id (`A1`…) for a `partial` or `missing` cluster, `-` when the owner should not act on it |
