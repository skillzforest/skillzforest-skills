---
name: skf-seo-resoneo
description: "Weekly ChatGPT capture session with Résoneo's « Search & fan-out capture » Chrome extension, for GEO — gives the owner the week's buyer prompts to type in ChatGPT (temporary chat, one conversation each) and how to export each answer (« Copy all data »), takes back the reports the owner pastes in the conversation or drops as files, checks and files them, imports them (fan-out searches, every source of the panel, listed → top → cited funnel, brands named, answer text) and gives one Résoneo-style sheet per answer plus the week's summary, centred on the site; when the week is complete, hands over to skf-seo-fanout for the clusters, the before/after proposals and the tickets. Use it whenever the owner wants to capture ChatGPT answers by hand, asks what to type in ChatGPT this week, pastes or sends a Résoneo export, mentions Résoneo or « Copy all data », or runs /skf-seo-resoneo."
---

# Résoneo capture session (GEO)

**Which site**: the one whose workspace you are in; when that is not obvious, ask the owner first —
`../skf-seo-profile/references/profile.md`, Which site.

ChatGPT's own app cannot be driven by an agent (OpenAI's terms forbid automated access to it): the owner asks the
questions and Résoneo's extension records what ChatGPT searched (the fan-out), which sources it listed and cited,
and its answer. This skill prepares that session, takes the reports back and turns them into measures. Everything
else — clusters, proposals, tickets, the weekly trend — is `skf-seo-fanout`'s, which reads the same files.

```text
skf-seo-resoneo  1. the week's run ─ 2. the list to type ◀ owner asks ChatGPT ─ 3. the reports back
                 ─ 4. import + one sheet per answer ─ 5. week complete → skf-seo-fanout (analysis, report, tickets)
```

The owner's ChatGPT account, its history and its answers stay theirs: never open chatgpt.com, never type in it,
never ask for its password. Write to the owner in `style.reportLanguage`.

## 0. Read first

- The profile (`.seo/profile.json`): `site.domain`, `site.name`, `paths.reports`, `geo.capture` (`folder`, default
  `.seo/geo-captures/`), `geo.cadence`, `geo.lastRun`. No `geo` block: run `skf-seo-fanout` step 2 first — the
  prompts are written and validated there, never here.
- The extension: https://chromewebstore.google.com/detail/hlpghnnocnclmnkhmoacpoejpebfeifm (notes:
  https://think.resoneo.com/scrap-chatgpt-plugin/). Give the link when the owner does not have it.

`S=../skf-seo-resoneo/scripts`, `F=../skf-seo-fanout/scripts` below, from this skill's folder.

## 1. The week's run

The run folder is `<paths.reports>fanout-<YYYY-MM-DD>/`. Use the newest one when it is less than 7 days old;
otherwise create `fanout-<today>/` and copy into it the previous run's `prompts.csv` (same ids, so weeks compare).
How many prompts this week: what the owner says, else 10.

## 2. The list to type

```bash
python3 $S/session.py todo --dir <run dir> --folder <geo.capture.folder> --count 10
```

Give the owner the checklist it prints (each prompt in its own block, easy to copy) with these steps, short:

1. In ChatGPT, open a **temporary chat** (or turn the memory off): an account that already knows the site gets
   answers biased towards it.
2. Paste one prompt exactly as written, send, wait for the whole answer.
3. Open Résoneo's panel, click **« Copy all data »** (it holds the answer's text too).
4. Paste it here in the conversation, or into a `.txt` file in `<geo.capture.folder>` (one file per answer).
   At the end of the session the extension's JSON export (`chatgpt_analysis_export_….json`) also works, all
   answers at once, but without the answers' text: « named in the text » is then not measured.
5. A new temporary chat for the next prompt.

Say how long it takes: about a minute per prompt.

## 3. The reports back

- **Pasted in the conversation**: write each one, unchanged, to a scratch file, then
  `python3 $S/session.py save --dir <run dir> --folder <folder> --site <domain> --brand "<site.name>,<alternate
  names>" --file <scratch file>`.
- **Files**: in the captures folder they are already in place; elsewhere (Downloads), `save --file <path>` each
  one — when the folder cannot be read, ask the owner to copy the files into the workspace.
- **A JSON export**: `save --file <export.json>` once. It holds every chat the extension analysed, private ones
  included: `save` keeps only the conversations whose prompt is in `prompts.csv`, one `.json` file each, and only
  counts the others (`notInList`). Never copy the export itself into the captures folder, never quote the other
  conversations; tell the owner how many were left out, nothing more.

Pass on every warning `save` returns, in one line each: a prompt typed differently (it becomes an ad-hoc prompt),
no fan-out search shown (some models hide them: note the model), no source (no web search), the site named but in
no source (memory bias: redo it in a temporary chat), the engine searching the brand by name (it knew the brand
before searching: memory or the conversation, check it was a temporary chat), a JSON export without the answer's
text. A report already there (same prompt, same day, same sources) is skipped.

## 4. Import and one sheet per answer

```bash
python3 $F/fanout.py import-resoneo --file <folder> --dir <run dir> --site <domain> --brand "<names>"
python3 $F/fanout.py answers --dir <run dir> --site <domain> --lang <style.reportLanguage> > <run dir>/answers.md
python3 $F/fanout.py summarize --dir <run dir> --site <domain>
```

A report already imported is skipped, so the whole folder is given each time. Show the owner `answers.md`: the
summary (the site listed / in the top / cited / named, out of N; the funnel; the domains present in most answers;
the searches), then each answer's sheet, with one line of reading under it — what the answer understood the
question to be, who it cites, and why the site is or is not there. Ad-hoc prompts: ask whether to add them to the
list.

Then `python3 $S/session.py todo …` again: what is left to type this week.

## 5. Week complete

When the week's prompts are captured (or the owner says it is enough), continue with `skf-seo-fanout` from its
step 4 (Analysis: clusters of the fan-out searches against the site's pages), then its report, tickets, the
comparison with the previous runs (`fanout.py compare`, `fanout.py trend`) and its wrap-up (`geo.lastRun`).
Commit the captures folder and the run folder with the site's other SEO files when the workspace is a Git
repository.

## Rules

- Never drive chatgpt.com or any consumer chat app; never ask for the owner's ChatGPT password.
- Reports are imported as they are: never edit a report, never invent a missing one.
- One sample is not a trend: say so until there are three weeks or more.
