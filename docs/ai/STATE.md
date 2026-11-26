---
type: State
title: Project State
description: Current project status and open threads.
tags: [webuntis, state]
generated: { by: opencode/knowledge-persistence, at: 2026-11-26T18:20:00Z }
status: stable
---
# Project State

Current status as of 2026-11-26 (OKF-Kette #141/#30 abgeschlossen).

## Current Focus
`docs/ai` ist ein konformes OKF-v0.2-Bundle (Envelopes, `index.md`/
`log.md`, API-Referenz als [webuntis-api.md](webuntis-api.md)); der
Skill-Checker (opencode-helpers#141) läuft als `tests/test_docs_okf.py`
im pre-push-Hook. Tests 177/177 grün. Nächstes Ticket: #29 (CLI-Pfade
für den Lehrstoff-Nachtrag).

## Completed (this cycle, 2026-11-26)
- [x] OKF-Migration (#30): Envelope auf 8 Konzeptdateien (nur
  Frontmatter, Inhalt unverändert — `--preserve-from` 1616/1616 Zeilen),
  `index.md`/`log.md`, `git mv docs/WEBUNTIS_API.md docs/ai/webuntis-api.md`
- [x] Referenz-Nachzug komplett (E1-Prämisse war unvollständig): auch
  `README.md`, `src/webuntis_cli/client.py`, `cli_lesson.py`,
  `cli_raum.py`, `man/wu.1` zeigen jetzt auf `docs/ai/webuntis-api.md`
  (02ac540); Rest-Treffer in `log.md`/`HISTORY.md` sind historische
  Origin-Pfade
- [x] Frischer-Clone-Fall gelöst über Checker-Amenderung
  `--allow-missing LOCAL.md` (opencode-helpers#141, 6c628e3) statt
  Test-Stub — Akzeptanz 5 von #30 erfüllt
- [x] Skill-Checker konsolidiert: einzige Quelle in
  `opencode-helpers/skills/knowledge-persistence/scripts/okf-check`
  (generischer Host-Lint, `--rules`, `--allow-missing`); SVN-Kopie in
  r7924 entfernt; POSTHEORIE-T#28 ersetzt seine Fork durch
  Skill-Checker + `rules.json`

## Pending
- Recording-Session: `lessonKlassen`-Form belegen (read-only).
- Rate-Limit-Reverse-Engineering inkl. Logging (vom Nutzer gewünscht,
  noch nicht begonnen).
- Live-Verifikation der Fehlerklassen (Netz/Auth/Server) an echten
  Endpunkten (#23).
- Code-Review ab Fixpunkt.

## Blockers
- None.

## Notes
- Pre-Push-Hook `scripts/pre-push` läuft `pytest tests/` und blockt rote
  Pushes; pro Clone per Symlink nach `.git/hooks/pre-push` (README).
- `absenzen zeigen --termin-id` ist KEINE vollständige Absenz-Liste:
  Absenzen von Später-Kommenden fehlen im classreg-Dialog (PITFALLS).
- Subparser erben `lesson`-Defaults (`--datum=heute`) trotz SUPPRESS.
- `dict.get(k, default)` greift NUR bei fehlendem Key — WebUntis liefert
  Felder auch als JSON `null` (s. PITFALLS.md).
- `WuError` erbt von `RuntimeError`: Soft-Fail-Handler bleiben nutzbar.
- `wu`-Wrapper: fehlende Module → Exit 8 (= ConfigError).
- JSON-Keys bleiben camelCase (Skill-Parsing); nur Textlabels klein.

## Next Session Suggestion
- #29 umsetzen (CLI-Pfade); danach Recording-Session für
  `lessonKlassen`, dann Rate-Limit-Logging.
- Live-Verifikation der Fehlerklassen; Code-Review ab Fixpunkt.
- Folgeissue #22: `raum suchen` echte Freie-Raum-Suche.
