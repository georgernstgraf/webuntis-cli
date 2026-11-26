"""WP7 (#33): Null-Robustheit und Arbeitsvorrat.

Null-feste Textanzeigen („—“) über alle offen-Befehle (JSON bleibt
null), --seit/--neu mit Watermark, offen abschliessen-Orchestrierung.
No network, fictitious data only (anonymized — no real ids/names).
"""

import argparse
import json

import pytest

from webuntis_cli import cli_common
from webuntis_cli import cli_offen
from webuntis_cli.errors import UsageError


# ----- _anzeige -------------------------------------------------------------

def test_anzeige_variants():
    assert cli_common._anzeige(None) == "—"
    assert cli_common._anzeige("") == "—"
    assert cli_common._anzeige("X") == "X"
    assert cli_common._anzeige(0) == "0"
    assert cli_common._anzeige(12345) == "12345"


# ----- Roh-Perioden (inkl. JSON-null-Fällen) ---------------------------------

def _raw_period(pid, dt_start, abs_check=False, cls="3AAIFI", subj="WMC_1",
                lsid=900):
    return {
        "topicId": None,
        "topicNeeded": True,
        "absCheckNeeded": abs_check,
        "period": {
            "id": pid,
            "lsId": lsid,
            "dtRange": {"start": dt_start, "end": dt_start[:11] + "10:00"},
            "classes": ([{"el": {"name": cls, "id": 101}}] if cls else None),
            "subject": ({"el": {"nameShort": subj, "name": subj}}
                        if subj else None),
        },
    }


def _null_period(pid, dt_start):
    """Fach/Klasse/dtRange JSON-null (PITFALLS: null, nicht fehlend)."""
    return {
        "topicId": None,
        "topicNeeded": True,
        "absCheckNeeded": False,
        "period": {"id": pid, "lsId": None, "dtRange": None,
                   "classes": None, "subject": None},
    }


# ----- null-feste Textausgaben ------------------------------------------------

def _offen_args(**kw):
    base = dict(start=None, end=None, school_year_id=None, json=False,
                seit=None, neu=False, testlauf=True, datei=None, pause=0.0,
                force=False, alle_commits=False, _parser=None)
    base.update(kw)
    return argparse.Namespace(**base)


def test_status_text_null_fest(monkeypatch, capsys):
    periods = [_null_period(1, "2026-11-24T08:00")]

    def fetch(args):
        return (None, 24, periods)

    monkeypatch.setattr(cli_offen, "_fetch_open_periods", fetch)
    rc = cli_offen.cmd_offen_status(_offen_args())
    out = capsys.readouterr().out
    assert rc == 0
    assert "—" in out
    assert "None" not in out


def test_status_json_behaelt_null(monkeypatch, capsys):
    periods = [_null_period(1, "2026-11-24T08:00")]

    def fetch(args):
        return (None, 24, periods)

    monkeypatch.setattr(cli_offen, "_fetch_open_periods", fetch)
    rc = cli_offen.cmd_offen_status(_offen_args(json=True))
    out = capsys.readouterr().out
    assert rc == 0
    data = json.loads(out)
    assert data[0]["subject"] is None and data[0]["class"] is None
    assert "—" not in out  # JSON bleibt strukturiert


def test_verifizieren_text_null_fest(monkeypatch, capsys):
    periods = [_null_period(1, "2026-11-24T08:00")]

    class _Client:
        def get_lesson_topic(self, pid, nearby=-5, school_year_id=None):
            return {"periodTopics": [None]}  # Element selbst JSON-null

    monkeypatch.setattr(cli_offen, "_fetch_open_periods",
                        lambda args: (_Client(), 24, periods))
    rc = cli_offen.cmd_offen_verifizieren(_offen_args())
    out = capsys.readouterr().out
    assert rc == 0
    assert "—" in out
    assert "None" not in out


def test_verifizieren_null_periodtopics_element(monkeypatch, capsys):
    """periodTopics=[null] zählt als leer (kein Crash, kein Text)."""
    periods = [_raw_period(1, "2026-11-24T08:00")]

    class _Client:
        def get_lesson_topic(self, pid, nearby=-5, school_year_id=None):
            return {"periodTopics": [None]}

    wirklich_leer, mit_text = cli_common._verifiziere_perioden(
        _Client(), 24, periods)
    assert len(wirklich_leer) == 1 and mit_text == []


def test_liste_text_null_fest(monkeypatch, capsys):
    class _Client:
        host = "https://x.example"

        def resolve_schoolyear_id(self, override=None):
            return 24

        def get_open_periods(self, start, end, school_year_id=None,
                             filter_="TOPIC_OR_ABSENCE_OPEN"):
            return {"periods": [_null_period(1, "2026-11-24T08:00")]}

    monkeypatch.setattr(cli_offen, "_make_client", lambda args: _Client())
    rc = cli_offen.cmd_offen_liste(
        _offen_args(start="2026-11-01", end="2026-11-30"))
    out = capsys.readouterr().out
    assert rc == 0
    assert "—" in out
    assert "None" not in out


def test_festtexte_text_null_fest(monkeypatch, capsys):
    """Festtext-Periode ohne Klasse/Fach-Objekte zeigt „—“."""
    periods = [_null_period(1, "2026-11-24T08:00")]

    def fetch(args):
        return (None, 24, periods)

    monkeypatch.setattr(cli_offen, "_fetch_open_periods", fetch)
    rc = cli_offen.cmd_offen_festtexte(_offen_args())
    out = capsys.readouterr().out
    assert rc == 0
    # kein Festtext-Fach dabei -> leere Ausgabe ohne Crash
    assert "(keine Festtext-Fächer" in out


# ----- --seit / --neu (Watermark) --------------------------------------------

class _OpenClient:
    def __init__(self, periods):
        self._p = periods

    def resolve_schoolyear_id(self, override=None):
        return 24

    def get_open_periods_meta(self, school_year_id=None):
        return {"schoolYear": {"start": "2026-09-07", "end": "2027-07-04"}}

    def get_open_periods(self, start, end, school_year_id=None,
                         filter_="TOPIC_OR_ABSENCE_OPEN"):
        return {"periods": list(self._p)}


def _vorrat_periods():
    return [_raw_period(1, "2026-11-24T08:00"),
            _raw_period(2, "2026-11-10T08:00")]


def test_seit_filtert_termin_datum(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_common, "_make_client",
                        lambda args: _OpenClient(_vorrat_periods()))
    args = argparse.Namespace(school_year_id=None, start=None, end=None,
                              seit="2026-11-20", neu=False)
    _, _, out = cli_common._fetch_open_periods(args)
    assert [p["period"]["id"] for p in out] == [1]


def test_neu_liest_und_setzt_watermark(tmp_path, monkeypatch, capsys):
    wm = tmp_path / "offen-seit.json"
    monkeypatch.setattr(cli_common, "_watermark_path", lambda: str(wm))
    monkeypatch.setattr(cli_common, "_make_client",
                        lambda args: _OpenClient(_vorrat_periods()))
    args = argparse.Namespace(school_year_id=None, start=None, end=None,
                              seit=None, neu=True)
    # erster Lauf: keine Watermark -> alles sichtbar, Watermark gesetzt
    _, _, out = cli_common._fetch_open_periods(args)
    assert [p["period"]["id"] for p in out] == [1, 2]
    data = json.loads(wm.read_text(encoding="utf-8"))
    assert data["lastRun"]
    # zweiter Lauf ab Watermark-Datum 2026-11-20: nur Termin ab da
    wm.write_text(json.dumps({"lastRun": "2026-11-20T08:00:00"}),
                  encoding="utf-8")
    _, _, out = cli_common._fetch_open_periods(args)
    assert [p["period"]["id"] for p in out] == [1]


def test_neu_ohne_watermark_filtert_nicht(tmp_path, monkeypatch, capsys):
    wm = tmp_path / "offen-seit.json"
    monkeypatch.setattr(cli_common, "_watermark_path", lambda: str(wm))
    monkeypatch.setattr(cli_common, "_make_client",
                        lambda args: _OpenClient(_vorrat_periods()))
    args = argparse.Namespace(school_year_id=None, start=None, end=None,
                              seit=None, neu=True)
    _, _, out = cli_common._fetch_open_periods(args)
    assert len(out) == 2
    assert "keine Watermark" in capsys.readouterr().err
    assert wm.exists()  # Wasserzeichen trotzdem gesetzt


def test_seit_und_neu_exklusiv(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_common, "_watermark_path",
                        lambda: str(tmp_path / "wm.json"))
    args = argparse.Namespace(school_year_id=None, start=None, end=None,
                              seit="2026-11-20", neu=True)
    with pytest.raises(UsageError, match="schließen sich aus"):
        cli_common._vorrat_starten(args)


def test_seit_setzt_keine_watermark(tmp_path, monkeypatch):
    wm = tmp_path / "offen-seit.json"
    monkeypatch.setattr(cli_common, "_watermark_path", lambda: str(wm))
    monkeypatch.setattr(cli_common, "_make_client",
                        lambda args: _OpenClient(_vorrat_periods()))
    args = argparse.Namespace(school_year_id=None, start=None, end=None,
                              seit="2026-11-20", neu=False)
    cli_common._fetch_open_periods(args)
    assert not wm.exists()


def test_watermark_korrupte_datei_ignoriert(tmp_path, monkeypatch):
    wm = tmp_path / "offen-seit.json"
    wm.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(cli_common, "_watermark_path", lambda: str(wm))
    assert cli_common._read_watermark() is None


# ----- offen abschliessen ------------------------------------------------------

_ITEMS = [{"periodId": 5, "topicId": 55, "text": "neuer stoff",
           "classId": 101, "date": "2026-11-24",
           "blockPeriods": [5]}]


class _AbschClient:
    def __init__(self):
        self.store: dict[int, str] = {}
        self.sets = []
        self.checked = []

    def resolve_schoolyear_id(self, override=None):
        return 24

    def get_lesson_topic(self, period_id, nearby=-5, school_year_id=None):
        text = self.store.get(period_id, "")
        topic = ({"id": 55, "periodId": period_id, "text": text}
                 if text else None)
        return {"periodTopics": [{"period": {"id": period_id},
                                  "topic": topic}]}

    def set_lesson_topic(self, period_id, topic_id, text,
                         school_year_id=None):
        self.sets.append((period_id, text))
        self.store[period_id] = text
        return {"topics": [{"id": topic_id, "periodId": period_id,
                            "text": text}]}

    def check_absences(self, pid):
        self.checked.append(pid)
        return {"success": True, "periodId": pid}


def _absch_args(tmp_path, items, **kw):
    f = tmp_path / "batch.json"
    f.write_text(json.dumps(items), encoding="utf-8")
    base = dict(datei=str(f), pause=0.0, testlauf=True, school_year_id=None,
                start=None, end=None, seit=None, neu=False, force=False,
                _parser=None)
    base.update(kw)
    return argparse.Namespace(**base)


def test_abschliessen_testlauf_kein_write(tmp_path, monkeypatch, capsys):
    fake = _AbschClient()
    periods = [_raw_period(9, "2026-11-24T08:00", abs_check=True),
               _raw_period(5, "2026-11-24T08:00", abs_check=False)]

    def fetch(args, vorrat=None):
        return (fake, 24, periods)

    monkeypatch.setattr(cli_offen, "_fetch_open_periods", fetch)
    rc = cli_offen.cmd_offen_abschliessen(
        _absch_args(tmp_path, _ITEMS, testlauf=True))
    assert rc == 0
    assert fake.sets == [] and fake.checked == []
    out = json.loads(capsys.readouterr().out)
    assert out["testlauf"] is True
    assert out["batch"] == _ITEMS
    assert out["pruefbeduerftig"] == [{"periodId": 9}]


def test_abschliessen_ausfuehren_orchestriert(tmp_path, monkeypatch, capsys):
    fake = _AbschClient()
    periods = [_raw_period(9, "2026-11-24T08:00", abs_check=True),
               _raw_period(5, "2026-11-24T08:00", abs_check=False)]

    def fetch(args, vorrat=None):
        return (fake, 24, periods)

    monkeypatch.setattr(cli_offen, "_fetch_open_periods", fetch)
    rc = cli_offen.cmd_offen_abschliessen(
        _absch_args(tmp_path, _ITEMS, testlauf=False))
    assert rc == 0
    assert fake.sets == [(5, "neuer stoff")]  # Schritt 1: eingetragen
    assert fake.checked == [9]                # Schritt 2: Absenzen geprüft
    out = json.loads(capsys.readouterr().out)
    assert [r["periodId"] for r in out["eingetragen"]] == [5]
    assert out["eingetragen"][0]["ok"] is True
    assert out["absenzen"] == [{"periodId": 9, "ok": True}]
    # Schritt 3: verifizieren — Periode 5 hat Text, 9 bleibt leer
    leer_ids = {s["periodId"] for s in out["offenLeer"]}
    assert leer_ids == {9}
    assert out["offenMitText"] == 1


def test_abschliessen_fehlerhafte_absenzen_exit_1(tmp_path, monkeypatch):
    fake = _AbschClient()
    periods = [_raw_period(9, "2026-11-24T08:00", abs_check=True)]

    class _Boom(_AbschClient):
        def check_absences(self, pid):
            raise RuntimeError("netz weg")

    fake = _Boom()
    monkeypatch.setattr(cli_offen, "_fetch_open_periods",
                        lambda args, vorrat=None: (fake, 24, periods))
    rc = cli_offen.cmd_offen_abschliessen(
        _absch_args(tmp_path, [], testlauf=False))
    assert rc == 1


# ----- abschliessen + Watermark (Review-Fix #29) -----------------------------

class _AbschOpenClient(_AbschClient):
    """_AbschClient + open-periods-Lesen für den echten _fetch_open_periods."""

    def __init__(self, periods):
        super().__init__()
        self._periods = periods

    def get_open_periods(self, start, end, school_year_id=None,
                         filter_="TOPIC_OR_ABSENCE_OPEN"):
        return {"periods": list(self._periods)}


def test_abschliessen_neu_watermark_genau_einmal(
        tmp_path, monkeypatch, capsys):
    """--neu im abschliessen-Lauf: die Watermark wird GENAU EINMAL am
    Lauf-Anfang geschrieben — der Zweit-Fetch (Verifikation) darf sie
    weder erneut schreiben noch gegen sie filtern (Fix #29)."""
    wm = tmp_path / "offen-seit.json"
    wm.write_text(json.dumps({"lastRun": "2026-11-20T08:00:00"}),
                  encoding="utf-8")
    monkeypatch.setattr(cli_common, "_watermark_path", lambda: str(wm))
    writes: list[str] = []
    real_write = cli_common._write_watermark

    def counting_write(ts):
        writes.append(ts)
        real_write(ts)

    monkeypatch.setattr(cli_common, "_write_watermark", counting_write)
    fake = _AbschOpenClient([
        _raw_period(5, "2026-11-24T08:00", abs_check=False),
        _raw_period(9, "2026-11-10T08:00", abs_check=True),
    ])
    monkeypatch.setattr(cli_common, "_make_client", lambda args: fake)
    rc = cli_offen.cmd_offen_abschliessen(_absch_args(
        tmp_path, _ITEMS, testlauf=False, neu=True,
        start="2026-11-01", end="2026-11-30"))
    assert rc == 0
    assert len(writes) == 1
    out = json.loads(capsys.readouterr().out)
    # Verifikation unfiltert (nicht gegen die frische Lauf-Watermark):
    # Periode 5 hat den Text, Periode 9 (2026-11-10) bleibt leer —
    # vor dem Fix hätte der Zweit-Fetch beide Perioden herausgefiltert.
    leer_ids = {s["periodId"] for s in out["offenLeer"]}
    assert leer_ids == {9}
    assert out["offenMitText"] == 1


def test_fetch_vorrat_false_kein_filter_kein_write(tmp_path, monkeypatch,
                                                   capsys):
    """_fetch_open_periods(vorrat=False): kein --neu-Filter, keine
    Watermark-Schreibung — auch wenn args.neu gesetzt ist."""
    wm = tmp_path / "offen-seit.json"
    monkeypatch.setattr(cli_common, "_watermark_path", lambda: str(wm))
    monkeypatch.setattr(cli_common, "_make_client",
                        lambda args: _OpenClient(_vorrat_periods()))
    args = argparse.Namespace(school_year_id=None, start=None, end=None,
                              seit=None, neu=True)
    _, _, out = cli_common._fetch_open_periods(args, vorrat=False)
    assert [p["period"]["id"] for p in out] == [1, 2]
    assert not wm.exists()
