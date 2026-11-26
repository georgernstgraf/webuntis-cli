---
type: History Archive
title: History
description: Append-only archive of superseded decisions and pruned entries.
tags: [webuntis, historie]
generated: { by: opencode/knowledge-persistence, at: 2026-11-26T18:20:00Z }
status: stable
---
# History

Chronological archive of superseded decisions and pruned entries.
Entries here are no longer active truth. Never delete from this file.

## 2026-11-26 (origin: HANDOFF.md, reason: Handoff enthaelt nur offene Aufgaben — OKF-Placement #30): Session-Erledigtes
- Offene Lehrstoffe 2026/27 vollständig nachgetragen: 28 Tages-Blöcke /
  48 Perioden (01.09.–26.11.), danach `offen verifizieren` und
  `offen status` leer; 7 Perioden brauchten nur die Absenzenprüfung
  (`offen pruefen`, u. a. Lehrausgang 6256245).
  - Supplierungen (beide MET1-Halbgruppen 1AHWIT, 1AHMNA/E1x,
    1AHWII/INFIx) mit Festtext; POS-Theorie nach Folien-Reihenfolge;
    PMM aus `4ahwit-*`/`5ahwit`-Ordnern; WMC aus Kohorten-READMEs.
  - Befund: `1AHWII/INFIx` (17.11.) ist eine Supplierung (regulär bei
    SCS), wurde vom Vorschlag aber als `git` klassifiziert und hätte
    „2ahwii archived" eingetragen — zwei Ursachen, beide gefixt.
  - Befund: `open-periods` liefert für `EVENT`-Blöcke (Lehrausgang)
    Fach `null`; `offen status` stürzte in der Sortierung ab.
- Fixes (s. #28): `offen vorschlag` prüft Stundenplan/Supplierung VOR
  dem Git-Log (ein Call je Klasse+Tag, gecacht) und bekommt neue Quelle
  `event` (Label aus INFO/`lessonInfo`); `gitlog` sucht den
  Folge-Jahrgang nur noch im Februar-Fenster (`FEBRUARY_CHANGE_MONTHS`);
  `offen status` sortiert `None`-Fächer. Client: `get_day_entries` /
  `get_day_block`; Tests 175/175, man/wu.1, PITFALLS, CONVENTIONS,
  SKILL nachgezogen.

## 2026-10-14 (origin: HANDOFF.md, reason: Handoff enthaelt nur offene Aufgaben — OKF-Placement #30): Session-Erledigtes
- Später-kommenden Schüler [Details: LOCAL.md] nachträglich in allen
  gehaltenen Stunden seit Schuljahresstart abwesend gesetzt:
  3AHWII/SWP1x (lsid 218231, 6 Terminblöcke) und 3AHWII/INFIx
  (lsid 214624, 5 Terminblöcke) — je Datum ein Block-Write,
  Absenzenprüfung beider Lessons 01.09.–14.10. ausgeführt. Der
  classreg-Dialog historischer Termine zeigt die Einträge nicht
  (Schüler fehlt in der Teilnehmerliste) — Verifikation via
  absencedlg.do (s. PITFALLS.md).
- INFIx-Lehrstoff 13.10. (Perioden 6239637/6239640) eingetragen
  (Text „Innolab", Block schreibt beide Perioden); `offen`-Status
  01.09.–14.10. danach: 3AHWII leer.
- Neue Features: `absenzen eintragen --von/--bis` (Bulk: ein
  Block-Write je gehaltenem Datum, nur ≤ heute, Testlauf-Standard,
  --pause) und `absenzen zeigen --absenz-id --termin-id`
  (Dialog-Existenzcheck, funktioniert auch für Später-Kommende;
  meldet Person-Nichtlisting als Hinweis). Client:
  `get_absence_dialog()` (absencedlg.do ohne Zeit-Parameter).
  Tests 171/171; man/wu.1, README, DECISIONS, PITFALLS nachgezogen.
- Befund: Subparser erben das lesson-Parser-Default `--datum=heute`
  trotz SUPPRESS (PITFALLS.md) — Bulk-Modus prüft nur `--termin-id`.

## 2026-10-12 (origin: HANDOFF.md, reason: Handoff enthaelt nur offene Aufgaben — OKF-Placement #30): Session-Erledigtes
- Open-Perioden 2026/27 ausräumen: 32 Tages-Blöcke / 57 Perioden
  eingetragen (30 Git-Befunde, 2 Supplierungen, POS aus Folien_WS,
  PMM über Parallelklassen-Regel), 3 Absenzenprüfungen —
  `offen verifizieren` 01.09.–12.10.: leer. Nachzug nötig für
  Block-Partner 6236553 (Server aktualisiert Partner nicht immer).
- `offen vorschlag` tagesgenau ((lsId, Datum), nicht Jahrgangs-lsId),
  Supplierungs-Erkennung (ADDED-Lehrer/removed-Original/
  substitutionText) mit Festtext „Supplierung",
  `SUBJECT_REPO_MAP` + PMM. Tests `tests/test_vorschlag.py` (14),
  Manpage/SKILL.md/DOMAIN.md nachgezogen.
- Befund: 5BHIF/WMC_1 (16.09.) und 3AHWIT/NW2 (09.09.) 2026/27 sind
  Supplierungen — erscheinen zurecht im teacher-scoped Arbeitsvorrat.

## 2026-09-27 (origin: HANDOFF.md, reason: Handoff enthaelt nur offene Aufgaben — OKF-Placement #30): Session-Erledigtes
- `klasse`-Default zeigt nur Kopf (Name, `klassen-id`, KV); Fächer und
  Roster nur mit `--details` (`--fach` impliziert `--details`);
  `--json` liefert `classId` immer.
- `--klassen-id` bei `lesson … aufnehmen/anpassen` optional: Ableitung
  aus `lessonKlassen` (Fallback: Klassen der Anwesenden);
  `_build_students_payload` nimmt eine Klassen-Menge.
- Text-ID-Labels klein (`lsid`, `klassen-id`, `absenz-id`, …);
  JSON-Keys bleiben camelCase.
- `lesson … aufnehmen` löst `--schueler-name`/`-id` über
  `_resolve_schueler` auf (students/overview, tokenisierend); Bug: die
  Substring-Suche gegen die verkürzten Matrix-Namen lieferte 0 Treffer
  für `"ammar khalil"`.
- Tests 148/148; `groff` warnungsfrei.

## 2026-09-24 (origin: HANDOFF.md, reason: Handoff enthaelt nur offene Aufgaben — OKF-Placement #30): Session-Erledigtes
- Null-Feld-Crashs bei open-periods, `_subject_matches` nur eine
  Richtung, `student`-KeyError 'class' gefixt.

Last updated: 2026-11-26


## 2026-11-26 (origin: docs/WEBUNTIS_API.md, reason: OKF-Migration #30): API-Referenz ins Bundle verschoben
- `docs/WEBUNTIS_API.md` → `docs/ai/webuntis-api.md` (`git mv`), Envelope
  `type: Reference` mit `sources` = CDP-Recordings; alle Referenzstellen
  in `docs/ai/*` auf den neuen Pfad nachgezogen.
- **Origin**: docs/WEBUNTIS_API.md
- **Reason**: `docs/ai/` ist seit 2026-11-26 ein OKF-v0.2-Bundle (#30,
  s. DECISIONS).

## 2026-09-24 (origin: project rename): webuntis-agent → webuntis-cli
- Project renamed `webuntis-agent` → `webuntis-cli` (repo, GitHub project,
  entry point, branding/docs).
- Python package renamed `webuntis_agent` → `webuntis_cli` (directory
  `src/webuntis_cli/`, all imports, `webuntis-cli = "webuntis_cli.cli:main"`).
- `wu` remains the CLI shortcut. Local clone moved to
  `~/repos/georgernstgraf/webuntis-cli`; private-repo symlink
  (`~/svn/georg/EDV/Toolset/wu`) and man symlink re-pointed.
- Old name: `webuntis-agent` / `webuntis_agent`.

## 2026-09-18 (SUPERSEDED 2026-09-21, origin: cli.py, reason: domain CLI replaces endpoint modules): cli.py split into cli_* endpoint modules
- Original: `cli.py` thin (argparse wiring + re-exports); logic in `cli_common`, `cli_lehrstoff`, `cli_students`, `cli_absences`, `cli_misc` with backward-compat re-exports (`from webuntis_cli.cli import …`).
- **Origin**: review #15 (Divergent Change in ~2000-line cli.py)
- **Reason**: Domain-CLI (2026-09-21, harter Schnitt) reorganizes into domain modules (`cli_klasse`, `cli_lesson`, `cli_student`, `cli_offen`, `cli_suche`, `cli_intern`) without re-export layer; dataclass wire-format rule (`PeriodFields`/`LessonGroup`/`SubmitItem` → dicts, key order kept) remains in force via cli_common.

## 2025-08-21 (SUPERSEDED 2025-08-21, origin: client.py, reason: prefix matching replaces exact match): Exact subject mapping
- Original `SUBJECT_REPO_MAP` used exact keys: "POS1", "SWP1y", "WMC1", etc.
- **Origin**: client.py
- **Reason**: WebUntis subject short names vary (SWP1x, SWP1y, WMC_1, INFIx) — prefix matching is more robust
