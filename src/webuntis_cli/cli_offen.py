"""CLI offen-Befehle: Arbeitsvorrat offener Perioden (Top-Level).

Eine offene Periode schuldet noch Lehrstoff (`topicNeeded`) oder
Absenzenprüfung (`absCheckNeeded`). Filter: `TOPIC_OR_ABSENCE_OPEN`.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date

from webuntis_cli.cli_common import (
    _anzeige,
    _fetch_open_periods,
    _make_client,
    _no_open_periods,
    _open_period_entries,
    _period_summary,
    _pruefe_absenzen,
    _resolve_von_bis,
    _submit_topic_entries,
    _verifiziere_perioden,
    _vorrat_starten,
    usage_error,
)


def cmd_offen_liste(args: argparse.Namespace) -> int:
    """Offene Perioden im Zeitraum auflisten (Default: Schuljahr bis heute)."""
    c = _make_client(args)
    sy = c.resolve_schoolyear_id(override=args.school_year_id)
    start, end = _resolve_von_bis(args, c, sy)
    entries = _open_period_entries(c, sy, start, end)
    seit = _vorrat_starten(args)
    if seit:
        entries = [e for e in entries if (e.get("date") or "") >= seit]
    if not entries:
        return _no_open_periods(args)
    if args.json:
        clean = [{k: v for k, v in e.items() if not k.startswith("_")}
                 for e in entries]
        print(json.dumps(clean, indent=2, ensure_ascii=False))
        return 0
    for e in entries:
        print(
            f"{_anzeige(e['periodId']):>10}  {e['date']}T{e['time']}  "
            f"{_anzeige(e['class']):8} {_anzeige(e['subject']):8} "
            f"topicId={_anzeige(e['topicId'])}"
        )
    return 0


def cmd_offen_status(args: argparse.Namespace) -> int:
    """Überblick offener Perioden, gruppiert nach Fach, Klasse, Monat."""
    c, sy, periods = _fetch_open_periods(args)
    if not periods:
        return _no_open_periods(args)
    summaries = [_period_summary(p) for p in periods]
    if args.json:
        print(json.dumps(summaries, indent=2, ensure_ascii=False))
        return 0
    by_subject = Counter(s["subject"] for s in summaries)
    print(f"offene Perioden gesamt: {len(summaries)}")
    print("\n--- nach Fach ---")
    for subj, cnt in by_subject.most_common():
        print(f"  {_anzeige(subj):8} {cnt}")
    combos: dict[tuple, int] = defaultdict(int)
    for s in summaries:
        combos[(s["class"], s["subject"])] += 1
    print("\n--- nach Klasse + Fach ---")
    for (cls, subj), cnt in sorted(
            combos.items(),
            key=lambda kv: ((kv[0][0] or ""), (kv[0][1] or ""))):
        print(f"  {_anzeige(cls):8} {_anzeige(subj):8} {cnt:3}")
    return 0


def cmd_offen_verifizieren(args: argparse.Namespace) -> int:
    """Prüfen, welche offenen Perioden wirklich ohne Lehrstoff-Text sind
    (vs. nur fehlender Absenzenprüfung)."""
    c, sy, periods = _fetch_open_periods(args)
    if not periods:
        return _no_open_periods(args)

    wirklich_leer, mit_text = _verifiziere_perioden(c, sy, periods)

    if args.json:
        print(json.dumps({
            "trulyEmpty": wirklich_leer,
            "hasText": mit_text,
        }, indent=2, ensure_ascii=False))
        return 0

    print(f"offene Perioden: {len(periods)}")
    print(f"  wirklich leer (kein Lehrstoff-Text): {len(wirklich_leer)}")
    print(f"  mit Text (nur Absenzenprüfung fehlt): {len(mit_text)}")
    if wirklich_leer:
        print("\n--- wirklich leer ---")
        for s in wirklich_leer:
            print(f"  {_anzeige(s['periodId']):>10} {_anzeige(s['class']):6} "
                  f"{_anzeige(s['subject']):6} {_anzeige(s['date'])}")
    if mit_text:
        print(f"\n--- mit Text ({len(mit_text)}) — erste 5 ---")
        for s in mit_text[:5]:
            print(f"  {_anzeige(s['periodId']):>10} {_anzeige(s['class']):6} "
                  f"{_anzeige(s['subject']):6} {_anzeige(s['date'])} "
                  f"text={_anzeige(s.get('topicText'))!r}")
    return 0


def _is_interactive() -> bool:
    """True, wenn stdin ein TTY ist (--edit-Non-interactive-Safety, WP5)."""
    return sys.stdin.isatty()


def _tabelle_text(blocks: list[dict], skipped: list[dict]) -> str:
    """WP5 (#33): deterministische Markdown-Tabelle der Vorschlags-Blöcke.

    Stdout bleibt tabellenrein (kein JSON-Mix); Zellen mit None/'' als
    „—“ (`_anzeige`), `|` escapet, Zeilenumbrüche zu Leerzeichen,
    Vorschlag auf 60 Zeichen gekürzt. skipped (kein Vorschlag) kommt
    als eigene Tabelle dahinter.
    """
    def zelle(v) -> str:
        return (_anzeige(v).replace("|", "\\|").replace("\n", " "))

    def kurz(text, n: int = 60) -> str:
        s = text or ""
        return s if len(s) <= n else s[:n - 1] + "…"

    lines = [
        "| periodId | Datum | Klasse | Fach | Art | Quelle | Vorschlag |",
        "|---|---|---|---|---|---|---|",
    ]
    for b in blocks:
        lines.append(
            f"| {b.get('periodId')} | {b.get('date')} "
            f"| {zelle(b.get('class'))} | {zelle(b.get('subject'))} "
            f"| {zelle(b.get('kind'))} | {zelle(b.get('source'))} "
            f"| {zelle(kurz(b.get('proposedText')))} |"
        )
    if skipped:
        lines.append("")
        lines.append("Übersprungen (kein Vorschlag):")
        lines.append("| periodId | Datum | Klasse | Fach | Grund |")
        lines.append("|---|---|---|---|---|")
        for b in skipped:
            lines.append(
                f"| {b.get('periodId')} | {b.get('date')} "
                f"| {zelle(b.get('class'))} | {zelle(b.get('subject'))} "
                f"| {zelle(kurz(b.get('warning'), 80))} |"
            )
    return "\n".join(lines)


def _edit_blocks(blocks: list[dict]) -> list[dict]:
    """WP5 (#33): interaktive Bestätigung je Block.

    Je Block [Enter] = Vorschlag übernehmen, `s` = überspringen,
    beliebige Eingabe = eigener Text. Liefert die bestätigten Einträge
    im Batch-Format von `offen eintragen --datei`. Blöcke ohne
    Vorschlag werden per [Enter] übersprungen (leerer Text bestätigt
    nichts).
    """
    confirmed: list[dict] = []
    total = len(blocks)
    for i, b in enumerate(blocks, 1):
        text = b.get("proposedText")
        print(f"\n[{i}/{total}] {_anzeige(b.get('class'))} "
              f"{_anzeige(b.get('subject'))} {b.get('date')} "
              f"kind={b.get('kind')} quelle={b.get('source')} "
              f"(periodId {b.get('periodId')})")
        if text:
            print(f"  Vorschlag: {text}")
        else:
            print("  Vorschlag: (keiner — Text eingeben oder überspringen)")
        antwort = input(
            "[Enter] übernehmen | s = überspringen | eigener Text: ").strip()
        if antwort.lower() == "s":
            continue
        text_final = antwort or text
        if not text_final:
            continue
        confirmed.append({
            "periodId": b.get("periodId"),
            "topicId": b.get("topicId"),
            "text": text_final,
            "classId": b.get("classId"),
            "start": b.get("start"),
            "end": b.get("end"),
            "date": b.get("date"),
            "blockPeriods": b.get("blockPeriods") or [],
        })
    return confirmed


def cmd_offen_vorschlag(args: argparse.Namespace) -> int:
    """Offene Perioden + Git-Commits/Diffs je Tages-Block laden,
    Vorschlag-JSON für den Skill/Agenten ausgeben (immer Testlauf —
    schreibt nichts).

    Ausgabe: JSON mit `blocks` (je Tages-Block: Perioden, Commits, Diffs,
    proposedText) und `skipped` (weder Repo-Mapping noch Supplierung).
    Texte prüfen, bestätigen, dann `offen eintragen --datei <json>`
    ausführen.

    Gruppierung ist TAGESGENAU: (lsId, Datum) — eine Jahrgangs-Lesson
    (gleiche lsId über Monate) liefert je Tag einen eigenen Block mit
    den Commits genau dieses Datums. Blockpartner am selben Tag
    (Doppelperiode) werden vom Server mit-aktualisiert.

    Je Block zusätzlich `candidates: [{source, text, evidence}, ...]`
    — alle Textquellen geordnet nach Priorität, beste Quelle zuerst;
    `proposedText`/`source` bleiben (Kompatibilität) der beste
    Kandidat. `kind` beschreibt die Unterrichtsform des Blocks
    (regular|exam|additional|event|supplier, WP3 #32 — aus dem Typ des
    Klassen-Stundenplan-Blocks bzw. EVENT-/Supplier-Erkennung);
    `source` bleibt die Textquelle.

    Textquellen in Priorität:
    1. Festtext (FIXED_TEXT_SUBJECTS: SS, BESP)
    2. Nicht-Unterrichts-Block (EVENT, z. B. Lehrausgang) — Label
       aus dem Klassen-Stundenplan
    3. Supplierung (eigener Lehrer als ADDED im Block, removed-Original
       oder substitutionText) -> SUPPLIER_TEXT (auch supplierene
       Perioden verpflichten zur Lehrstoff-Eintragung); Vorrang vor
       Git, weil fremder Klassenstoff sonst in den Vorschlag rutscht
    3a. Prüfungstermin (Typ EXAM im Klassenplan) -> Exam-Kandidat
        "PLF/Test <Fach>" (EXAM_TEXT_PREFIX) — nur Vorschlag,
        Bestätigung bleibt Pflicht
    4. README-DatumsTabellen, Datumsordner, Semesterplan und
       *.stoff.md-Stoffabgrenzungen im gemappten Fach-Repo (exakter
       Termintag)
    5. Parallelklassen-Lockstep (WP4 #34): bleibt der Block ohne
       eigenen Befund aus 1-4 (bzw. trägt nur Git-/Modulmarker-
       Kandidaten), wird der beste Kandidat einer Parallelklasse
       derselben Lockstep-Gruppe (Tabelle parallelklassen.json,
       --parallel-tabelle / WEBUNTIS_PARALLELKLASSEN) an einem
       ausgerichteten Termin (Offset ± Toleranz) als zusätzlicher
       Kandidat der Quelle "parallel" vor Git übernommen — Bestätigung
       bleibt Pflicht
    6. Git-Verlauf des gemappten Fach-Repos (±Fenster), relevanz-
       gefiltert (--alle-commits deaktiviert den Filter)
    7. WebUntis-Modulmarker (lessonInfo/lessonText) als schwächster
       Kandidat (auch für ADDITIONAL_PERIOD-Blöcke — deren Modulmarker,
       z. B. "Theorie", ist die erwartete Textquelle)
    8. sonst: dummy bzw. skipped

    WP5 (#33): `--tabelle` gibt statt des JSON eine deterministische
    Markdown-Tabelle aus (stdout tabellenrein); `--edit` bestätigt je
    Block interaktiv ([Enter] übernehmen, `s` überspringen, eigener
    Text) und schreibt die bestätigte Batch-JSON in `--ausgabe` —
    keine Hand-JSON-Bastelei mehr. Ohne TTY bricht `--edit` mit
    Usage-Fehler ab.
    """
    from webuntis_cli import quellen
    from webuntis_cli.client import (
        SUPPLIER_TEXT,
        EXAM_TEXT_PREFIX,
        FIXED_TEXT_SUBJECTS,
        entry_event_text,
        entry_is_supplier,
        entry_kind,
        repos_for_subject,
    )
    from webuntis_cli.gitlog import (
        get_commit_diff_by_name,
        get_commits_for_class,
    )

    tabelle = getattr(args, "tabelle", False)
    edit = getattr(args, "edit", False)
    ausgabe = getattr(args, "ausgabe", None)
    if tabelle and edit:
        usage_error(args, "--tabelle und --edit schließen sich aus")
    if edit and not ausgabe:
        usage_error(args, "--edit braucht --ausgabe <pfad> (Zieldatei der "
                          "bestätigten Batch-JSON)")
    if ausgabe and not edit:
        usage_error(args, "--ausgabe nur mit --edit")
    if edit and not _is_interactive():
        usage_error(args, "--edit ist interaktiv, aber stdin ist kein TTY "
                          "— Batch-JSON stattdessen per Skill/Agent bauen")

    # WP4 (#34): Parallelklassen-Tabelle früh laden (Flag > Umgebungs-
    # variable > mitgelieferte Datei) — ein explizit falscher Pfad ist
    # ein Usage-Fehler, bevor irgendein Netz-Call passiert.
    try:
        lockstep = quellen.load_lockstep_tabelle(
            getattr(args, "parallel_tabelle", None))
    except (OSError, ValueError) as exc:
        usage_error(args, f"Parallelklassen-Tabelle unlesbar: {exc}")

    c, sy, periods = _fetch_open_periods(args)
    if not periods:
        return _no_open_periods(args)

    alle_commits = getattr(args, "alle_commits", False)
    summaries = []
    for p in periods:
        s = _period_summary(p)
        s["_untis_marker"] = quellen.untis_marker(p)
        summaries.append(s)
    # Tages-Blöcke: (lsId, Datum) — Fallback (Klasse, Fach, Datum) nur
    # ohne lsId. NICHT über die Jahrgangs-lsId gruppieren: der Text ist
    # tagesbezogen, ein PUT je Block-Partner am selben Tag reicht.
    blocks: dict[tuple, list[dict]] = defaultdict(list)
    for s in summaries:
        lsid = s.get("lsId")
        key = ("lsid", lsid, s["date"]) if lsid is not None else \
            ("fallback", s["class"], s["subject"], s["date"])
        blocks[key].append(s)

    blocks_out: list[dict] = []
    skipped: list[dict] = []
    verarbeitet: list[tuple[dict, list[str]]] = []
    entry_cache: dict[tuple[int, str], list[dict]] = {}
    for key, block_periods in blocks.items():
        p0 = block_periods[0]
        cls = p0["class"]
        subj = p0["subject"]
        d = p0["date"]
        entry = {
            "periodId": p0["periodId"],
            "topicId": p0["topicId"],
            "class": cls,
            "classId": p0["classId"],
            "subject": subj,
            "subjectLong": p0["subjectLong"],
            "date": d,
            "time": p0["time"],
            "lsId": p0["lsId"],
            "kind": "regular",
            "blockPeriods": [bp["periodId"] for bp in block_periods],
        }
        starts = [bp["startIso"] for bp in block_periods if bp.get("startIso")]
        ends = [bp["endIso"] for bp in block_periods if bp.get("endIso")]
        start_iso = min(starts) if starts else f"{d}T{p0['time']}:00"
        if ends:
            end_iso = max(ends)
        else:
            end_iso = start_iso
            entry["warning"] = "kein dtRange.end in open-periods-Payload"
        entry["start"] = start_iso
        entry["end"] = end_iso
        entry["commits"] = []
        candidates: list[dict] = []
        repos: list[str] = []

        if subj in FIXED_TEXT_SUBJECTS:
            candidates.append({
                "source": quellen.SOURCE_FIXED,
                "text": FIXED_TEXT_SUBJECTS[subj],
                "evidence": "Festtext-Fach (FIXED_TEXT_SUBJECTS)",
            })

        # Supplierung/EVENT VOR der Git-Suche prüfen: Ist GRG nur
        # eingesprungen, darf fremder Klassenstoff nicht in den Vorschlag
        # (Beispiel: 1AHWII/INFIx, regulär bei SCS — das Fach-Repo
        # liefert trotzdem Commits zur Klasse, weil INFI auf GRG-INFI
        # gemappt ist). Ein Stundenplan-Call je Klasse+Tag (gecacht).
        else:
            cls_id = p0.get("classId")
            day_entry: dict | None = None
            if cls_id is not None:
                cache_key = (cls_id, d)
                if cache_key not in entry_cache:
                    try:
                        entry_cache[cache_key] = c.get_day_entries(
                            cls_id, d, school_year_id=sy)
                    except Exception as e:  # Netz/Rechte: konservativ weiter
                        entry_cache[cache_key] = []
                        entry.setdefault(
                            "warning",
                            f"Stundenplan-Check fehlgeschlagen: {e}")
                for e in entry_cache[cache_key]:
                    if p0["periodId"] in (e.get("ids") or []):
                        day_entry = e
                        break

            kind = entry_kind(day_entry)
            event_text = entry_event_text(day_entry)
            is_supplier = (day_entry is not None
                           and entry_is_supplier(day_entry))
            if kind is None:
                kind = ("event" if event_text
                        else "supplier" if is_supplier else "regular")
            entry["kind"] = kind

            if kind == "event":
                candidates.append({
                    "source": quellen.SOURCE_EVENT,
                    "text": event_text,
                    "evidence": "EVENT-Label im Klassen-Stundenplan",
                })
            elif kind == "supplier":
                candidates.append({
                    "source": quellen.SOURCE_SUPPLIER,
                    "text": SUPPLIER_TEXT,
                    "evidence": "Supplierung im Klassen-Stundenplan "
                                "(ADDED/removed/substitutionText)",
                })

            # regular/exam/additional: Repo-Datei- und Git-Quellen
            # weiter sammeln (nur tiefer priorisiert) — auch ein
            # Prüfungs- oder Zusatztermin kann Modulmarker/Repo-Befund
            # als Ergänzung haben; event/supplier bleiben Festtext.
            if kind in ("regular", "exam", "additional"):
                if kind == "exam":
                    base = subj or p0.get("subjectLong") or ""
                    candidates.append({
                        "source": quellen.SOURCE_EXAM,
                        "text": f"{EXAM_TEXT_PREFIX} {base}".strip(),
                        "evidence": "Typ EXAM im Klassen-Stundenplan "
                                    "(Prüfungstermin) — Vorschlag, "
                                    "Bestätigung Pflicht",
                    })
                repos = repos_for_subject(subj)
                # Repo-Datei-Quellen (exakter Termintag), priorisiert
                candidates.extend(quellen.collect_repo_candidates(
                    cls, date.fromisoformat(d), repos))
                commits = get_commits_for_class(
                    cls, date.fromisoformat(d), repo_filter=repos,
                )
                relevant, excluded = quellen.split_relevant(
                    commits, alle=alle_commits)
                if commits:
                    commit_data: list[dict] = []
                    # Hash-basiert statt id()-Identität: robuster, falls
                    # dasselbe Commit-Objekt zweimal auftaucht oder ein
                    # frisches Objekt dieselbe Revision trägt (Fix #29).
                    rel_set = {(ci.repo, ci.hash) for ci in relevant}
                    for ci in commits:
                        commit_data.append({
                            "repo": ci.repo,
                            "hash": ci.hash,
                            "date": ci.date,
                            "message": ci.message,
                            "files": ci.files[:5],
                            "diff": get_commit_diff_by_name(
                                ci.repo, ci.hash),
                            "relevant": (ci.repo, ci.hash) in rel_set,
                            "score": quellen.commit_relevance(ci),
                        })
                    entry["commits"] = commit_data
                if relevant:
                    msgs = [ci.message for ci in relevant if ci.message]
                    evidence = (
                        f"{len(relevant)} relevante Commit(s); "
                        f"{len(excluded)} irrelevante ausgeschlossen "
                        "(Relevanz-Filter)"
                    )
                    if alle_commits:
                        evidence = (
                            f"alle {len(commits)} Commit(s) "
                            "(--alle-commits, Filter deaktiviert)")
                    candidates.append({
                        "source": quellen.SOURCE_GIT,
                        "text": ("; ".join(dict.fromkeys(msgs))[:240]
                                 if msgs else "(no messages)"),
                        "evidence": evidence,
                    })
                elif commits:
                    entry.setdefault("warning", (
                        f"alle {len(commits)} Commit(s) als irrelevante "
                        "eingestuft (Relevanz-Filter) — --alle-commits "
                        "zeigt sie roh"))
                marker = p0.get("_untis_marker")
                if marker:
                    candidates.append({
                        "source": quellen.SOURCE_UNTIS,
                        "text": marker,
                        "evidence": "WebUntis-Modulmarker "
                                    "(lessonInfo/lessonText)",
                    })

        entry["candidates"] = candidates
        verarbeitet.append((entry, repos))

    # WP4 (#34): Parallelklassen-Lockstep — Blöcke ohne eigenen Befund
    # (bzw. nur mit Git-/Modulmarker-Kandidaten) aus einer Parallelklasse
    # derselben Gruppe speisen. ZUSÄTZLICHER Kandidat, kein Überschreiben:
    # eigene Befunde (PARALLEL_BLOCKING) verdrängen die Fremdklasse immer;
    # vor git/untis einsortiert, weil der Text aus einer FREMDEN Klasse
    # stammt und nur der ausgerichtete Termin übereinstimmen muss. Die
    # Befund-Blöcke werden VOR den Einfügungen gesammelt (keine Ketten).
    if lockstep.gruppen:
        funde = [(e["class"], e["subject"], e["date"],
                  e["candidates"][0])
                 for e, _ in verarbeitet if e["candidates"]]
        for entry, _repos in verarbeitet:
            cands = entry["candidates"]
            if any(c.get("source") in quellen.PARALLEL_BLOCKING
                   for c in cands):
                continue
            par = quellen.parallel_candidate(
                lockstep, entry["class"], entry["subject"],
                entry["date"], funde)
            if not par:
                continue
            idx = len(cands)
            for i, c in enumerate(cands):
                if c.get("source") in (quellen.SOURCE_GIT,
                                       quellen.SOURCE_UNTIS):
                    idx = i
                    break
            cands.insert(idx, par)

    for entry, repos in verarbeitet:
        if entry["candidates"]:
            entry["source"] = entry["candidates"][0]["source"]
            entry["proposedText"] = entry["candidates"][0]["text"]
            blocks_out.append(entry)
        elif repos:
            # kein Kandidat, aber gemappt: dummy (kein Unterricht gefunden)
            entry["source"] = quellen.SOURCE_DUMMY
            entry["proposedText"] = (
                f"(kein Unterricht gefunden für {entry['class']} "
                f"am {entry['date']})"
            )
            blocks_out.append(entry)
        else:
            # weder Repo-Mapping noch Kandidat: skipped mit Hinweis
            entry["source"] = quellen.SOURCE_SKIPPED
            entry["proposedText"] = None
            warn = entry.pop("warning", None)
            msg = (
                f"Fach '{entry['subject']}' nicht in SUBJECT_REPO_MAP und "
                "keine Supplierung — in src/webuntis_cli/client.py ergänzen "
                "oder Text manuell formulieren"
            )
            entry["warning"] = msg if warn is None else f"{warn}; {msg}"
            skipped.append(entry)

    blocks_out.sort(key=lambda e: e.get("start") or "")
    skipped.sort(key=lambda e: e.get("start") or "")
    if tabelle:
        print(_tabelle_text(blocks_out, skipped))
        print(f"\n{len(blocks_out)} Tages-Blöcke ({len(skipped)} "
              "übersprungen) — bestätigen mit `offen vorschlag --edit "
              "--ausgabe <pfad>`",
              file=sys.stderr)
        return 0
    if edit:
        alle = sorted(blocks_out + skipped,
                      key=lambda e: e.get("start") or "")
        confirmed = _edit_blocks(alle)
        with open(ausgabe, "w", encoding="utf-8") as fh:
            json.dump(confirmed, fh, indent=2, ensure_ascii=False)
        print(f"\nBatch geschrieben: {ausgabe} "
              f"({len(confirmed)} Einträge, "
              f"{len(alle) - len(confirmed)} übersprungen) — "
              "eintragen mit `offen eintragen --datei "
              f"{ausgabe}`")
        return 0
    output = {"blocks": blocks_out, "skipped": skipped}
    print(json.dumps(output, indent=2, ensure_ascii=False))
    print(
        f"\n{len(blocks_out)} Tages-Blöcke ({len(skipped)} übersprungen) — "
        f"Texte prüfen, dann `offen eintragen --datei <json>` ausführen",
        file=sys.stderr,
    )
    return 0


def cmd_offen_eintragen(args: argparse.Namespace) -> int:
    """Bestätigte Lehrstoffe aus einer JSON-Datei eintragen (Write).

    Format: [{periodId, topicId, text, classId, start, end, date,
    blockPeriods}, ...].
    Je Eintrag ein PUT (+Lesson-Details-URL bei classId/start/end/date).
    Zwischen PUTs --pause Sekunden (IP-Rate-Limit).
    --testlauf (Standard) zeigt nur; mit --ausfuehren wird geschrieben.

    WP6 (#32): Overwrite-Schutz — steht hinter einer Periode schon ein
    anderer Lehrstoff-Text, wird der Eintrag übersprungen (Warnung +
    Diff auf stderr); nur mit --force überschrieben (--ersetzen ist
    das lesbare Synonym, WP5 #33). Nach jedem PUT werden alle
    Block-Partner verifiziert (GET lesson-topic) und fehlende Partner
    nachgezogen; das Receipt je Eintrag trägt
    `verifiedPartners`/`retriedPartners` (sowie Logzeilen auf stderr).

    WP5 (#33): `--nur <periodId>` (mehrfach angebbar, Komma-Liste
    erlaubt) filtert die Batch-Datei auf genau diese Perioden — der
    Einzelpfad zur Korrektur eines falschen Texts mit genau einem
    Befehl, ohne die übrigen Einträge anzufassen.
    """
    from pathlib import Path
    items = json.loads(Path(args.datei).read_text(encoding="utf-8"))
    nur_raw = getattr(args, "nur", None) or []
    if nur_raw:
        pids: list[int] = []
        for chunk in nur_raw:
            for part in str(chunk).split(","):
                part = part.strip()
                if not part:
                    continue
                try:
                    pids.append(int(part))
                except ValueError:
                    usage_error(args, f"--nur: ungültige periodId "
                                      f"{part!r}")
        nur_set = set(pids)
        items = [it for it in items if it.get("periodId") in nur_set]
        fehlen = sorted(nur_set - {it.get("periodId") for it in items})
        if fehlen:
            usage_error(args, f"--nur: periodId(s) nicht in Batch-Datei: "
                              f"{fehlen}")
    if args.testlauf:
        print(json.dumps(items, indent=2, ensure_ascii=False))
        print(f"\nTESTLAUF: {len(items)} Eintrag/Einträge würden geschrieben "
              "(kein Write); mit --ausfuehren ausführen.", file=sys.stderr)
        return 0
    c = _make_client(args)
    sy = c.resolve_schoolyear_id(override=args.school_year_id)
    results = _submit_topic_entries(
        c, sy, items, delay=args.pause, url_fields=True,
        verify=True, force=getattr(args, "force", False))
    print(json.dumps(results, indent=2, ensure_ascii=False))
    ok = sum(1 for r in results if r.get("ok"))
    skipped = sum(1 for r in results if r.get("skipped"))
    msg = f"\n{ok}/{len(results)} aktualisiert"
    if skipped:
        msg += (f" ({skipped} übersprungen — vorhandener Text, "
                "--force zum Überschreiben)")
    print(msg, file=sys.stderr)
    return 0 if ok == len(results) else 1


def cmd_offen_festtexte(args: argparse.Namespace) -> int:
    """Offene Perioden mit Festtext-Fächern (SS, BESP) füllen.

    --testlauf (Standard) zeigt nur, --ausfuehren trägt wirklich ein.
    """
    from webuntis_cli.client import FIXED_TEXT_SUBJECTS
    c, sy, periods = _fetch_open_periods(args)
    if not periods:
        return _no_open_periods(args)

    fixed_periods = []
    for p in periods:
        s = _period_summary(p)
        if s["subject"] in FIXED_TEXT_SUBJECTS:
            entry = dict(s)
            entry["text"] = FIXED_TEXT_SUBJECTS[s["subject"]]
            fixed_periods.append(entry)

    if not fixed_periods:
        print("(keine Festtext-Fächer in offenen Perioden)" if not args.json
              else "[]")
        return 0

    if args.testlauf:
        if args.json:
            print(json.dumps(fixed_periods, indent=2, ensure_ascii=False))
        else:
            print(f"{len(fixed_periods)} Festtext-Perioden (TESTLAUF):")
            for e in fixed_periods:
                print(f"  {_anzeige(e['periodId']):>10} "
                      f"{_anzeige(e['class']):6} "
                      f"{_anzeige(e['subject']):6} {_anzeige(e['date'])} "
                      f"text={e['text']!r}")
            print("Eintragen mit --ausfuehren.", file=sys.stderr)
        return 0

    results = _submit_topic_entries(c, sy, fixed_periods, delay=args.pause)
    ok = sum(1 for r in results if r.get("ok"))
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        by_period = {e["periodId"]: e for e in fixed_periods}
        for r in results:
            e = by_period.get(r.get("periodId"), {})
            status = "ok" if r.get("ok") else f"FEHLER: {r.get('error', '?')}"
            print(f"  {_anzeige(r.get('periodId')):>10} "
                  f"{_anzeige(e.get('class')):6} "
                  f"{_anzeige(e.get('subject')):6} "
                  f"{_anzeige(e.get('date'))} "
                  f"{status}")
    print(f"\n{ok}/{len(results)} Festtext-Perioden eingetragen",
          file=sys.stderr)
    return 0 if ok == len(results) else 1


def cmd_offen_pruefen(args: argparse.Namespace) -> int:
    """Absenzenprüfung für offene Perioden durchführen (Write).

    Mit --datei: Perioden aus JSON-Datei ([{periodId}, ...]).
    Ohne: alle prüfbedürftigen Perioden im Zeitraum (Default: Schuljahr
    bis heute). Zwischen den Calls --pause Sekunden (IP-Rate-Limit).
    --testlauf (Standard) zeigt nur; mit --ausfuehren wird geprüft.
    """
    from pathlib import Path
    c = None
    if args.datei:
        items = json.loads(Path(args.datei).read_text(encoding="utf-8"))
        pids = [it["periodId"] for it in items]
    else:
        c, sy, periods = _fetch_open_periods(args)
        need = [p for p in periods if p.get("absCheckNeeded")]
        print(f"offene Perioden: {len(periods)}, "
              f"prüfbedürftig: {len(need)}", file=sys.stderr)
        pids = [p.get("period", {}).get("id") for p in need]
    if args.testlauf:
        print(json.dumps([{"periodId": p} for p in pids], indent=2,
                         ensure_ascii=False))
        print(f"\nTESTLAUF: {len(pids)} Periode(n) würden geprüft (kein "
              "Write); mit --ausfuehren ausführen.", file=sys.stderr)
        return 0
    if c is None:
        c = _make_client(args)
    results = _pruefe_absenzen(c, pids, args.pause)
    print(json.dumps(results, indent=2, ensure_ascii=False))
    ok = sum(1 for r in results if r.get("ok"))
    print(f"\n{ok}/{len(results)} Absenzen geprüft", file=sys.stderr)
    return 0 if ok == len(results) else 1


def cmd_offen_abschliessen(args: argparse.Namespace) -> int:
    """Lauf-Abschluss in einem Befehl (WP7 #33): Batch eintragen →
    Absenzen prüfen → verifizieren.

    Nutzt die bestehenden Bausteine (`_submit_topic_entries`,
    `_pruefe_absenzen`, `_verifiziere_perioden`) statt sie zu
    kopieren. --testlauf (Standard) zeigt nur den Plan (Batch +
    prüfbedürftige Perioden, ohne zu schreiben — die Verifikations-
    Calls bleiben aus); mit --ausfuehren werden alle drei Schritte
    ausgeführt und die Receipts in einem JSON zusammengefasst
    (`eingetragen`, `absenzen`, `offenLeer`, `offenMitText`).
    Exit 0, wenn alle Einträge und alle Absenzenprüfungen ok sind.
    """
    from pathlib import Path
    items = json.loads(Path(args.datei).read_text(encoding="utf-8"))
    c, sy, periods = _fetch_open_periods(args)
    need = [p for p in periods if p.get("absCheckNeeded")]
    pids = [(p.get("period") or {}).get("id") for p in need]
    if args.testlauf:
        print(json.dumps({
            "testlauf": True,
            "batch": items,
            "pruefbeduerftig": [{"periodId": p} for p in pids],
        }, indent=2, ensure_ascii=False))
        print(f"\nTESTLAUF: {len(items)} Eintrag/Einträge schreiben, "
              f"{len(pids)} Absenzenprüfung(en), danach verifizieren — "
              "mit --ausfuehren ausführen.", file=sys.stderr)
        return 0
    submitted = _submit_topic_entries(
        c, sy, items, delay=args.pause, url_fields=True,
        verify=True, force=getattr(args, "force", False))
    absenzen = _pruefe_absenzen(c, pids, args.pause)
    # Zweit-Fetch OHNE Arbeitsvorrat-Logik: keine erneute Watermark-
    # Schreibung, kein --neu-Filter der Verifizierung gegen die eben
    # geschriebene Watermark (die soll das Gesamtergebnis pruefen).
    _, sy2, periods2 = _fetch_open_periods(args, vorrat=False)
    leer, mit_text = _verifiziere_perioden(c, sy2, periods2)
    print(json.dumps({
        "eingetragen": submitted,
        "absenzen": absenzen,
        "offenLeer": leer,
        "offenMitText": len(mit_text),
    }, indent=2, ensure_ascii=False))
    ok_sub = all(r.get("ok") for r in submitted)
    ok_abs = all(r.get("ok") for r in absenzen)
    print(f"\nabschliessen: {sum(1 for r in submitted if r.get('ok'))}"
          f"/{len(submitted)} eingetragen, "
          f"{sum(1 for r in absenzen if r.get('ok'))}/{len(absenzen)} "
          f"Absenzen geprüft, {len(leer)} offene Perioden ohne Text",
          file=sys.stderr)
    return 0 if (ok_sub and ok_abs) else 1
