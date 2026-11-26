"""offen vorschlag: Tages-Blöcke, PMM-Mapping, Supplierungs-Erkennung.

No network, fictitious data only (anonymized — no real ids/names).
"""

import argparse
import json
from collections import namedtuple
from types import SimpleNamespace

import pytest

from webuntis_cli import cli_offen
from webuntis_cli import client as client_mod
from webuntis_cli import gitlog
from webuntis_cli import quellen
from webuntis_cli.errors import UsageError


# ----- entry_is_supplier (reine Funktion) --------------------------------

def _grid(teachers=None, substitution_text=""):
    """Roh-Grid-Block wie timetable/entries, position1 = TEACHER-Liste."""
    pos1 = []
    for short, status, removed in (teachers or []):
        pos1.append({
            "current": {"type": "TEACHER", "status": status,
                        "shortName": short},
            "removed": removed,
        })
    return {"position1": pos1, "substitutionText": substitution_text}


def test_supplier_added_lehrer():
    assert client_mod.entry_is_supplier(
        _grid([("AAA", "ADDED", None)])) is True


def test_supplier_removed_original():
    removed = {"type": "TEACHER", "status": "REMOVED", "shortName": "BBB"}
    assert client_mod.entry_is_supplier(
        _grid([("AAA", "REGULAR", removed)])) is True


def test_supplier_substitution_text():
    assert client_mod.entry_is_supplier(
        _grid([("AAA", "REGULAR", None)], substitution_text="Vertretung")) \
        is True


def test_kein_supplier_regulaer():
    assert client_mod.entry_is_supplier(
        _grid([("AAA", "REGULAR", None)])) is False


def test_supplier_ignoriert_nicht_lehrer_status():
    # ADDED bei ROOM/CLASS zählt nicht als Supplierung
    entry = {"position3": [{"current": {"type": "ROOM", "status": "ADDED",
                                        "shortName": "A1.01"},
                            "removed": None}],
             "substitutionText": ""}
    assert client_mod.entry_is_supplier(entry) is False


# ----- PMM-Mapping --------------------------------------------------------

def test_pmm_prefix_matchet_varianten():
    for subj in ("PMM", "PMMx", "PMMy", "pmm2"):
        repos = client_mod.repos_for_subject(subj)
        assert "GRG-PMM" in repos, subj
        assert "GRG-PMM-T" in repos, subj


# ----- cmd_offen_vorschlag (Fakes, kein Netz) -----------------------------

_Fixed = namedtuple("_Fixed", "repo hash date message files")


def _raw_period(pid, topic_id, cls, cls_id, subj, subj_long, dt_start, lsid,
                lesson_info=None):
    raw = {
        "topicId": topic_id,
        "topicNeeded": True,
        "absCheckNeeded": False,
        "period": {
            "id": pid,
            "lsId": lsid,
            "dtRange": {"start": dt_start, "end": dt_start[:11] + "10:00"},
            "classes": [{"el": {"name": cls, "id": cls_id}}],
            "subject": {"el": {"nameShort": subj, "name": subj_long}},
        },
    }
    if lesson_info is not None:
        raw["period"]["lessonInfo"] = lesson_info
    return raw


class _FakeClient:
    """Stundenplan-Fake: je Periode ein Grid-Block mit TEACHER-Status."""

    def __init__(self, supplier_by_period, events_by_period=None):
        self._sup = supplier_by_period
        self._ev = events_by_period or {}

    def get_day_entries(self, class_id, day, school_year_id=None):
        out = []
        for pid, is_supplier in self._sup.items():
            out.append({
                "ids": [pid],
                "type": "NORMAL_TEACHING_PERIOD",
                "position1": [{
                    "current": {"type": "TEACHER",
                                "status": ("ADDED" if is_supplier
                                           else "REGULAR"),
                                "shortName": "AAA"},
                    "removed": None,
                }],
                "substitutionText": "",
            })
        for pid, label in self._ev.items():
            out.append({
                "ids": [pid],
                "type": "EVENT",
                "position2": [{"current": {"type": "INFO",
                                           "longName": label}}],
            })
        return out


@pytest.fixture
def vorschlag_env(monkeypatch):
    """Patcht _fetch_open_periods + gitlog; liefert (capturer, args)."""
    state = {}

    def fetch(args):
        return (state["client"], 24, state["periods"])

    monkeypatch.setattr(cli_offen, "_fetch_open_periods", fetch)

    def commits_for(cls, when, repo_filter=None, **kw):
        key = (cls, when.isoformat())
        return state.get("commits", {}).get(key, [])

    def diff_by(repo, hash_, **kw):
        return f"diff-{hash_[:6]}"

    def repo_candidates(cls, when, repos, **kw):
        return state.get("repo_candidates", [])

    monkeypatch.setattr(gitlog, "get_commits_for_class", commits_for)
    monkeypatch.setattr(gitlog, "get_commit_diff_by_name", diff_by)
    monkeypatch.setattr(quellen, "collect_repo_candidates", repo_candidates)

    args = argparse.Namespace(start=None, end=None, school_year_id=None,
                              json=True)
    return state, args


def _run(state, args, capsys):
    rc = cli_offen.cmd_offen_vorschlag(args)
    out = capsys.readouterr().out
    return rc, json.loads(out)


def test_tagesbloecke_nicht_jahreslsid(vorschlag_env, capsys):
    """Gleiche lsId an zwei Tagen -> zwei Blöcke mit je eigenem Commit."""
    state, args = vorschlag_env
    state["client"] = _FakeClient({})
    state["commits"] = {
        ("3AAIFI", "2026-09-08"): [_Fixed("GRG-WMC", "a" * 40,
                                          "2026-09-08", "thema tag1",
                                          ["a.md"])],
        ("3AAIFI", "2026-09-15"): [_Fixed("GRG-WMC", "b" * 40,
                                          "2026-09-15", "thema tag2",
                                          ["b.md"])],
    }
    state["periods"] = [
        _raw_period(1, 11, "3AAIFI", 101, "WMC_1", "Medieninformatik",
                    "2026-09-08T08:00", lsid=900),
        _raw_period(2, 12, "3AAIFI", 101, "WMC_1", "Medieninformatik",
                    "2026-09-15T08:00", lsid=900),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    blocks = out["blocks"]
    assert len(blocks) == 2
    texts = {b["date"]: b["proposedText"] for b in blocks}
    assert texts["2026-09-08"] == "thema tag1"
    assert texts["2026-09-15"] == "thema tag2"
    # Blockpartner: ein Block umfasst die Perioden je Tag
    for b in blocks:
        assert len(b["blockPeriods"]) == 1


def test_blockpartner_am_selben_tag_vereinigt(vorschlag_env, capsys):
    """Doppelperiode (gleiche lsId, gleicher Tag) -> EIN Block."""
    state, args = vorschlag_env
    state["client"] = _FakeClient({})
    state["periods"] = [
        _raw_period(1, 11, "3AAIFI", 101, "WMC_1", "Medieninformatik",
                    "2026-09-08T08:00", lsid=900),
        _raw_period(2, 11, "3AAIFI", 101, "WMC_1", "Medieninformatik",
                    "2026-09-08T08:55", lsid=900),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    assert len(out["blocks"]) == 1
    assert sorted(out["blocks"][0]["blockPeriods"]) == [1, 2]


def test_unmapped_supplier_periode_wird_festtext(vorschlag_env, capsys):
    """Fach ohne Repo-Mapping, aber Supplierung -> Festtext 'Supplierung'."""
    state, args = vorschlag_env
    state["client"] = _FakeClient({7: True})
    state["periods"] = [
        _raw_period(7, 77, "3ZZZZT", 777, "XX9", "Fremdfach",
                    "2026-09-09T09:55", lsid=555),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    blocks = out["blocks"]
    assert len(blocks) == 1 and not out["skipped"]
    assert blocks[0]["source"] == "supplier"
    assert blocks[0]["proposedText"] == client_mod.SUPPLIER_TEXT


def test_unmapped_kein_supplier_bleibt_skipped(vorschlag_env, capsys):
    state, args = vorschlag_env
    state["client"] = _FakeClient({})  # keine Supplierung
    state["periods"] = [
        _raw_period(8, 88, "3ZZZZT", 777, "XX9", "Fremdfach",
                    "2026-09-09T09:55", lsid=556),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    assert not out["blocks"]
    assert len(out["skipped"]) == 1
    assert "SUBJECT_REPO_MAP" in out["skipped"][0]["warning"]


def test_gitblock_ohne_commits_und_nicht_supplier_dummy(
        vorschlag_env, capsys):
    state, args = vorschlag_env
    state["client"] = _FakeClient({})
    state["periods"] = [
        _raw_period(9, 99, "3AAIFI", 101, "WMC_1", "Medieninformatik",
                    "2026-09-16T08:00", lsid=901),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    assert out["blocks"][0]["source"] == "dummy"


def test_supplier_check_fehler_blockt_nicht(vorschlag_env, capsys):
    """get_day_entries wirft -> Warnung, Periode bleibt skipped."""
    state, args = vorschlag_env

    class _Boom(_FakeClient):
        def get_day_entries(self, *a, **kw):
            raise RuntimeError("netz weg")

    state["client"] = _Boom({})
    state["periods"] = [
        _raw_period(10, 10, "3ZZZZT", 777, "XX9", "Fremdfach",
                    "2026-09-09T09:55", lsid=557),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    assert len(out["skipped"]) == 1
    assert "Stundenplan-Check" in out["skipped"][0]["warning"]


def test_festtextfach_bleibt_fixed(vorschlag_env, capsys):
    state, args = vorschlag_env
    state["client"] = _FakeClient({})
    state["periods"] = [
        _raw_period(11, 111, "SB", 1, "SS", "Sprechstunde",
                    "2026-09-09T12:35", lsid=560),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    assert out["blocks"][0]["source"] == "fixed"
    assert out["blocks"][0]["proposedText"] == "Sprechstunde"


def test_lehrstoff_ist_grossgeschrieben_und_at_terminologie():
    assert client_mod.SUPPLIER_TEXT == "Supplierung"


def test_supplier_hat_vorrang_vor_git(vorschlag_env, capsys):
    """Supplierung schlägt Git: fremder Klassenstoff (1AHWII/INFIx) darf
    nicht als eigener Lehrstoff vorgeschlagen werden."""
    state, args = vorschlag_env
    state["client"] = _FakeClient({20: True})
    state["commits"] = {
        ("1AHWII", "2026-11-17"): [
            _Fixed("GRG-INFI-T", "c" * 40, "2026-11-01",
                   "2ahwii archived", ["2ahwii/README.md"]),
        ],
    }
    state["periods"] = [
        _raw_period(20, 200, "1AHWII", 1062, "INFIx",
                    "Informatik und Informationssysteme X-Gruppe",
                    "2026-11-17T09:55", lsid=214627),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    assert len(out["blocks"]) == 1
    block = out["blocks"][0]
    assert block["source"] == "supplier"
    assert block["proposedText"] == client_mod.SUPPLIER_TEXT
    assert block["commits"] == []


def test_event_block_wird_eventtext(vorschlag_env, capsys):
    """Lehrausgang (EVENT, Fach None) -> Label aus dem Stundenplan."""
    state, args = vorschlag_env
    state["client"] = _FakeClient({}, events_by_period={30: "Lehrausgang"})
    state["periods"] = [
        _raw_period(30, None, "3AHWII", 1074, None, None,
                    "2026-11-24T09:55", lsid=224075),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    assert not out["skipped"]
    block = out["blocks"][0]
    assert block["source"] == "event"
    assert block["proposedText"] == "Lehrausgang"


def test_entry_event_text_nur_events():
    assert client_mod.entry_event_text(None) is None
    assert client_mod.entry_event_text(
        {"type": "NORMAL_TEACHING_PERIOD"}) is None
    assert client_mod.entry_event_text(
        {"type": "EVENT", "lessonInfo": "Projekttag"}) == "Projekttag"
    assert client_mod.entry_event_text(
        {"type": "EVENT", "position2": [
            {"current": {"type": "INFO", "longName": "Lehrausgang"}}]}) \
        == "Lehrausgang"
    assert client_mod.entry_event_text({"type": "EVENT"}) == "Veranstaltung"


# ----- candidates-Struktur + Relevanz-Filter (Issue #31) -------------------

def test_gitblock_hat_candidates_struktur(vorschlag_env, capsys):
    """Git-Block: candidates enthält den Git-Kandidaten; proposedText
    und source entsprechen dem besten Kandidaten."""
    state, args = vorschlag_env
    state["client"] = _FakeClient({})
    state["commits"] = {
        ("3AAIFI", "2026-09-08"): [_Fixed("GRG-WMC", "a" * 40,
                                          "2026-09-08", "thema tag1",
                                          ["a.md"])],
    }
    state["periods"] = [
        _raw_period(1, 11, "3AAIFI", 101, "WMC_1", "Medieninformatik",
                    "2026-09-08T08:00", lsid=900),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    block = out["blocks"][0]
    assert block["source"] == "git"
    assert [c["source"] for c in block["candidates"]] == ["git"]
    assert block["candidates"][0]["text"] == "thema tag1"
    assert "evidence" in block["candidates"][0]
    assert block["proposedText"] == block["candidates"][0]["text"]


def test_repo_kandidaten_stehen_vor_git(vorschlag_env, capsys):
    """README-/Ordner-Kandidaten schlagen den Git-Kandidaten."""
    state, args = vorschlag_env
    state["client"] = _FakeClient({})
    state["repo_candidates"] = [
        {"source": "readme", "text": "Border-Box Übung",
         "evidence": "GRG-WMC/3aaif/README.md:12"},
        {"source": "ordner", "text": "border_box",
         "evidence": "GRG-WMC/3aaif/2026-10-13_border_box/"},
    ]
    state["commits"] = {
        ("3AAIFI", "2026-10-13"): [_Fixed("GRG-WMC", "b" * 40,
                                          "2026-10-13", "css commit",
                                          ["3aaif/x.md"])],
    }
    state["periods"] = [
        _raw_period(3, 33, "3AAIFI", 101, "WMC_1", "Medieninformatik",
                    "2026-10-13T08:00", lsid=902),
    ]
    rc, out = _run(state, args, capsys)
    block = out["blocks"][0]
    assert [c["source"] for c in block["candidates"]] == \
        ["readme", "ordner", "git"]
    assert block["source"] == "readme"
    assert block["proposedText"] == "Border-Box Übung"
    # Commits bleiben (Skill liest Diffs), sind aber nicht proposedText
    assert block["commits"][0]["message"] == "css commit"


def test_grading_commit_fliegt_raus_unterricht_bleibt(
        vorschlag_env, capsys):
    """Relevanz-Filter: Grading-Commit raus, Unterrichts-Commit bleibt."""
    state, args = vorschlag_env
    state["client"] = _FakeClient({})
    state["commits"] = {
        ("3AAIFI", "2026-11-17"): [
            _Fixed("GRG-WMC", "c" * 40, "2026-11-16", "grading erledigt",
                   ["3aaif/grading.md"]),
            _Fixed("GRG-WMC", "d" * 40, "2026-11-16", "km4 folien",
                   ["3aaif/unterricht/KM4-01/klein.md"]),
        ],
    }
    state["periods"] = [
        _raw_period(4, 44, "3AAIFI", 101, "WMC_1", "Medieninformatik",
                    "2026-11-17T08:00", lsid=903),
    ]
    rc, out = _run(state, args, capsys)
    block = out["blocks"][0]
    assert block["proposedText"] == "km4 folien"
    git_cand = [c for c in block["candidates"]
                if c["source"] == "git"][0]
    assert "1 irrelevante ausgeschlossen" in git_cand["evidence"]
    rel_flags = {cd["message"]: cd["relevant"] for cd in block["commits"]}
    assert rel_flags == {"grading erledigt": False, "km4 folien": True}


def test_alle_commits_deaktiviert_filter(vorschlag_env, capsys):
    """--alle-commits: Grading-Commit erscheint wieder im Vorschlag."""
    state, args = vorschlag_env
    args.alle_commits = True
    state["client"] = _FakeClient({})
    state["commits"] = {
        ("3AAIFI", "2026-11-17"): [
            _Fixed("GRG-WMC", "c" * 40, "2026-11-16", "grading erledigt",
                   ["3aaif/grading.md"]),
            _Fixed("GRG-WMC", "d" * 40, "2026-11-16", "km4 folien",
                   ["3aaif/unterricht/KM4-01/klein.md"]),
        ],
    }
    state["periods"] = [
        _raw_period(5, 55, "3AAIFI", 101, "WMC_1", "Medieninformatik",
                    "2026-11-17T08:00", lsid=904),
    ]
    rc, out = _run(state, args, capsys)
    block = out["blocks"][0]
    assert block["proposedText"] == "grading erledigt; km4 folien"
    git_cand = [c for c in block["candidates"]
                if c["source"] == "git"][0]
    assert "--alle-commits" in git_cand["evidence"]


def test_alle_irrelevant_warnung_und_dummy(vorschlag_env, capsys):
    """Nur irrelevante Commits: kein Git-Kandidat, Warning + dummy."""
    state, args = vorschlag_env
    state["client"] = _FakeClient({})
    state["commits"] = {
        ("3AAIFI", "2026-11-17"): [
            _Fixed("GRG-WMC-T", "e" * 40, "2026-11-16", "noten tsv fix",
                   ["noten.tsv"]),
        ],
    }
    state["periods"] = [
        _raw_period(6, 66, "3AAIFI", 101, "WMC_1", "Medieninformatik",
                    "2026-11-17T08:00", lsid=905),
    ]
    rc, out = _run(state, args, capsys)
    block = out["blocks"][0]
    assert block["source"] == "dummy"
    assert "irrelevante" in block.get("warning", "")
    assert block["candidates"] == []


def test_untis_marker_wird_schwaechster_kandidat(vorschlag_env, capsys):
    """Kein Repo-Befund, aber lessonInfo im Perioden-Payload -> Kandidat
    'untis' statt dummy."""
    state, args = vorschlag_env
    state["client"] = _FakeClient({})
    state["periods"] = [
        _raw_period(7, 77, "3BAIFI", 102, "POS1", "POS Grundlagen",
                    "2026-11-13T08:00", lsid=906, lesson_info="Graphentheorie"),
    ]
    rc, out = _run(state, args, capsys)
    block = out["blocks"][0]
    assert block["source"] == "untis"
    assert block["proposedText"] == "Graphentheorie"
    assert block["candidates"][0]["source"] == "untis"


def test_untis_marker_null_bleibt_dummy(vorschlag_env, capsys):
    """lessonInfo JSON-null (nicht fehlend) -> kein Crash, dummy bleibt."""
    state, args = vorschlag_env
    state["client"] = _FakeClient({})
    raw = _raw_period(8, 88, "3BAIFI", 102, "POS1", "POS Grundlagen",
                      "2026-11-13T08:00", lsid=907)
    raw["period"]["lessonInfo"] = None
    raw["period"]["lessonText"] = None
    state["periods"] = [raw]
    rc, out = _run(state, args, capsys)
    assert out["blocks"][0]["source"] == "dummy"


# ----- Parallelklassen-Lockstep (WP4, Issue #34) -----------------------------

LOCKSTEP_POS = {
    "gruppen": [{
        "name": "POS-Theorie",
        "fach": "POS",
        "klassen": ["3BAIF", "3CAIF"],
        "offsetTage": {"3BAIF": 0, "3CAIF": 0},
    }],
}


def _lockstep_datei(tmp_path, data=LOCKSTEP_POS):
    p = tmp_path / "parallelklassen.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(p)


def test_parallel_kandidat_fuellt_dummy_block(vorschlag_env, capsys,
                                              tmp_path):
    """3BAIF/POS1 am 13.11. ohne eigenen Befund -> Parallel-Kandidat aus
    3CAIF am 11.11. (Toleranz ±2 Tage) statt dummy."""
    state, args = vorschlag_env
    args.parallel_tabelle = _lockstep_datei(tmp_path)
    state["client"] = _FakeClient({})
    state["commits"] = {
        ("3CAIF", "2026-11-11"): [
            _Fixed("GRG-POSTHEORIE", "a" * 40, "2026-11-11",
                   "bipartite graphen", ["3caif/km4.md"]),
        ],
    }
    state["periods"] = [
        _raw_period(1, 11, "3BAIF", 201, "POS1", "POS Theorie",
                    "2026-11-13T08:00", lsid=910),
        _raw_period(2, 12, "3CAIF", 202, "POS1", "POS Theorie",
                    "2026-11-11T08:00", lsid=911),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    blocks = {b["class"]: b for b in out["blocks"]}
    b3baif = blocks["3BAIF"]
    assert b3baif["source"] == "parallel"
    assert b3baif["proposedText"] == "bipartite graphen"
    cand = b3baif["candidates"][0]
    assert cand["source"] == "parallel"
    assert cand["evidence"].startswith("Quelle: 3CAIF 11.11., git:")


def test_parallel_kandidat_vor_git(vorschlag_env, capsys, tmp_path):
    """Parallel-Kandidat schlägt den Git-Kandidaten (fremde Klasse,
    ausgerichteter Termin) — bleibt aber eigener Kandidat je Block."""
    state, args = vorschlag_env
    args.parallel_tabelle = _lockstep_datei(tmp_path)
    state["client"] = _FakeClient({})
    state["commits"] = {
        ("3BAIF", "2026-11-13"): [
            _Fixed("GRG-POSTHEORIE", "b" * 40, "2026-11-08",
                   "altes thema", ["3baif/km3.md"]),
        ],
        ("3CAIF", "2026-11-11"): [
            _Fixed("GRG-POSTHEORIE", "a" * 40, "2026-11-11",
                   "bipartite graphen", ["3caif/km4.md"]),
        ],
    }
    state["periods"] = [
        _raw_period(1, 11, "3BAIF", 201, "POS1", "POS Theorie",
                    "2026-11-13T08:00", lsid=910),
        _raw_period(2, 12, "3CAIF", 202, "POS1", "POS Theorie",
                    "2026-11-11T08:00", lsid=911),
    ]
    rc, out = _run(state, args, capsys)
    block = [b for b in out["blocks"] if b["class"] == "3BAIF"][0]
    assert [c["source"] for c in block["candidates"]] == \
        ["parallel", "git"]
    assert block["source"] == "parallel"
    assert block["proposedText"] == "bipartite graphen"
    # Der Git-Kandidat bleibt als eigener Befund erhalten
    assert block["candidates"][1]["text"] == "altes thema"


def test_repo_datumskandidaten_blockieren_parallel(vorschlag_env, capsys,
                                                   tmp_path):
    """Eigene Datums-Quellen (readme) verdrängen die Parallelklasse —
    kein zusätzlicher Parallel-Kandidat."""
    state, args = vorschlag_env
    args.parallel_tabelle = _lockstep_datei(tmp_path)
    state["client"] = _FakeClient({})
    state["repo_candidates"] = [
        {"source": "readme", "text": "Border-Box Übung",
         "evidence": "GRG-POSTHEORIE/3baif/README.md:12"},
    ]
    state["commits"] = {
        ("3CAIF", "2026-11-11"): [
            _Fixed("GRG-POSTHEORIE", "a" * 40, "2026-11-11",
                   "bipartite graphen", ["3caif/km4.md"]),
        ],
    }
    state["periods"] = [
        _raw_period(1, 11, "3BAIF", 201, "POS1", "POS Theorie",
                    "2026-11-13T08:00", lsid=910),
        _raw_period(2, 12, "3CAIF", 202, "POS1", "POS Theorie",
                    "2026-11-11T08:00", lsid=911),
    ]
    rc, out = _run(state, args, capsys)
    block = [b for b in out["blocks"] if b["class"] == "3BAIF"][0]
    assert [c["source"] for c in block["candidates"]] == ["readme"]
    assert block["proposedText"] == "Border-Box Übung"


def test_ohne_tabelle_kein_parallel_verhalten(vorschlag_env, capsys,
                                              tmp_path):
    """Regression: leere Tabelle -> 3BAIF bleibt dummy wie nach #33."""
    state, args = vorschlag_env
    args.parallel_tabelle = _lockstep_datei(tmp_path, {"gruppen": []})
    state["client"] = _FakeClient({})
    state["periods"] = [
        _raw_period(1, 11, "3BAIF", 201, "POS1", "POS Theorie",
                    "2026-11-13T08:00", lsid=910),
    ]
    rc, out = _run(state, args, capsys)
    assert out["blocks"][0]["source"] == "dummy"
    assert out["blocks"][0]["candidates"] == []


def test_kein_gruppen_match_bleibt_dummy(vorschlag_env, capsys, tmp_path):
    """Regression: Klassen außerhalb jeder Gruppe bleiben unverändert."""
    state, args = vorschlag_env
    args.parallel_tabelle = _lockstep_datei(tmp_path)
    state["client"] = _FakeClient({})
    state["periods"] = [
        _raw_period(1, 11, "3ZZZZT", 201, "POS1", "POS Theorie",
                    "2026-11-13T08:00", lsid=910),
    ]
    rc, out = _run(state, args, capsys)
    assert out["blocks"][0]["source"] == "dummy"


def test_ungueltige_parallel_tabelle_ist_usage_fehler(vorschlag_env,
                                                     capsys, tmp_path):
    state, args = vorschlag_env
    args.parallel_tabelle = str(tmp_path / "fehlt.json")
    state["client"] = _FakeClient({})
    state["periods"] = []
    with pytest.raises(UsageError) as excinfo:
        cli_offen.cmd_offen_vorschlag(args)
    assert "Parallelklassen-Tabelle" in str(excinfo.value)
