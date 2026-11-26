---
type: State
title: Project State
description: Current project status and open threads.
tags: [webuntis, state]
generated: { by: opencode/knowledge-persistence, at: 2026-11-26T21:30:00Z }
status: stable
---
# Project State

Current status as of 2026-11-26 (spät): **#29 (CLI-Pfade für den
Lehrstoff-Nachtrag) vollständig umgesetzt** — Sub-Issues #31–#35
geschlossen, Review-Fixes + Live-Befund-Fix nachgezogen. Tests
301/301 grün. Keine offenen Perioden im Schuljahr (Nachtragslauf vom
26.11. hat alles gefüllt) — der erste echte Nachtragslauf mit dem neuen
Workflow ist der Live-Test.

## Current Focus
`offen vorschlag` liefert jetzt Kandidaten `{source, text, evidence}`
aus allen Quellen (readme/ordner/semesterplan/stoff/exam/parallel/git/
untis, Relevanz-Scoring mit Veto), Blöcke tragen `kind`
(regular|exam|additional|event|supplier); Workflow: `--tabelle`/
`--edit` → `eintragen` (Receipt, Partner-Verifikation, Overwrite-Schutz
`--force`/`--ersetzen`, `--nur`-Einzelkorrektur) → `abschliessen`
(Watermark einmal je Lauf). Parallelklassen-Lockstep deklarativ in
`src/webuntis_cli/parallelklassen.json` (Override: Flag > env
`WEBUNTIS_PARALLELKLASSEN`). Doku/Skill synchron (man/wu.1,
fill-open-periods, PITFALLS, ARCHITECTURE).

## Completed (this cycle, 2026-11-26, #29 gesamt)
- [x] #31: Quellen-Layer (`quellen.py`), Commit-Relevanz, `--alle-commits`
- [x] #32: `kind`-Signale, Exam-Kandidat, Partner-Verifikation,
  Overwrite-Schutz `--force`
- [x] #33: `--tabelle`/`--edit`/`--nur`/`--ersetzen`, null-feste
  Anzeigen, `--seit`/`--neu`, `abschliessen`
- [x] #34: Lockstep-Tabelle + Parallel-Kandidaten (beide DoD-Belege als
  Fixtures)
- [x] #35: man page (Quellen-Priorität in Code-Reihenfolge),
  test_manpage +4 Drift-Tests, Skill-Sync, PITFALLS +4
- [x] Review-Fixes (`c2a3081`): abschliessen-Watermark-Bug,
  Relevanz-Veto für gemischte Commits, README-Pipe-Tabellen
- [x] Live-Befund-Fix (`c7ff69f`): `_no_open_periods` verträgt
  fehlendes `--json` (crashte bei `vorschlag --tabelle` im Leerlauf)
- [x] #30/#141 (OKF) — siehe HISTORY

## Pending
- Live-Verifikation (#23): Fehlerklassen, Write-Pfade (Receipt/Nachzug
  an echten Partnern), Lockstep-Offsets im Realbetrieb.
- Recording-Session `lessonKlassen` (read-only); Rate-Limit-RE.
- Dokumentierte Schulde — siehe HANDOFF (klein, kein Issue).

## Blockers
- None.

## Notes
- Pre-Push-Hook `scripts/pre-push` läuft `pytest tests/` und blockt rote
  Pushes; pro Clone per Symlink nach `.git/hooks/pre-push` (README).
- Subparser erben `lesson`-Defaults (`--datum=heute`) trotz SUPPRESS.
- `dict.get(k, default)` greift NUR bei fehlendem Key — WebUntis liefert
  Felder auch als JSON `null` (s. PITFALLS.md).
- `WuError` erbt von `RuntimeError`: Soft-Fail-Handler bleiben nutzbar.
- `wu`-Wrapper: fehlende Module → Exit 8 (= ConfigError).
- JSON-Keys bleiben camelCase (Skill-Parsing); nur Textlabels klein.
- Tests NUR via `.venv/bin/python -m pytest` (system-python bricht bei
  der Collection).

## Next Session Suggestion
- Erster echter Nachtragslauf mit dem neuen Workflow (Live-Akzeptanz
  von #29): `offen vorschlag --tabelle` → `--edit` → `eintragen` →
  `abschliessen`; dabei Receipt-/Nachzug-Verhalten beobachten (#23).
- Danach Recording-Session, Rate-Limit-Logging, Code-Review ab Fixpunkt
  (der laufende #29-Review deckte #31–#35 bereits ab).
