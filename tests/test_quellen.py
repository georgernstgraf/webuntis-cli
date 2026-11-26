"""quellen: Kandidaten aus Repo-Dateien + Commit-Relevanz (Issue #31).

Synthetische Fixture-Repos in tmp_path — echte ~/repos/georgernstgraf/
GRG-*-Repos werden in Tests NIEMALS gelesen. Fiktive Daten only.
"""

import datetime
import re

from webuntis_cli import quellen
from webuntis_cli.gitlog import CommitInfo, resolve_class_folders_for_date

D = datetime.date


def _cls_folders(cls, when):
    return resolve_class_folders_for_date(cls, when)


def _readme(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# ----- Quelle 1: README-DatumsTabellen --------------------------------------

def test_readme_datums_ueberschrift(tmp_path):
    repo = tmp_path / "GRG-X"
    _readme(repo / "3aaif" / "README.md", """# 3AAIF

## 2026-11-06__rbasics_chisq

- Chi-Quadrat in R
- Aufgabe: Datensatz laden
""")
    got = quellen.readme_candidates(repo, _cls_folders("3AAIF", D(2026, 11, 6)),
                                    D(2026, 11, 6))
    assert len(got) == 1
    assert got[0]["source"] == "readme"
    assert "Chi-Quadrat in R" in got[0]["text"]
    assert "Aufgabe" in got[0]["text"]
    assert re.search(r"README\.md:\d+", got[0]["evidence"])


def test_readme_aufgaben_bullet(tmp_path):
    repo = tmp_path / "GRG-X"
    _readme(repo / "4ahwit" / "README.md", """# 4AHWIT

## Aufgaben ganzes Semester

- 2026-11-17: Schulübung zu Hause fertig machen
- 2026-10-06: ggplot als Selbststudium
""")
    got = quellen.readme_candidates(repo, _cls_folders("4AHWIT", D(2026, 11, 17)),
                                    D(2026, 11, 17))
    assert len(got) == 1
    assert got[0]["text"] == "Schulübung zu Hause fertig machen"


def test_readme_anderes_datum_kein_treffer(tmp_path):
    repo = tmp_path / "GRG-X"
    _readme(repo / "3aaif" / "README.md", "## 2026-11-06__rbasics\n\n- x\n")
    for when in (D(2026, 11, 13), D(2026, 11, 5)):
        assert quellen.readme_candidates(
            repo, _cls_folders("3AAIF", when), when) == []


# ----- Pipe-Tabellen-Zeilen (Review-Fix #29) ---------------------------------

def test_readme_pipe_tabelle_erste_zelle_datum(tmp_path):
    repo = tmp_path / "GRG-X"
    _readme(repo / "3aaif" / "README.md", """# 3AAIF

| Datum | Thema | Aufgabe |
|-------|-------|---------|
| 2026-11-06 | Chi-Quadrat | Datensatz laden |
| 2026-11-13 | Regression | Folien Teil 2 |
""")
    got = quellen.readme_candidates(repo, _cls_folders("3AAIF", D(2026, 11, 6)),
                                    D(2026, 11, 6))
    assert len(got) == 1
    assert got[0]["source"] == "readme"
    assert got[0]["text"] == "Chi-Quadrat — Datensatz laden"
    assert re.search(r"README\.md:\d+", got[0]["evidence"])
    assert "Tabellen-Zeile" in got[0]["evidence"]


def test_readme_pipe_tabelle_ohne_abschliessende_pipe(tmp_path):
    """Zeile ohne abschliessenden `|` (abgeschnittene Tabelle) matcht."""
    repo = tmp_path / "GRG-X"
    _readme(repo / "3aaif" / "README.md",
            "| 2026-11-06 | Border-Box Übung\n")
    got = quellen.readme_candidates(repo, _cls_folders("3AAIF", D(2026, 11, 6)),
                                    D(2026, 11, 6))
    assert len(got) == 1
    assert got[0]["text"] == "Border-Box Übung"


def test_readme_pipe_tabelle_und_bullets_unverändert(tmp_path):
    """Alle drei Formate nebeneinander: je ein Kandidat — die bestehenden
    `-`-Bullet- und `##`-Formate verhalten sich unverändert."""
    repo = tmp_path / "GRG-X"
    _readme(repo / "4ahwit" / "README.md", """# 4AHWIT

## 2026-11-10__rbasics

- Folien Teil 1

- 2026-11-10: Schulübung fertig machen

| 2026-11-10 | Tabelle-Thema | Aufgabe X |
""")
    got = quellen.readme_candidates(repo, _cls_folders("4AHWIT", D(2026, 11, 10)),
                                    D(2026, 11, 10))
    assert len(got) == 3
    assert "Folien Teil 1" in got[0]["text"]          # ##-Überschrift
    assert "Schulübung fertig machen" in got[1]["text"]  # -Bullet
    assert got[2]["text"] == "Tabelle-Thema — Aufgabe X"  # Pipe-Tabelle


# ----- Quelle 2: Datumsordner ------------------------------------------------

def test_datumsordner_kandidat(tmp_path):
    repo = tmp_path / "GRG-X"
    (repo / "3aaif" / "2026-11-10__chisq").mkdir(parents=True)
    (repo / "3aaif" / "2026-11-03_anderes").mkdir(parents=True)
    got = quellen.date_folder_candidates(
        repo, _cls_folders("3AAIF", D(2026, 11, 10)), D(2026, 11, 10))
    assert len(got) == 1
    assert got[0]["source"] == "ordner"
    assert got[0]["text"] == "chisq"
    assert "2026-11-10__chisq" in got[0]["evidence"]


# ----- Quelle 3: Semesterplan ------------------------------------------------

def test_semesterplan_zeile_mit_datum(tmp_path):
    repo = tmp_path / "GRG-X"
    _readme(repo / "lehrplan" / "jg4-semesterplan-ws.md",
            "# Plan\n\n| UE | Thema |\n|----|-------|\n"
            "| 7 | **Chi-Quadrat** — Testverfahren, 2026-11-10 |\n")
    got = quellen.semesterplan_candidates(repo, D(2026, 11, 10))
    assert len(got) == 1
    assert got[0]["source"] == "semesterplan"
    assert "Chi-Quadrat" in got[0]["text"]
    assert "jg4-semesterplan-ws.md" in got[0]["evidence"]


# ----- Quelle 4: *.stoff.md --------------------------------------------------

def test_stoff_md_datum_match(tmp_path):
    repo = tmp_path / "GRG-X-T"
    fm = """---
type: Stoffabgrenzung
title: "WS-PLF 1"
description: "Stoff von Anfang bis „Hamiltonsche Graphen“."
datum: "2026-11-20"
status: aktiv
---
"""
    _readme(repo / "3baif" / "2026-11-20__plf1" / "2026-11-20_3baif.stoff.md",
            fm)
    got = quellen.stoff_candidates(repo, D(2026, 11, 20))
    assert len(got) == 1
    assert got[0]["source"] == "stoff"
    assert "Hamiltonsche Graphen" in got[0]["text"]


def test_stoff_md_anderes_datum_leer(tmp_path):
    repo = tmp_path / "GRG-X-T"
    _readme(repo / "3baif" / "x.stoff.md",
            "---\ndatum: \"2026-11-20\"\n---\n")
    assert quellen.stoff_candidates(repo, D(2026, 11, 13)) == []


def test_collect_ordnung_readme_vor_ordner_vor_plan_vor_stoff(tmp_path):
    """Alle vier Repo-Quellen gleichzeitig: Prioritäts-Ordnung."""
    repo = tmp_path / "GRG-Y"
    _readme(repo / "3aaif" / "README.md", "## 2026-11-10\n\n- README-Stoff\n")
    (repo / "3aaif" / "2026-11-10__ordner-thema").mkdir(parents=True)
    _readme(repo / "lehrplan" / "jg3-semesterplan-ws.md",
            "UE 5, 2026-11-10: Plan-Thema\n")
    _readme(repo / "3aaif" / "2026-11-10__plf" / "2026-11-10_3aaif.stoff.md",
            '---\ndatum: "2026-11-10"\ndescription: "Stoff-Abgrenzung"\n---\n')
    got = quellen.collect_repo_candidates(
        "3AAIF", D(2026, 11, 10), ["GRG-Y"], root=tmp_path)
    # beide Datumsordner sind ordner-Kandidaten (sortiert nach Name)
    assert [c["source"] for c in got] == \
        ["readme", "ordner", "ordner", "semesterplan", "stoff"]
    assert [c["text"] for c in got if c["source"] == "ordner"] == \
        ["ordner-thema", "plf"]


# ----- Quelle 5: WebUntis-Modulmarker ----------------------------------------

def test_untis_marker_lessoninfo():
    assert quellen.untis_marker(
        {"period": {"lessonInfo": "Graphentheorie"}}) == "Graphentheorie"
    assert quellen.untis_marker(
        {"period": {"lessonText": "Theorie"}}) == "Theorie"
    assert quellen.untis_marker({"lessonInfo": "UMS"}) == "UMS"


def test_untis_marker_null_oder_fehlend():
    # JSON null (nicht nur fehlend — PITFALLS dict.get-Falle)
    assert quellen.untis_marker(
        {"period": {"lessonInfo": None, "lessonText": None}}) is None
    assert quellen.untis_marker({}) is None
    assert quellen.untis_marker({"period": None}) is None


# ----- WP2: Commit-Relevanz --------------------------------------------------

def _ci(repo="GRG-WMC", files=None, msg="x"):
    return CommitInfo(repo=repo, hash="0" * 40, date="2026-11-17",
                      message=msg, files=files or [])


def test_relevanz_grading_fliegt_raus():
    assert quellen.commit_relevance(
        _ci(files=["3aaif/grading.md"])) < 0
    assert quellen.commit_relevance(
        _ci(files=["3aaif/x_email.json"])) < 0
    assert quellen.commit_relevance(
        _ci(files=["3aaif/noten.tsv"])) < 0
    assert quellen.commit_relevance(
        _ci(files=["archiv/2ahwii/README.md"])) < 0
    assert quellen.commit_relevance(
        _ci(files=["SJ2526/2ahwii/README.md"])) < 0


def test_relevanz_t_repo_wird_abgewertet():
    assert quellen.commit_relevance(
        _ci(repo="GRG-WMC-T", files=["3aaif/notes.md"])) < 0


def test_relevanz_unterricht_bleibt():
    assert quellen.commit_relevance(
        _ci(files=["3aaif/unterricht/KM4-01/lesson.html"])) > 0
    assert quellen.commit_relevance(
        _ci(files=["3aaif/aufgabe.md"])) > 0
    assert quellen.commit_relevance(
        _ci(files=["3aaif/README.md"])) > 0
    assert quellen.commit_relevance(
        _ci(files=["3aaif/2026-11-17_rbasics/folien.md"])) > 0


def test_relevanz_neutral_bleibt_drin():
    assert quellen.commit_relevance(_ci(files=["3aaif/notes.md"])) == 0


def test_split_relevant_default_und_alle():
    grading = _ci(files=["3aaif/grading.md"], msg="grading")
    lesson = _ci(files=["3aaif/unterricht/x/lesson.html"], msg="folien")
    rel, exc = quellen.split_relevant([grading, lesson])
    assert rel == [lesson] and exc == [grading]
    rel_all, exc_all = quellen.split_relevant([grading, lesson], alle=True)
    assert rel_all == [grading, lesson] and exc_all == []


# ----- WP2 + Veto-Regel für gemischte Commits (Review-Fix #29) ---------------

def test_veto_gemischter_commit_irrelevant():
    """grading.md + lesson.html: Score hebt sich auf (0), das Veto
    stuft trotzdem irrelevant — kein Default-Vorschlag (WP2-DoD)."""
    mixed = _ci(files=["3aaif/grading.md",
                       "3aaif/unterricht/KM4-01/lesson.html"],
                msg="grading + folien")
    assert quellen.commit_relevance(mixed) == 0
    assert quellen.commit_relevant(mixed) is False
    rel, exc = quellen.split_relevant([mixed])
    assert rel == [] and exc == [mixed]


def test_veto_reiner_content_commit_bleibt_relevant():
    """Kein abwertender Pfad, Score 0: relevant (kein Veto)."""
    neutral = _ci(files=["3aaif/notes.md"])
    assert quellen.commit_relevance(neutral) == 0
    assert quellen.commit_relevant(neutral) is True
    rel, exc = quellen.split_relevant([neutral])
    assert rel == [neutral] and exc == []


def test_veto_reiner_verwaltungs_commit_irrelevant():
    admin = _ci(files=["3aaif/grading.md"], msg="noten eingetragen")
    assert quellen.commit_relevant(admin) is False
    rel, exc = quellen.split_relevant([admin])
    assert rel == [] and exc == [admin]


def test_veto_gemischt_mit_mehrfach_content_bleibt_relevant():
    """Score > 0 trotz abwertendem Pfad: kein Veto nötig."""
    mixed = _ci(files=["3aaif/grading.md",
                       "3aaif/unterricht/KM4-01/lesson.html",
                       "3aaif/aufgabe.md"])
    assert quellen.commit_relevance(mixed) > 0
    assert quellen.commit_relevant(mixed) is True


def test_veto_alle_commits_uebersteht():
    mixed = _ci(files=["3aaif/grading.md",
                       "3aaif/unterricht/KM4-01/lesson.html"])
    rel_all, exc_all = quellen.split_relevant([mixed], alle=True)
    assert rel_all == [mixed] and exc_all == []


# ----- Text-Hygiene ----------------------------------------------------------

def test_clean_entfernt_markdown_rauschen():
    assert quellen._clean("| **Chi-Quadrat** — Test |") == "Chi-Quadrat — Test"
    assert quellen._clean("[Aufgabe](./aufgabe.md)") == "Aufgabe"


def test_readme_aufgaben_bullet_mehrzeilig(tmp_path):
    """Mehrzeilige Aufgaben-Bullets: Fortsetzungszeilen gehören zum Text."""
    repo = tmp_path / "GRG-X"
    _readme(repo / "4ahwit" / "README.md", """# 4AHWIT

## Aufgaben

- 2026-11-10_rtooling: Recherchiere eigenständig,
das eingelesene Betriebsdaten-File
als Excel auszugeben.
- 2026-10-06: ggplot als Selbststudium
""")
    got = quellen.readme_candidates(repo, _cls_folders("4AHWIT", D(2026, 11, 10)),
                                    D(2026, 11, 10))
    assert len(got) == 1
    assert "rtooling" in got[0]["text"]
    assert "Betriebsdaten-File" in got[0]["text"]
    assert "Selbststudium" not in got[0]["text"]
