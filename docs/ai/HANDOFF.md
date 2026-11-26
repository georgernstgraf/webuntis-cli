---
type: Handoff
title: Handoff
description: Open tasks for the next agent session.
tags: [webuntis, handoff]
generated: { by: opencode/knowledge-persistence, at: 2026-11-26T21:30:00Z }
status: stable
---
Open tasks:

- Live-Verifikation an echten Endpunkten (#23): Fehlerklassen (Netz 5 /
  Auth 4 / Server 6) — UND seit #29 auch die Write-Pfade (Receipt,
  Partner-Nachzug an echten Block-Partnern) sowie die mitgelieferte
  Lockstep-Tabelle im Realbetrieb (POS/PMM-Offsets; PMM-Namensfrage:
  PMMx/PMMy als Fach oder 4AHWIT_X/_Y als Klasse — Tabelle deckt beides
  ab, kann nach Live-Check gestrafft werden).

- Recording-Session (vom Nutzer gewünscht): die Form von
  `lessonKlassen` in der Matrix belegen (read-only
  `wu lesson --lsid X info --json` bzw. CDP-Mitschnitt), damit die
  class-id-Ableitung bei `aufnehmen/anpassen` nicht nur defensiv
  (dict/int) + Attendee-Fallback ist. Doku in `docs/ai/webuntis-api.md`.

- Rate-Limit-Reverse-Engineering (vom Nutzer gewünscht, noch nicht
  begonnen): Call-/Fehler-Logging einbauen, um die TCP-Reset-Schwelle
  und das Erholverhalten des Servers aufzuzeichnen (s. PITFALLS.md).
  Verwandt: die Verifizierungs-GETs in `offen verifizieren`/
  `abschliessen` laufen ohne Pause (`--pause` greift nur zwischen
  Writes) — ggf. im Zuge des Rate-Limit-Loggings angleichen.

- Dokumentierte Schulde aus dem #29-Review (klein, kein eigenes Issue
  wert): `cmd_offen_vorschlag` ~250 Zeilen (Long Function —
  Kandidaten-Assembly extrahieren, wenn die nächste Textquelle kommt);
  ID-Labels in Textausgabe gemischt-case (CONVENTIONS verlangt klein);
  deutsche `dest`s (`--seit`, `--nur`, …) vertiefen den
  englisch-`dest`-Drift; `offen festtexte` schreibt ohne
  Overwrite-Schutz (Design: Festtextfächer).

Offen für später:
- #22 `raum suchen` echte Freie-Raum-Suche (ROOM-Belegung je Slot,
  capacity-Filter; `availability`-Semantik ungeklärt).

- Lehrstoff 17./24.11. 3AHWII/SWP1x nur „KI" — ausschreiben, wenn
  gewünscht (Einzelkorrektur jetzt: `offen eintragen --nur <periodId>`,
  siehe Skill).
