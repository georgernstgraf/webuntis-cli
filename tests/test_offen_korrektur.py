"""WP5 (#33): Bestätigungs-Workflow und Einzelkorrektur.

offen vorschlag --tabelle/--edit, offen eintragen --nur/--ersetzen.
No network, fictitious data only (anonymized — no real ids/names).
"""

import argparse
import json
import sys
from collections import namedtuple
from io import StringIO

import pytest

from webuntis_cli import cli
from webuntis_cli import cli_offen
from webuntis_cli import gitlog
from webuntis_cli import quellen
from webuntis_cli.errors import UsageError


# ----- Gemeinsame Fakes ----------------------------------------------------

_Fixed = namedtuple("_Fixed", "repo hash date message files")


def _raw_period(pid, topic_id, cls, cls_id, subj, subj_long, dt_start, lsid):
    return {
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


class _FakeClient:
    """Stundenplan-Fake: je Periode optional ein EVENT-Block."""

    def __init__(self, events_by_period=None):
        self._ev = events_by_period or {}

    def get_day_entries(self, class_id, day, school_year_id=None):
        return [{
            "ids": [pid],
            "type": "EVENT",
            "position2": [{"current": {"type": "INFO", "longName": label}}],
        } for pid, label in self._ev.items()]


@pytest.fixture
def env(monkeypatch):
    state = {"client": _FakeClient(), "periods": []}

    def fetch(args):
        return (state["client"], 24, state["periods"])

    monkeypatch.setattr(cli_offen, "_fetch_open_periods", fetch)
    monkeypatch.setattr(
        gitlog, "get_commits_for_class",
        lambda cls, when, repo_filter=None, **kw:
        state.get("commits", {}).get((cls, when.isoformat()), []))
    monkeypatch.setattr(gitlog, "get_commit_diff_by_name",
                        lambda *a, **kw: "")
    monkeypatch.setattr(quellen, "collect_repo_candidates",
                        lambda *a, **kw: state.get("repo_candidates", []))
    return state


def _vargs(**kw):
    base = dict(start=None, end=None, school_year_id=None, json=False,
                seit=None, neu=False, alle_commits=False, tabelle=False,
                edit=False, ausgabe=None, _parser=None)
    base.update(kw)
    return argparse.Namespace(**base)


def _eintragen_args(tmp_path, items, **kw):
    f = tmp_path / "batch.json"
    f.write_text(json.dumps(items), encoding="utf-8")
    base = dict(datei=str(f), pause=0.0, testlauf=True, school_year_id=None,
                start=None, end=None, force=False, nur=None, _parser=None)
    base.update(kw)
    return argparse.Namespace(**base)


# ----- --tabelle ------------------------------------------------------------

def test_tabelle_ist_markdown_ohne_json(env, capsys):
    env["periods"] = [
        _raw_period(1, 11, "3AAIFI", 101, "WMC_1", "Medieninformatik",
                    "2026-09-08T08:00", 900),
    ]
    rc = cli_offen.cmd_offen_vorschlag(_vargs(tabelle=True))
    out = capsys.readouterr().out
    assert rc == 0
    lines = out.strip().splitlines()
    assert lines[0] == ("| periodId | Datum | Klasse | Fach | Art "
                        "| Quelle | Vorschlag |")
    assert lines[1] == "|---|---|---|---|---|---|---|"
    # deterministisch: block-Daten in fester Spaltenreihenfolge
    assert lines[2].startswith("| 1 | 2026-09-08 | 3AAIFI | WMC_1 "
                               "| regular | dummy | ")
    assert "{" not in out  # kein JSON-Mix auf stdout


def test_tabelle_null_fach_als_gedankenstrich(env, capsys):
    """EVENT-Block ohne Fach: Textausgabe „—“, kein None/leer."""
    env["client"] = _FakeClient({1: "Lehrausgang"})
    env["periods"] = [
        _raw_period(1, None, "3AHWII", 1074, None, None,
                    "2026-11-24T09:55", 224075),
    ]
    rc = cli_offen.cmd_offen_vorschlag(_vargs(tabelle=True))
    out = capsys.readouterr().out
    assert rc == 0
    assert "| 3AHWII | — | event | event | Lehrausgang |" in out
    assert "None" not in out


def test_tabelle_kuerzt_langen_vorschlag(env, capsys):
    env["periods"] = [
        _raw_period(1, 11, "3AAIFI", 101, "WMC_1", "Medieninformatik",
                    "2026-09-08T08:00", 900),
    ]
    env["repo_candidates"] = [
        {"source": "readme", "text": "x" * 100, "evidence": "e"},
    ]
    rc = cli_offen.cmd_offen_vorschlag(_vargs(tabelle=True))
    out = capsys.readouterr().out
    row = out.strip().splitlines()[2]
    vorschlag = row.rsplit("|", 2)[-2].strip()
    assert vorschlag.endswith("…") and len(vorschlag) == 60


# ----- --edit ----------------------------------------------------------------

def test_edit_schreibt_batch(env, tmp_path, monkeypatch, capsys):
    env["client"] = _FakeClient({1: "Lehrausgang", 2: "Projekttag"})
    env["periods"] = [
        _raw_period(1, None, "3AHWII", 1074, None, None,
                    "2026-11-24T08:00", 224075),
        _raw_period(2, None, "3AHWII", 1074, None, None,
                    "2026-11-25T08:00", 224076),
        # unmapped, kein EVENT -> skipped (kann interaktiv ergänzt werden)
        _raw_period(3, 33, "3ZZZZT", 777, "XX9", "Fremdfach",
                    "2026-11-26T08:00", 556),
    ]
    ausgabe = tmp_path / "batch.json"
    monkeypatch.setattr(cli_offen, "_is_interactive", lambda: True)
    answers = iter(["", "eigener text", "manuell"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    rc = cli_offen.cmd_offen_vorschlag(
        _vargs(edit=True, ausgabe=str(ausgabe)))
    assert rc == 0
    batch = json.loads(ausgabe.read_text(encoding="utf-8"))
    assert [b["text"] for b in batch] == \
        ["Lehrausgang", "eigener text", "manuell"]
    assert batch[0]["periodId"] == 1
    assert batch[0]["blockPeriods"] == [1]
    assert batch[0]["date"] == "2026-11-24"
    assert batch[2]["periodId"] == 3  # skipped-Block per Text ergänzt


def test_edit_leere_antwort_ohne_vorschlag_springt(env, tmp_path,
                                                   monkeypatch, capsys):
    """[Enter] auf einem Block ohne Vorschlag überspringt (bestätigt
    keinen leeren Text)."""
    # unmapped, kein EVENT -> skipped, proposedText None
    env["periods"] = [
        _raw_period(1, 11, "3ZZZZT", 777, "XX9", "Fremdfach",
                    "2026-09-08T08:00", 900),
    ]
    ausgabe = tmp_path / "batch.json"
    monkeypatch.setattr(cli_offen, "_is_interactive", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")
    rc = cli_offen.cmd_offen_vorschlag(
        _vargs(edit=True, ausgabe=str(ausgabe)))
    assert rc == 0
    assert json.loads(ausgabe.read_text(encoding="utf-8")) == []


def test_edit_ohne_tty_bricht_ab(env, tmp_path, monkeypatch):
    """Non-interactive-Safety: kein TTY -> Usage-Fehler, keine Datei."""
    monkeypatch.setattr(cli_offen, "_is_interactive", lambda: False)
    ausgabe = tmp_path / "batch.json"
    with pytest.raises(UsageError, match="kein TTY"):
        cli_offen.cmd_offen_vorschlag(
            _vargs(edit=True, ausgabe=str(ausgabe)))
    assert not ausgabe.exists()


def test_edit_ohne_ausgabe_ist_usage_fehler(env):
    with pytest.raises(UsageError, match="--ausgabe"):
        cli_offen.cmd_offen_vorschlag(_vargs(edit=True))


def test_ausgabe_ohne_edit_ist_usage_fehler(env):
    with pytest.raises(UsageError, match="nur mit --edit"):
        cli_offen.cmd_offen_vorschlag(_vargs(ausgabe="x.json"))


def test_tabelle_und_edit_exklusiv(env):
    with pytest.raises(UsageError, match="schließen sich aus"):
        cli_offen.cmd_offen_vorschlag(
            _vargs(tabelle=True, edit=True, ausgabe="x.json"))


# ----- --nur / --ersetzen ----------------------------------------------------

_ITEMS = [{"periodId": 1, "topicId": 11, "text": "a"},
          {"periodId": 2, "topicId": 12, "text": "b"},
          {"periodId": 3, "topicId": 13, "text": "c"}]


def test_nur_filtert_testlauf(tmp_path, monkeypatch, capsys):
    def _boom(args):
        raise AssertionError("client must not be created in testlauf")
    monkeypatch.setattr(cli_offen, "_make_client", _boom)
    rc = cli_offen.cmd_offen_eintragen(
        _eintragen_args(tmp_path, _ITEMS, nur=["2"]))
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out == [{"periodId": 2, "topicId": 12, "text": "b"}]


def test_nur_komma_liste(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli_offen, "_make_client",
                        lambda a: (_ for _ in ()).throw(AssertionError()))
    rc = cli_offen.cmd_offen_eintragen(
        _eintragen_args(tmp_path, _ITEMS, nur=["1,3"]))
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert [it["periodId"] for it in out] == [1, 3]


def test_nur_unbekannte_periodid_ist_usage_fehler(tmp_path, capsys):
    with pytest.raises(UsageError, match="99"):
        cli_offen.cmd_offen_eintragen(
            _eintragen_args(tmp_path, _ITEMS, nur=["99"]))


def test_nur_ungueltiger_wert_ist_usage_fehler(tmp_path, capsys):
    with pytest.raises(UsageError, match="periodId"):
        cli_offen.cmd_offen_eintragen(
            _eintragen_args(tmp_path, _ITEMS, nur=["x"]))


class _StoreClient:
    """Fake-Server: Text-Store je Periode, GET/SET wie lesson-topic."""

    def __init__(self, store):
        self.store = dict(store)
        self.sets = []

    def resolve_schoolyear_id(self, override=None):
        return 24

    def get_lesson_topic(self, period_id, nearby=-5, school_year_id=None):
        text = self.store.get(period_id, "")
        topic = ({"id": 222, "periodId": period_id, "text": text}
                 if text else None)
        return {"periodTopics": [{"period": {"id": period_id},
                                  "topic": topic}]}

    def set_lesson_topic(self, period_id, topic_id, text,
                         school_year_id=None):
        self.sets.append((period_id, text))
        self.store[period_id] = text
        return {"topics": [{"id": topic_id, "periodId": period_id,
                            "text": text}]}


def test_dod_ein_befehl_korrigiert_nur_einen_eintrag(tmp_path, monkeypatch):
    """DoD (#33): Ein falscher Text ist mit genau einem Befehl korrigiert,
    ohne die übrigen Einträge anzufassen."""
    fake = _StoreClient({1: "falsch", 2: "b", 3: "c"})
    monkeypatch.setattr(cli_offen, "_make_client", lambda args: fake)
    args = _eintragen_args(tmp_path, _ITEMS, testlauf=False,
                           nur=["1"], force=True)
    rc = cli_offen.cmd_offen_eintragen(args)
    assert rc == 0
    assert fake.sets == [(1, "a")]  # nur Periode 1, nur dieser Text
    assert fake.store[2] == "b" and fake.store[3] == "c"
    assert fake.store[1] == "a"


def test_ersetzen_und_nur_wiring(monkeypatch, tmp_path):
    """Argparse-Wiring: `--ersetzen` ist ein Alias von --force; --nur
    ist wiederholbar (Komma-Liste erlaubt)."""
    seen = {}

    def fake_cmd(args):
        seen["force"] = args.force
        seen["nur"] = args.nur
        return 0

    batch = tmp_path / "b.json"
    batch.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(cli, "cmd_offen_eintragen", fake_cmd)
    monkeypatch.setattr(sys, "argv", [
        "wu", "offen", "eintragen", "--datei", str(batch),
        "--nur", "5", "--nur", "6,7", "--ersetzen"])
    assert cli.main() == 0
    assert seen == {"force": True, "nur": ["5", "6,7"]}


def test_edit_lesen_aus_stdin_statt_tty(monkeypatch):
    """_is_interactive liest sys.stdin.isatty (nicht builtins.input)."""
    monkeypatch.setattr(sys, "stdin", StringIO())
    assert cli_offen._is_interactive() is False
