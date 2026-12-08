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
| Gemini, Google AI Studio key | a free daily quota of grounded requests on the free tier; beyond it, billed per grounded request | usually free |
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

- **ChatGPT**: the « Search & fan-out capture » Chrome extension by Résoneo, or the browser's developer tools
  (Network tab, the conversation request: the search queries are in its metadata).
- **Perplexity**: the « Steps » of the answer list its searches.
- **claude.ai**: unfold the web search block of the answer: each search is shown.
- **Gemini app**: Résoneo's extension. AI Overviews and AI Mode do not show their searches.

They fill a CSV with columns `engine` (e.g. `chatgpt-manual`, `perplexity-manual`), `prompt_id` (or the exact
`prompt`), `query`, and optionally `attempt` (1, 2, 3…) and `url` (a cited page, one per line, query empty), then:

```bash
python3 scripts/fanout.py import --file capture.csv --dir <run dir> --site <domain>
```

`templates/manual-capture.example.csv` shows the format. Imported answers count like the others in `summarize`.
