"""WP3 (#32): block.kind-Stundenplan-Signale je Vorschlags-Block.

kind = regular|exam|additional|event|supplier — aus dem Typ des
Klassen-Stundenplan-Blocks (EXAM, ADDITIONAL_PERIOD, EVENT) bzw. der
Supplier-Erkennung. Fake-Payloads, kein Netz, nur fiktive Daten.
"""

import argparse
import json

import pytest

from webuntis_cli import cli_offen
from webuntis_cli import client as client_mod
from webuntis_cli import gitlog
from webuntis_cli import quellen


# ----- entry_kind (reine Funktion) ---------------------------------------

def test_entry_kind_signale():
    assert client_mod.entry_kind({"type": "EXAM"}) == "exam"
    assert client_mod.entry_kind({"type": "exam"}) == "exam"
    assert client_mod.entry_kind(
        {"type": "ADDITIONAL_PERIOD"}) == "additional"
    assert client_mod.entry_kind(
        {"type": "NORMAL_TEACHING_PERIOD"}) is None
    assert client_mod.entry_kind({"type": "EVENT"}) is None
    assert client_mod.entry_kind(None) is None
    assert client_mod.entry_kind({}) is None
    # Feld null statt fehlend (PITFALLS)
    assert client_mod.entry_kind({"type": None}) is None


def test_exam_text_prefix_deterministisch():
    assert client_mod.EXAM_TEXT_PREFIX == "PLF/Test"


# ----- cmd_offen_vorschlag: kind je Block (Fakes, kein Netz) --------------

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


class _KindFake:
    """Stundenplan-Fake: je Periode ein Grid-Block mit konfigurierbarem
    Typ bzw. TEACHER-Status (Supplier)."""

    def __init__(self, type_by_period=None, supplier_by_period=None,
                 events_by_period=None):
        self._types = type_by_period or {}
        self._sup = supplier_by_period or {}
        self._ev = events_by_period or {}

    def get_day_entries(self, class_id, day, school_year_id=None):
        out = []
        for pid, etype in self._types.items():
            out.append({"ids": [pid], "type": etype})
        for pid in self._sup:
            out.append({
                "ids": [pid],
                "type": "NORMAL_TEACHING_PERIOD",
                "position1": [{
                    "current": {"type": "TEACHER", "status": "ADDED",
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
def kind_env(monkeypatch):
    """Patcht _fetch_open_periods + gitlog/quellen; liefert (state, args)."""
    state = {}

    def fetch(args):
        return (state["client"], 24, state["periods"])

    monkeypatch.setattr(cli_offen, "_fetch_open_periods", fetch)

    def commits_for(cls, when, repo_filter=None, **kw):
        key = (cls, when.isoformat())
        return state.get("commits", {}).get(key, [])

    monkeypatch.setattr(gitlog, "get_commits_for_class", commits_for)
    monkeypatch.setattr(gitlog, "get_commit_diff_by_name",
                        lambda repo, hash_, **kw: "")
    monkeypatch.setattr(quellen, "collect_repo_candidates",
                        lambda cls, when, repos, **kw: [])

    args = argparse.Namespace(start=None, end=None, school_year_id=None,
                              json=True, alle_commits=False)
    return state, args


def _run(state, args, capsys):
    rc = cli_offen.cmd_offen_vorschlag(args)
    out = capsys.readouterr().out
    return rc, json.loads(out)


def test_regulaerer_block_hat_kind_regular(kind_env, capsys):
    state, args = kind_env
    state["client"] = _KindFake(type_by_period={1: "NORMAL_TEACHING_PERIOD"})
    state["periods"] = [
        _raw_period(1, 11, "3XXXT", 101, "XX9", "Fremdfach",
                    "2026-11-18T08:00", lsid=900),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    # unmapped + keine Signale -> skipped, aber kind gesetzt
    assert out["skipped"][0]["kind"] == "regular"


def test_exam_block_hat_exam_kandidat(kind_env, capsys):
    """Typ EXAM -> kind exam + Kandidat 'PLF/Test <Fach>' (Vorschlag)."""
    state, args = kind_env
    state["client"] = _KindFake(type_by_period={2: "EXAM"})
    state["periods"] = [
        _raw_period(2, 22, "3XXXT", 101, "XX9", "Fremdfach",
                    "2026-11-11T08:00", lsid=901),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    # Exam-Kandidat hebt den Block aus skipped heraus
    assert not out["skipped"]
    block = out["blocks"][0]
    assert block["kind"] == "exam"
    assert block["candidates"][0]["source"] == "exam"
    assert block["candidates"][0]["text"] == "PLF/Test XX9"
    assert "EXAM" in block["candidates"][0]["evidence"]
    assert block["proposedText"] == "PLF/Test XX9"
    assert block["source"] == "exam"


def test_exam_kandidat_steht_vor_git(kind_env, capsys):
    """Auch mit Git-Befund bleibt der Exam-Kandidat bester Kandidat."""
    from collections import namedtuple
    _Fixed = namedtuple("_Fixed", "repo hash date message files")
    state, args = kind_env
    state["client"] = _KindFake(type_by_period={2: "EXAM"})
    state["periods"] = [
        _raw_period(2, 22, "3XXXT", 101, "WMC_1", "Medieninformatik",
                    "2026-11-11T08:00", lsid=901),
    ]
    state["commits"] = {
        ("3XXXT", "2026-11-11"): [
            _Fixed("GRG-WMC", "a" * 40, "2026-11-10", "km4 folien",
                   ["3xxxt/unterricht/km4.md"]),
        ],
    }
    rc, out = _run(state, args, capsys)
    block = out["blocks"][0]
    assert block["kind"] == "exam"
    assert block["candidates"][0]["source"] == "exam"
    assert block["proposedText"] == "PLF/Test WMC_1"
    assert [c["source"] for c in block["candidates"]] == ["exam", "git"]


def test_additional_block_mit_modulmarker(kind_env, capsys):
    """ADDITIONAL_PERIOD -> kind additional; Modulmarker ('Theorie')
    bleibt der (schwächste) Textkandidat."""
    state, args = kind_env
    state["client"] = _KindFake(
        type_by_period={3: "ADDITIONAL_PERIOD"})
    state["periods"] = [
        _raw_period(3, 33, "3XXXT", 101, "XX9", "Fremdfach",
                    "2026-11-18T08:00", lsid=902, lesson_info="Theorie"),
    ]
    rc, out = _run(state, args, capsys)
    assert rc == 0
    block = out["blocks"][0]
    assert block["kind"] == "additional"
    assert [c["source"] for c in block["candidates"]] == ["untis"]
    assert block["proposedText"] == "Theorie"


def test_additional_block_ohne_marker_dummy(kind_env, capsys):
    state, args = kind_env
    state["client"] = _KindFake(
        type_by_period={3: "ADDITIONAL_PERIOD"})
    state["periods"] = [
        _raw_period(3, 33, "3XXXT", 101, "WMC_1", "Medieninformatik",
                    "2026-11-18T08:00", lsid=902),
    ]
    rc, out = _run(state, args, capsys)
    block = out["blocks"][0]
    assert block["kind"] == "additional"
    assert block["source"] == "dummy"


def test_event_block_behaelt_kind_event(kind_env, capsys):
    state, args = kind_env
    state["client"] = _KindFake(events_by_period={4: "Lehrausgang"})
    state["periods"] = [
        _raw_period(4, None, "3XXXT", 101, None, None,
                    "2026-11-18T09:55", lsid=903),
    ]
    rc, out = _run(state, args, capsys)
    block = out["blocks"][0]
    assert block["kind"] == "event"
    assert block["source"] == "event"
    assert block["proposedText"] == "Lehrausgang"


def test_supplier_block_behaelt_kind_supplier(kind_env, capsys):
    state, args = kind_env
    state["client"] = _KindFake(supplier_by_period={5})
    state["periods"] = [
        _raw_period(5, 55, "3XXXT", 101, "XX9", "Fremdfach",
                    "2026-11-18T08:00", lsid=904),
    ]
    rc, out = _run(state, args, capsys)
    block = out["blocks"][0]
    assert block["kind"] == "supplier"
    assert block["source"] == "supplier"
    assert block["proposedText"] == client_mod.SUPPLIER_TEXT


def test_stundenplan_fehler_bleibt_regular(kind_env, capsys):
    """get_day_entries wirft -> kind regular (konservativ), Warnung."""
    state, args = kind_env

    class _Boom(_KindFake):
        def get_day_entries(self, *a, **kw):
            raise RuntimeError("netz weg")

    state["client"] = _Boom()
    state["periods"] = [
        _raw_period(6, 66, "3XXXT", 101, "XX9", "Fremdfach",
                    "2026-11-18T08:00", lsid=905),
    ]
    rc, out = _run(state, args, capsys)
    assert out["skipped"][0]["kind"] == "regular"
    assert "Stundenplan-Check" in out["skipped"][0]["warning"]
