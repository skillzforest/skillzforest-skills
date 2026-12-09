# The report (`report.md`)

Written in `style.reportLanguage`; the proposed texts in each site language. Short sentences, tables where they
compare. The owner reads it to choose, so the proposals come with their before/after in full.

```markdown
# Fan-out IA — <site.name> — <YYYY-MM-DD>

<!-- Only from the second run on. Weekly cadence: this section, « En bref », the new clusters and the new
proposals only; the rest of the report is the previous run's. -->
## Évolution depuis le <previous date>
| Moteur | Réponses citant le site (avant) | (après) |
…then the pages changed since, their Search Console « Generative AI features » impressions and clicks before/after,
the searches that appeared or vanished (fanout.py compare), and the trend over the last runs (fanout.py trend).

## En bref
- <N> prompts × <runs> réponses sur <engines> (+ captures manuelles : …) : <answers> réponses, <unique queries>
  recherches différentes.
- Le site est cité dans <x %> des réponses Gemini, <y %> OpenAI, <z %> Claude.
- Les 3 constats qui comptent, en une ligne chacun.

<!-- With Résoneo reports (answers.csv): fanout.py answers prints this part; keep its tables, add one line of
reading under each sheet. -->
## Réponse par réponse
The summary (the site listed / in the top / cited / named, out of N answers; the funnel totals; the table of
answers; the domains present in most answers; the searches), then one sheet per answer: model and plan, the site's
four marks, the searches, the funnel (panel → top → lead → opened, the share that never leaves « More »), the cited
sources (rank, title, domain, link type), the brands named in the text, and one line: what the answer understood
the question to be, and why the site is or is not there.

## Ce que les IA cherchent
| # | Groupe de recherches | Exemples de recherches | Réponses | Moteurs | Le site y répond ? | Page | Cités à la place |
|---|---|---|---|---|---|---|---|
| C01 | Prix pour une petite boutique | « prix moteur recommandation shopify », « … » | 41 | G, O, C | Partiel | /tarifs/ | nosto.com, rebuy… |

## Qui est cité
The 10 domains cited most, what kind of site each is (competitor, directory, marketplace, docs, media, forum), and
what that suggests.

## Propositions
### A1 — <page> : <what changes> (C01, C04)
**Pourquoi** : <cluster, frequency, engines, who is cited instead>
**Avant** (<file or URL>) :
> <exact current heading and text, or « rien sur ce sujet »>
**Après — FR** :
> ## <question heading>
> <answer in two sentences, then the proof>
**Après — EN** :
> …
**Aussi** : <FAQ entry, internal link, title/description>
**Faits à confirmer** : <facts missing from `facts`, as questions — or « aucun »>

### A2 — …

## Actions pour vous (hors texte du site)
- Être présent sur <directory or marketplace cited everywhere>…

## Votre choix
Répondez avec les propositions à garder (« A1, A3, A4 », « toutes », « A2 avec … ») : chacune devient un ticket,
une page = un ticket. Les autres restent ci-dessous, « non retenues », avec votre raison.

## Méthode
Engines and models, dates, runs per prompt, what the fan-out of an API stands for (references/engines.md), the files
of this folder.
```

Show the « En bref », the table and the list of proposals (titles only) in the conversation; the before/after stay
in the file (or the page the runtime shows), with a link.
