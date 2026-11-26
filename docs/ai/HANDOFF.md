---
type: Handoff
title: Handoff
description: Open tasks for the next agent session.
tags: [webuntis, handoff]
generated: { by: opencode/knowledge-persistence, at: 2026-11-26T18:20:00Z }
status: stable
---
Open tasks:

- Live-Verifikation der neuen Fehlerklassen (Netz 5 / Auth 4 / Server 6)
  an echten Endpunkten — bisher nur Unit-Tests mit Fake-Clients
  (siehe #23).

- Recording-Session (vom Nutzer gewünscht): die Form von
  `lessonKlassen` in der Matrix belegen (read-only
  `wu lesson --lsid X info --json` bzw. CDP-Mitschnitt), damit die
  class-id-Ableitung bei `aufnehmen/anpassen` nicht nur defensiv
  (dict/int) + Attendee-Fallback ist. Doku in `docs/ai/webuntis-api.md`.
- Rate-Limit-Reverse-Engineering (vom Nutzer gewünscht, noch nicht
  begonnen): Call-/Fehler-Logging einbauen, um die TCP-Reset-Schwelle
  und das Erholverhalten des Servers aufzuzeichnen (s. PITFALLS.md).
- Code-Review ab dem Fixpunkt dieses Commits (`git log`).

Offen für später:
- #22 `raum suchen` echte Freie-Raum-Suche (ROOM-Belegung je Slot,
  capacity-Filter; `availability`-Semantik ungeklärt).

Offene Tickets (Reihenfolge): #29 (CLI-Pfade für den Lehrstoff-Nachtrag)
als nächstes; #22 unverändert. Erledigt: opencode-helpers#141 (okf-check
in den Skill, inkl. `--allow-missing`-Amenderung) und #30 (OKF-Migration
dieses Repos). Lehrstoff 17./24.11. 3AHWII/SWP1x nur „KI" — ausschreiben,
wenn gewünscht.
