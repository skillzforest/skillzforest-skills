# Semantic relevance of headings and text (SEO and GEO)

Search engines and AI answer engines (ChatGPT, Perplexity, Gemini, Google AI Overviews) read a page through its
headings and its first sentences. A heading that is only a slogan tells them nothing: the page then ranks for nothing
and is never cited. This check applies to **every page of the site**, every heading level and every paragraph, not
only the home page. Paths are relative to the `skf-seo-audit` folder.

Example of the problem: the home page of smartqonsumer.com had the h1 « Vos produits se vendent partout. ». It names
neither the brand nor what the product is. The right h1 is « SmartQonsumer, le CRM nouvelle génération pour la vente
indirecte »; the slogan moves to a subtitle or the first paragraph.

## Rules

Every wording comes from `site.name`, `site.pitch`, `topics.target` and `facts`: never invent a category, a claim or
a figure. Apply the rules in every language of the site, with the words people search in that language.

1. **Home page h1**: `site.name` plus the category of the product as `site.pitch` states it (what it is, and for
   which use or audience), in one readable line. A slogan alone is never the h1: keep it as a tagline (an element
   that is not a heading, or an h2) or in the first paragraph.
2. **Every other page's h1**: names the page's subject with the words of its main search (`topics.target`, Search
   Console queries of that page). Where natural, it names the brand or the product category too (« Tarifs de
   SmartQonsumer », « Connecteur GS1 Sunrise 2027 pour le CRM SmartQonsumer »). One h1 per page.
3. **h2 and h3**: each one says what its section holds, with the section's entity or search terms. Vague headings
   (« Pourquoi nous ? », « Nos atouts », « En savoir plus », « Et ensuite ? », « Comment ça marche ») become
   descriptive ones (« Pourquoi un CRM dédié à la vente indirecte », « Comment SmartQonsumer relie la marque au
   consommateur final »). A heading that is a question people really ask (autocomplete, People Also Ask) is good.
4. **The outline reads like a summary**: reading h1, h2 and h3 alone, one understands what the page offers, for whom
   and why. No heading used only for styling (a figure, a button label, a logo): that is a paragraph or a span.
5. **First paragraph after the h1**: one or two self-contained sentences that say who, what and for whom, naming
   `site.name` and the category (« SmartQonsumer est le CRM des marques qui vendent par la distribution : … »). An
   AI engine quotes that kind of sentence; it does not quote « Découvrez une nouvelle façon de… ».
6. **Paragraphs**: each section opens with the answer, then the detail. Concrete, factual sentences that stand alone
   when lifted out of the page (no « ce dernier », « cela » referring to a previous section). Use the product's name
   and its category consistently (same spelling as `site.name`, never a logo spelling like « SmartQonsumeR » in text).
7. **Consistency**: title tag, meta description, h1, first paragraph and the structured data (`Organization`,
   `SoftwareApplication` or `Product`: `name`, `description`) say the same thing about what the product is. A
   question and answer block that matches real searches gets `FAQPage` markup when the page really shows it.

## How to check

1. Crawl with the brand: `python3 scripts/crawl.py <site.url> --brand "<site.name>" --out <file>`. Each page of the
   JSON has `outline` (`[level, text]` for h1 to h3, in order) and `intro` (first paragraph after the h1).
   `h1-no-brand` on the home page is found by the script; the rest needs your reading.
2. Read every page's outline and intro against the rules and file findings:

   | Rule id | When | Priority |
   |---|---|---|
   | `h1-no-brand` | home h1 without `site.name` | `P1` |
   | `h1-not-descriptive` | home h1 without the product category, or any page h1 that is a slogan or does not name the page's subject | `P1` on the home page, `P2` elsewhere |
   | `heading-vague` | h2 or h3 that does not say what its section holds | `P2` on the home and main `repo.pages`, `P3` elsewhere |
   | `intro-not-self-contained` | no first paragraph that says who, what, for whom | `P2` |
   | `entity-inconsistent` | title, h1, intro and structured data disagree on what the product is, or the name is spelled several ways | `P2` |

3. Group them into one tracker action per page, id `semantic:<page path>`, `who: agent` (it is a content change of
   the site), with the **current** outline and intro and the **exact proposed** headings and sentences, in every
   language. Re-running updates the action, never duplicates it; it is closed when the page complies.

## Fixing it (`skf-seo-pass`, mode `repo`)

- Change the headings and the first paragraph in every language, keeping the page's layout: when the design shows
  the slogan big, keep the slogan's look on the new element (move the CSS class), do not drop the brand from the h1
  to save the design.
- Never break the cooldown (`cadence.pageCooldownDays`) on a page, except the home page `h1-no-brand` or
  `h1-not-descriptive` fix, which is due at the next pass whatever the cooldown (the page has not been measured
  with a usable h1 yet).
- In the pull request, show each heading and intro **before / after**, per language.
- Mode `advise`: the same before / after in the deck, field by field.
