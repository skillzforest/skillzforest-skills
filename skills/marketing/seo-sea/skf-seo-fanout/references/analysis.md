# Analysis: from queries to proposals

## Read the numbers first

- `stats.json` → per engine: answers, searches per answer, **share of answers citing the site**
  (`siteCitedShare`) and which prompts do. An engine with many `answersWithoutQueries` answered from memory: its
  citations say little; say so.
- `queries.csv` → the searches that come back in many answers (`answers`, `share`) matter; a query seen once is a
  sample, not a finding — keep it only inside a cluster that has others.
- `domains.csv` → who is cited: competitors, marketplaces, directories, review sites, forums, the platforms' own
  docs (Shopify App Store, WordPress.org). A directory or a marketplace cited everywhere is a place to be listed
  (an `owner` action), not a page to write.

## Group into clusters

One cluster = one thing the engine wanted to know, whatever the wording or the language:

- same need, different words → one cluster (« prix recommandation produits » + « coût moteur de recommandation »);
- same words, different need → two clusters (« Nosto prix » is pricing of a competitor, « alternative Nosto » is an
  alternative);
- French and English queries of the same need → one cluster with both languages;
- brand queries about the site (« LIKYLY avis ») → their own cluster: they show what engines verify about it.

Aim for 8 to 25 clusters. Order them by `frequency`, then by how close the intent is to buying (alternative,
pricing, integration before discovery).

## Decide coverage

For each cluster, open the candidates of `candidates.csv` (and the files of `repo.pages` in mode `repo`) and read
the page — a high score is a shortlist, never a verdict:

- **covered**: a heading or a short passage answers the question directly, in the cluster's languages, with the
  facts the engine looks for (a price, a list of platforms, a yes or no);
- **partial**: the page talks about it without answering (a pricing page without the plan limits, a features page
  that never says « Shopify »), or answers in one language only;
- **missing**: no page answers it;
- **out-of-scope**: not something the site should answer (a competitor's internals, `topics.exclude`, a need the
  product does not meet).

Note `cited_instead` from `citations.csv` (the domains cited in the answers whose fan-out holds the cluster's
queries).

## Write a proposal

For each `partial` or `missing` cluster worth acting on:

- **Where**: the page that should answer (its URL and, in mode `repo`, its file). Prefer improving an existing page
  the cluster belongs to over creating one; create a page only when the need is distinct and frequent (then propose
  its URL, title and outline).
- **Before**: the exact current heading and passage, copied from the page or the file, when there is one.
- **Writing rules**: those of `../../skf-seo-audit/references/semantic.md` (descriptive headings, a
  self-contained opening sentence, the brand and its category spelled as `site.name`). When the page already has an
  open `semantic:<page path>` action, the proposal follows it and the ticket says so, so that the two never ask for
  conflicting headings.
- **After**, in every site language (adapted, not translated word for word, with `languages.list[].voice`):
  - a heading that is the question as people ask it (H2 or H3);
  - an answer in the first two sentences that stands alone (it can be quoted without the rest of the page), then
    the proof: numbers, the platforms by name, steps, a short comparison table when the cluster compares;
  - only facts from `facts` (files, pages, notes); a missing fact becomes a question to the owner in the report,
    never a guess;
  - the names the engines searched with (the platform, the competitor named for comparison when `topics.exclude`
    allows it, the regulation).
- **Also, when relevant**: an FAQ entry (and its structured data when the site already uses it), an internal link
  from the page the engines already cite, the page's title and description when they hide the answer.
- **Why**: the cluster, its frequency, the engines, who is cited instead.
- **Owner actions** (not text): be listed in a directory or marketplace cited everywhere, ask a partner page to name
  the site, correct a third-party page with wrong facts. Listed apart, as `owner` actions.

Number proposals `A1`, `A2`… by priority; write their id in `clusters.csv`.
