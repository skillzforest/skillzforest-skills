# Tickets

One ticket per page for the proposals the owner kept, in the profile's tracker, with the shared action fields of
`../../skf-seo-profile/references/tracker.md`:

| Field | Value |
|---|---|
| id | `geo:<page path>` (`geo:/tarifs/`), `geo:new:<slug>` for a page to create, `geo:owner:<slug>` for an owner action |
| title | A verb, under 80 characters: « Répondre au prix pour une petite boutique sur /tarifs/ » |
| who | `agent` when the page's source is in the repository (mode `repo`); `owner` for a CMS without an API, or an action outside the site |
| priority | `P2`; `P1` when a buying-intent cluster (alternative, pricing, integration) points to the page and no engine cites the site for it |
| source | `fanout <YYYY-MM-DD>` |

The body is written so that `skf-github-issue-brief` and `skf-github-issue-fix` (or a person) can do it without
the report:

```markdown
**Page**: <URL> (`<file in the repository>`)
**Problem**: AI engines search « <query> », « <query> » (<n> answers of <total>, <engines>) and the page does not
answer it; they cite <domains> instead.
**Why it matters**: <one sentence: what this intent is worth for the business>
**What to do**:
<For each kept proposal on this page — A1, A3:>
- Under <section or after which heading>, add the heading « <FR heading> » / « <EN heading> » and this passage:
  > FR: <text>
  > EN: <text>
- <FAQ entry, internal link, title/description change, if any>
Facts used: <facts files or URLs>. Keep the page's existing style and components; change nothing else.
**Acceptance**:
- [ ] Each heading above is on the page, in every language, answered in its first two sentences
- [ ] No fact that is not in the listed sources
- [ ] The page builds and the site's checks pass (`repo.check`)
**How to check**: open <URL> (and its other languages); at the next fan-out run (around <date + 5 weeks>), the
site is cited for prompts <ids>; Search Console « Generative AI features », Pages tab, filter <URL>: impressions
after <merge date>.

_Source: fanout <YYYY-MM-DD> — report: <path to report.md>, proposals <A1, A3>_
<!-- seo-id: geo:<page path> -->
```

GitHub, from the skill folder:

```bash
python3 ../skf-seo-profile/scripts/tracker_github.py upsert --repo <tracker.repo> --id "geo:/tarifs/" \
        --title "Répondre au prix pour une petite boutique sur /tarifs/" --who agent --priority P2 \
        --body-file <dir>/tickets/geo-tarifs.md [--project-owner … --project-number …]
```

Keep the bodies in `<dir>/tickets/` so the run's folder holds what was asked. `upsert` never duplicates: a second
run updates the open ticket of the same page (and comments when the problem is back on a closed one).

With the profile's `fix` feature, say in the answer that the owner can label a ticket `claude:fix` to have it done
in a pull request, which they review and merge.
