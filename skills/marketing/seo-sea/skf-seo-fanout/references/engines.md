# Engines

Each engine is asked the prompt with its own web search tool on. What it searched comes back in a field of the
answer: that is the fan-out. No engine exposes the fan-out of its consumer app (chatgpt.com, AI Mode,
claude.ai…) through an API; the API answers are the closest measurable sample of it, which is why prompts are asked
several times and why a manual capture of the consumer app is welcome next to them.

| Engine (`--engines`) | Key (environment variable) | Model by default | Where the searches are | What it stands for |
|---|---|---|---|---|
| `gemini` | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | `auto`: the newest `gemini-X-flash` the key can use | `candidates[0].groundingMetadata.webSearchQueries`; cited sites in `groundingChunks[].web` (the URI is a Google redirect, the title is the site's domain) | Google: AI Overviews, AI Mode, Gemini |
| `openai` | `OPENAI_API_KEY` | `gpt-5-mini` | `output[]` items `web_search_call` → `action.query` (or `action.queries`); sources with `include: web_search_call.action.sources`; cited pages in the message's `url_citation` annotations | ChatGPT search |
| `anthropic` | `ANTHROPIC_API_KEY` | `claude-opus-5-5` | `server_tool_use` blocks named `web_search` → `input.query` (with dynamic filtering, `web_search(...)` calls inside the code it runs); results in `web_search_tool_result`; cited pages in the text's `citations` | Claude with web search |

Change a model with `--model engine=model` (repeatable), e.g. `--model anthropic=claude-haiku-5-5` for a cheaper
Claude run, and keep the choice in the profile's `geo.models`. The script resumes Claude's server-side loop when it
pauses (`pause_turn`), and on Claude Opus 5.x, Sonnet 5.5 and Fable it turns on the server-side refusal fallback.
`SKF_FANOUT_ANTHROPIC_TOOL=web_search_20250305` selects the basic web search tool (no dynamic filtering; needed for
models older than Claude 4.6).

## Costs (order of magnitude — check the provider's price page before a large run)

A run is `prompts × runsPerPrompt` answers per engine: 30 × 3 = 90.

| Engine | Billing | 90 answers |
|---|---|---|
| Gemini, Google AI Studio key | a free daily quota of grounded requests on the free tier; beyond it, billed per grounded request | usually free; some keys get no free grounded quota: every call fails with HTTP 429 while a call without search passes — the owner turns on billing for the key's project (aistudio.google.com, Billing) |
| OpenAI `gpt-5-mini` | tokens plus a price per web search call | a few dollars |
| Claude Opus 5.5 | tokens ($4 / $20 per million) plus a price per search; search results are read as input tokens | around ten to twenty-five dollars |
| Claude Haiku 5.5 | tokens ($0.10 / $0.50 per million) plus a price per search | about one dollar |

Say the figure to the owner before a paid run and wait for their yes. Run the paid engines on a few prompts first
(`--only P01,P02`) when the owner hesitates.

## Where keys go

- **On the owner's machine**: in their shell profile (`export GEMINI_API_KEY=…` in `~/.zshrc`), or in the
  workspace's ignored env file when the project loads one (check `.gitignore` covers it). They type it themselves.
- **Cloud environment of a scheduled task**: as an environment variable (secret) of that environment.
- Never in the profile, a report, a ticket, a commit or the conversation.

Where to get one: Gemini — aistudio.google.com, « Get API key » (a Google account, no card for the free tier);
OpenAI — platform.openai.com, API keys (prepaid credit); Anthropic — `ant auth login` signs in without a key, or
platform.claude.com, API keys (prepaid credit).

## Manual capture

For an engine or an app without an API here (chatgpt.com, Perplexity, AI Mode in Google, claude.ai), the owner asks
the prompts themselves and records what the app searched:

- **ChatGPT**: the GEO capture bookmark (`skf-seo-resoneo/capture/`): one click in the open conversation downloads it as
  `geo-chatgpt-<date>-<id>.json` (searches, every source, cited pages, answer text). Read by `import-resoneo` like a report.
- **ChatGPT**, alternative: the « Search & fan-out capture » Chrome extension by Résoneo
  (https://chromewebstore.google.com/detail/hlpghnnocnclmnkhmoacpoejpebfeifm; notes:
  https://think.resoneo.com/scrap-chatgpt-plugin/) — after the answer, its « Copy all data »
  button copies a full report (searches, every link of the sources panel with title, snippet and link type, the
  listed → top → lead → opened funnel, the answer's text); paste it into a `.txt` file, one per answer, and drop it
  in the capture folder (below). Or the browser's developer tools (Network tab, the conversation request: the
  search queries are in its metadata). A new conversation for each attempt, in a **temporary chat** (or with the
  account's memory off): an account that already talked about the site gets answers biased towards it — an answer
  that names the site only in its closing question (« comme <site> ? ») is that bias, not a citation. Some ChatGPT
  models no longer show their text searches (Résoneo's notes): when an answer has none, say which model it was.
- **Perplexity**: the « Steps » of the answer list its searches.
- **claude.ai**: unfold the web search block of the answer: each search is shown.
- **Gemini app**: Résoneo's extension. AI Overviews and AI Mode do not show their searches.

Without Résoneo's report (other apps, other extensions), they fill rows with columns `date` (the day of the capture, `YYYY-MM-DD` or `DD/MM/YYYY`), `engine` (e.g.
`chatgpt-manual`, `perplexity-manual`), `prompt_id` (or the exact `prompt`), `attempt` (1, 2, 3…), `query`, and
`url` (a cited page, one per line, query empty). `templates/manual-capture.example.csv` shows the format. When the
extension exports its own file, map its columns to these (the prompt's text matches its id).

### Where the captures arrive (`geo.capture`)

The owner captures week after week into one **inbox**, never into a run folder:

- **`folder`** (Résoneo reports, the preferred one): a folder of « Copy all data » `.txt` files, one per answer,
  `geo.capture.folder` (default `.seo/geo-captures/`), committed with the runs. Résoneo's JSON export
  (`chatgpt_analysis_export_….json`) is read too, one `.json` per conversation (no answer text in it); as an
  export holds every chat the extension saw, `import-resoneo` imports only the conversations whose prompt is in
  `prompts.csv`, and skf-seo-resoneo's `save` splits an export so only those reach the folder.
- **`drive`** (Résoneo reports, from any device): a Google Drive folder, `geo.capture.driveFolderId`, through the
  Google Drive connector; the owner saves each report there as a `.txt` file or a Google Doc. At a run, list the
  folder's files modified since the previous run and download them (Google Docs exported as plain text) into
  `<run dir>/inbox/`. Private to the owner: never share it by public link.
- **`local`**: a CSV in the workspace, `geo.capture.file` (default `.seo/geo-captures.csv`). Create it with
  `python3 scripts/fanout.py capture-template --out .seo/geo-captures.csv`; the owner adds rows (a spreadsheet app
  or a text editor) and it is committed with the runs.
- **`sheet`**: a Google Sheet the owner fills from any device, `geo.capture.sheetId`, through the Google Sheets
  connector (`../skf-seo-profile/references/connectors.md`). Create it once, when the owner says yes:
  `GOOGLESHEETS_CREATE_GOOGLE_SHEET1` (`title`: `<site.name> — captures GEO`), then `GOOGLESHEETS_VALUES_UPDATE`
  for the header of the tab `Captures` (`date, engine, prompt_id, attempt, query, url`) and of the tab `Questions`
  (`id, lang, intent, prompt`, then one row per prompt of `prompts.csv`); keep its id, tabs and link in
  `geo.capture`. The sheet stays private to the owner: never share it by public link.

At a run, Résoneo reports (`folder`, `drive`) are imported with:

```bash
python3 scripts/fanout.py import-resoneo --file <folder or files> --dir <run dir> --site <domain> --brand "<names>"
python3 scripts/fanout.py answers --dir <run dir> --site <domain> --lang <style.reportLanguage>
```

`--brand`: the names the site goes by (`site.name` and its `alternateNames`), to find it in the answer's text. A
report already imported (same app, prompt and copy time) is skipped, so the whole folder can be given every week;
a prompt not in `prompts.csv` becomes an ad-hoc prompt (`X01`, `X02`…, `source` `adhoc`): show them to the owner,
who may add them to the list. `answers` prints the summary across answers and one sheet per answer (below).

CSV rows (`local`, `sheet`): read the inbox (`GOOGLESHEETS_VALUES_GET` on `Captures!A:F` for a sheet, saved as
`<run dir>/inbox.csv`), then import the rows captured since the previous run:

```bash
python3 scripts/fanout.py import --file <inbox csv> --dir <run dir> --site <domain> --since <geo.lastRun + 1 day>
```

The rows imported are copied to `<run dir>/capture.csv` (the run keeps what it used); an answer already imported
is never imported twice; rows without a date are skipped with `--since` and reported (`skipped.undated`): ask the
owner to date them. Imported answers count like the others in `summarize`.
