---
name: fill-open-periods
description: Fill missing WebUntis lesson topics (Lehrstoff) for open periods using GRG-* teaching repos and the webuntis-cli CLI. Use when the user wants to catch up on missing Lehrstoff entries.
---

# fill-open-periods

Automate the "Lehrstoff nachtragen" chore: list WebUntis open periods,
let `offen vorschlag` collect topic-text candidates from all sources
(repo files, git history, timetable signals, parallel classes), confirm
them, and submit via the webuntis-cli CLI. **The CLI code is the
reference** — when this skill and the code disagree, trust the code
(start with `src/webuntis_cli/quellen.py` and `cli_offen.py`).

## Prerequisites

- The `webuntis-cli` repo is checked out at
  `~/repos/georgernstgraf/webuntis-cli` with a working `.venv`.
- `.env` is present with `WEBUNTIS_USER` / `WEBUNTIS_PASSWORD` (see
  `.env.example`).
- All GRG-* repos under `~/repos/georgernstgraf/` are pullable.
- Run the CLI as `./wu …` or `.venv/bin/python -m webuntis_cli.cli …`.

## Workflow (one full run, no hand-built JSON needed)

1. **Run `offen vorschlag`** to fetch all open periods and collect
   candidates from every source in one call:

   ```bash
   cd ~/repos/georgernstgraf/webuntis-cli
   ./wu offen vorschlag --von 2025-09-01 --bis 2026-07-05 > vorschlag.json
   ```

   - Without `--von/--bis` the schoolyear default applies
     (schoolyear start..today from `open-periods/meta`).
   - For follow-up runs use `--neu` (only periods dated on/after the
     last run's watermark `~/.config/webuntis-cli/offen-seit.json`;
     written at the START of the run, same-day lessons stay visible)
     or `--seit YYYY-MM-DD` (explicit). They are mutually exclusive.
   - Output: JSON object `{blocks, skipped}`.
   - `--tabelle` prints a deterministic Markdown table instead (clean
     stdout, counts on stderr) — good for showing the user.
   - `--alle-commits` disables the commit relevance filter (debug).

   Each `blocks` entry is a DAY-block (class + subject + one date) with:

   - `periodId`, `topicId`, `class`, `classId`, `subject`, `subjectLong`,
     `date`, `time`, `lsId`
   - `start`, `end` (block ISO timestamps for `lessonDetailsUrl`)
   - `blockPeriods`: all periodIds in the day-block (same-day block
     partners — one PUT updates them all)
   - `kind`: lesson form of the block — `regular` | `exam` |
     `additional` | `event` | `supplier` (from the class timetable
     entry type / EVENT / supplier detection, see `entry_kind()` in
     `client.py`)
   - `source` + `proposedText`: the BEST candidate (kept for
     compatibility)
   - `candidates`: list of `{source, text, evidence}` ordered by source
     priority, best first — the evidence names file/line or timetable
     origin; review it, never blindly trust `proposedText`
   - `commits`: array of `{repo, hash, date, message, files[], diff,
     relevant, score}` per commit (relevance-filtered by default;
     `score >= 0` = relevant — grading/archive files are excluded)
   - `warning` (optional): timetable-check failures, all-commits-
     excluded notes

   Blocks are DAY-GRANULAR (grouped by `(lsId, date)`): a year-long
   lesson yields one block per date. Never reuse one text across dates
   of the same lesson.

   `skipped` holds periods with no candidate and no repo mapping
   (subject not in `SUBJECT_REPO_MAP`, not supplier, not event —
   usually means the map needs the subject).

   **Source priority (in code order, `quellen.py` constants):**

   1. `fixed` — Festtext subjects SS="Sprechstunde",
      BESP="Bewegung und Sport" (`FIXED_TEXT_SUBJECTS`)
   2. `event` — `EVENT` block in the class timetable (e.g. Lehrausgang,
      often without subject); label from the INFO position /
      `lessonInfo`. Take as-is, not a topic to formulate.
   3. `supplier` — own teacher ADDED in the timetable block (or the
      original teacher removed / `substitutionText` set); fixed text
      "Supplierung" (Austrian terminology). Runs BEFORE git so that
      foreign-class commits of a mapped subject repo never leak into
      the proposal.
   4. `exam` — timetable entry of type EXAM (e.g. PLF); candidate
      "PLF/Test <Fach>" (`EXAM_TEXT_PREFIX`). Suggestion only — the
      concrete exam number is unknown to the CLI; confirmation mandatory.
   5. `readme` — dated README tables (`<klasse>/README.md`, headings
      `## YYYY-MM-DD …` + task bullets, `- YYYY-MM-DD: …` bullets)
   6. `ordner` — dated lesson folders (`<klasse>/YYYY-MM-DD*/`)
   7. `semesterplan` — `lehrplan/**/*semesterplan*.md` lines with the
      block date
   8. `stoff` — `*.stoff.md` outlines whose `datum:` frontmatter carries
      the block date
   9. `parallel` — Parallelklassen-Lockstep (see below), inserted
      before git/untis
   10. `git` — commit messages of the mapped subject repo (±10/±30-day
       window; the only window-based source — repo files match the
       exact lesson date)
   11. `untis` — WebUntis module markers (`lessonInfo`/`lessonText`),
       weakest candidate (but the EXPECTED source for
       `additional` blocks, e.g. POS "Theorie")
   12. otherwise `dummy` (repo mapped but nothing found) or `skipped`

   Only repo-file sources 5–8 (plus exam) count as "own findings" that
   BLOCK a parallel candidate; git/untis findings get the parallel
   candidate INSERTED before them.

2. **Parallelklassen-Lockstep (`source: "parallel"`, #34).** If a block
   has no own blocking finding, the best candidate of another class in
   the same lockstep group at an aligned date is adopted:

   - Table: bundled `src/webuntis_cli/parallelklassen.json`
     (POS-Theorie, PMM-4AHWIT offset 4, WMC-3-Jahrgang); override chain
     `--parallel-tabelle <pfad>` > env `WEBUNTIS_PARALLELKLASSEN` >
     bundled file. An explicitly broken/missing path is a usage error.
   - Offset semantics: `offsetTage` = how many days a class trails the
     group (effective group date = lesson date − offset; works both
     directions); match tolerance ±2 days (`toleranzTage`).
   - The evidence names the source class, its date and its source.
     Confirmation stays mandatory — it is a foreign-class text.

3. **Formulate/refine the Lehrstoff text** per block, using the diff
   and file evidence of the best candidates:

   - Keep it concise and factual (German, e.g. "Prisma-Schema für
     Matura-Projekt; Deno-Setup" rather than raw commit messages like
     "std; fast commit").
   - For block partners on the SAME day, use the same text — one PUT
     updates the whole day-block.
   - **POS lessons are the THEORIE module** (POS = 7 h/week: 5 h
     Java-Praxis taught by OTHER teachers + 2 h Theorie by GRG).
     Content source is GRG-POSTHEORIE (Folien_WS = Graphen,
     Folien_SS = theoretische Informatik — no per-lesson commits;
     folien sequence + README + parallel classes). There is NO GRG
     content for Java-Praxis — never invent it.
   - Add missing subjects to `SUBJECT_REPO_MAP` in `client.py` when the
     user confirms the repo.

4. **Confirm.** Two CLI paths (plus free choice to build the batch JSON
   yourself):

   - `./wu offen vorschlag --tabelle …` — print the table, get the
     user's bulk/per-row ok, then build the batch JSON.
   - `./wu offen vorschlag --edit --ausgabe batch.json …` — interactive
     per-block confirmation ([Enter] = take proposal, `s` = skip, any
     text = own text); writes the confirmed batch JSON in
     `offen eintragen --datei` format to `--ausgabe` (mandatory with
     `--edit`, only valid there; needs a TTY — non-interactive runs
     fail with a usage error).
   - `--tabelle` and `--edit` are mutually exclusive.

   Batch format: `[{"periodId": …, "topicId": …, "text": "…",
   "classId": …, "start": "…", "end": "…", "date": "…",
   "blockPeriods": [...]}, ...]` (topicId null → server creates a new
   topic row via id=0).

5. **Submit** (testlauf-default — nothing is written without
   `--ausfuehren`):

   ```bash
   ./wu offen eintragen --datei batch.json --pause 1.0 --ausfuehren
   ```

   - One PUT per entry; `--pause 1.0` avoids the IP rate-limit.
   - **Overwrite protection**: if a period already carries a DIFFERENT
     text, the entry is skipped (`skipped: true` + reason + diff on
     stderr) unless `--force` (readable synonym: `--ersetzen`).
     Identical text is `unchanged` (no write).
   - **Partner verification**: after every PUT all block partners are
     GET-verified and missing partners get a second PUT — the receipt
     per entry reports `ok`, `periodId`, `updated`, `existingText`,
     `unchanged`/`skipped`+`reason`/`overwritten`, `verifiedPartners`
     and `retriedPartners`; `classId`/`start`/`end`/`date` also yield a
     `lessonDetailsUrl`. A partner still missing after retry sets
     `ok: false`.
   - Exit 1 if any entry failed.

6. **Finish the run** — either the individual steps or one command:

   ```bash
   ./wu offen abschliessen --datei batch.json --ausfuehren
   ```

   does eintragen → Absenzen prüfen (all check-needing periods in the
   period filter) → verifizieren, summarizing all receipts in one JSON
   (`eingetragen`, `absenzen`, `offenLeer`, `offenMitText`). Exit 0
   only if all entries and absence checks were ok. `--testlauf`
   (default) prints the plan only. Accepts the same
   `--von/--bis/--seit/--neu` and `--force/--ersetzen` flags.

   Individual steps: `offen pruefen --von … --bis … --ausfuehren`
   (absence checks) and `offen verifizieren --von … --bis …` (which
   periods truly have no text).

7. **Correct a single wrong entry** — one command, no batch rebuild:

   ```bash
   ./wu offen eintragen --datei batch.json --nur <periodId> --ersetzen --ausfuehren
   ```

   - `--nur` is repeatable and accepts comma lists; a periodId not in
     the batch file is a usage error.
   - Equivalent single-lesson path:
     `lesson KLASSE/FACH lehrstoff eintragen …`.
   - For blocked periods (already-correct text, `skipped` receipt):
     add `--force`/`--ersetzen` deliberately.

## Helper commands

- `offen liste --json` — raw open periods
- `offen status` — quick overview (by subject / class+subject)
- `offen verifizieren` — truly-empty vs. only-missing-absence-check
- `offen festtexte --ausfuehren` — fill SS/BESP only (no git-log needed)

## Notes

- The `vorschlag` call replaces the old manual workflow
  (`liste --json` + per-block git lookup). One call does it all.
- Day-blocks (same `lsId` + same date, e.g. double periods) only need
  one PUT; the CLI verifies the partners itself.
- `--seit/--neu` filter on the LESSON date (not commit date): same-day
  lessons stay visible after a `--neu` run by design (superset, no
  gaps).
- The subject repo mapping currently covers POS, SWP, WMC, INF, CS,
  PMM (see `SUBJECT_REPO_MAP` in `src/webuntis_cli/client.py`).
- The `.env` file is gitignored and contains the WebUntis password —
  never print it or commit it.
- `recordings/` contains session cookies — treat as sensitive.
