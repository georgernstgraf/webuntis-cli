"""WP4 (#34): Parallelklassen-Lockstep — Tabelle, Offset-Auflösung,
Parallel-Kandidat. Kein Netz, generische Fixtures (keine echten Klassen
aus Live-Daten nötig; die Tabellen-Beispiele folgen dem Issue)."""

import json

import pytest

from webuntis_cli import quellen

POS_TABELLE = {
    "gruppen": [{
        "name": "POS-Theorie",
        "fach": "POS",
        "klassen": ["3BAIF", "3CAIF"],
        "offsetTage": {"3BAIF": 0, "3CAIF": 0},
    }],
}

PMM_TABELLE = {
    "gruppen": [{
        "name": "PMM-4AHWIT",
        "fach": "PMM",
        "klassen": ["4AHWIT/PMMx", "4AHWIT/PMMy"],
        "offsetTage": {"4AHWIT/PMMx": 4, "4AHWIT/PMMy": 0},
    }],
}


def _schreibe(tmp_path, data, name="parallelklassen.json"):
    p = tmp_path / name
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def _git_kand(text, evidence="GRG-X/klasse/2026-11-11_thema/"):
    return {"source": "git", "text": text, "evidence": evidence}


# ----- Parsen: gültig / ungültig / fehlend ---------------------------------

def test_tabelle_laden_gueltig(tmp_path):
    p = _schreibe(tmp_path, POS_TABELLE)
    t = quellen.load_lockstep_tabelle(p)
    assert len(t.gruppen) == 1
    assert t.toleranz == quellen.LOCKSTEP_TOLERANZ
    g = t.gruppen[0]
    assert g["name"] == "POS-Theorie"
    assert g["fach"] == "POS"
    assert g["mitglieder"][("3BAIF", None)] == 0
    assert g["mitglieder"][("3CAIF", None)] == 0


def test_tabelle_fachsuffix_mitglied(tmp_path):
    p = _schreibe(tmp_path, PMM_TABELLE)
    t = quellen.load_lockstep_tabelle(p)
    g = t.gruppen[0]
    assert g["mitglieder"][("4AHWIT", "PMMX")] == 4
    assert g["mitglieder"][("4AHWIT", "PMMY")] == 0


@pytest.mark.parametrize("data", [
    {"gruppen": [{"name": "G", "klassen": ["A"]}]},            # < 2 Klassen
    {"gruppen": [{"klassen": ["A", "B"]}]},                    # name fehlt
    {"gruppen": [{"name": "G", "klassen": ["A", "B"],
                  "offsetTage": {"C": 1}}]},                   # Fremd-Schlüssel
    {"gruppen": [{"name": "G", "klassen": ["A", "B"],
                  "offsetTage": {"A": "x"}}]},                 # kein Integer
    {"gruppen": [{"name": "G", "klassen": ["A", "B"],
                  "offsetTage": {"A": True}}]},                # bool ist kein Offset
    {"gruppen": [{"name": "G", "klassen": ["A", "B"]},
                 {"name": "H", "klassen": ["A", "C"]}]},       # Doppelt-Mitglied
    {"toleranzTage": -1, "gruppen": [{"name": "G",
                                      "klassen": ["A", "B"]}]},  # negative Toleranz
    {"gruppen": "kaputt"},                                     # keine Liste
    [1, 2, 3],                                                 # keine Objekt-Ebene
])
def test_tabelle_ungueltig_schema(tmp_path, data):
    p = _schreibe(tmp_path, data)
    with pytest.raises(ValueError):
        quellen.load_lockstep_tabelle(p)


def test_tabelle_ungueltig_json(tmp_path):
    p = tmp_path / "parallelklassen.json"
    p.write_text("{kaputt", encoding="utf-8")
    with pytest.raises(ValueError):
        quellen.load_lockstep_tabelle(p)


def test_tabelle_explizit_fehlt(tmp_path):
    with pytest.raises(FileNotFoundError):
        quellen.load_lockstep_tabelle(tmp_path / "fehlt.json")


def test_tabelle_default_fehlt_bleibt_leer(tmp_path, monkeypatch):
    """Fehlt nur die Default-Tabelle: leere Tabelle (Verhalten wie vor WP4)."""
    monkeypatch.delenv(quellen.LOCKSTEP_ENV, raising=False)
    monkeypatch.setattr(quellen, "DEFAULT_PARALLEL_TABLE",
                        tmp_path / "fehlt.json")
    t = quellen.load_lockstep_tabelle()
    assert t.gruppen == []


def test_tabelle_umgebungsvariable(tmp_path, monkeypatch):
    p = _schreibe(tmp_path, POS_TABELLE)
    monkeypatch.setenv(quellen.LOCKSTEP_ENV, str(p))
    t = quellen.load_lockstep_tabelle()
    assert t.gruppen[0]["name"] == "POS-Theorie"


def test_flag_gewinnt_vor_umgebungsvariable(tmp_path, monkeypatch):
    p_env = _schreibe(tmp_path, POS_TABELLE, name="env.json")
    p_flag = _schreibe(tmp_path, PMM_TABELLE, name="flag.json")
    monkeypatch.setenv(quellen.LOCKSTEP_ENV, str(p_env))
    t = quellen.load_lockstep_tabelle(p_flag)
    assert t.gruppen[0]["name"] == "PMM-4AHWIT"


def test_mitgelieferte_tabelle_ist_gueltig():
    """Die im Paket verschickte Tabelle muss immer laden (Ward gegen
    kaputtes Shipping) und die drei dokumentierten Gruppen tragen."""
    t = quellen.load_lockstep_tabelle()
    namen = {g["name"] for g in t.gruppen}
    assert namen == {"POS-Theorie", "PMM-4AHWIT", "WMC-3-Jahrgang"}


# ----- Gruppen-Matching ------------------------------------------------------

def test_gruppe_fuer_exakte_klasse_und_fachpraefix(tmp_path):
    t = quellen.load_lockstep_tabelle(_schreibe(tmp_path, POS_TABELLE))
    g, off = t.gruppe_fuer("3baif", "POS1")
    assert g["name"] == "POS-Theorie"
    assert off == 0


def test_gruppe_fuer_fachsuffix_block(tmp_path):
    t = quellen.load_lockstep_tabelle(_schreibe(tmp_path, PMM_TABELLE))
    g, off = t.gruppe_fuer("4AHWIT", "PMMy")
    assert g["name"] == "PMM-4AHWIT"
    assert off == 0
    _, off_x = t.gruppe_fuer("4AHWIT", "PMMx")
    assert off_x == 4


def test_gruppe_fuer_kein_match(tmp_path):
    t = quellen.load_lockstep_tabelle(_schreibe(tmp_path, POS_TABELLE))
    for cls, subj in (("3AAIF", "POS1"),   # Klasse nicht in der Gruppe
                      ("3BAIF", "WMC_1"),  # Fach-Präfix passt nicht
                      (None, "POS1")):
        assert t.gruppe_fuer(cls, subj) is None, (cls, subj)


# ----- DoD 1: 13.11. 3BAIF/POS1 aus 04./11.11. 3CAIF (Toleranz) --------------

def test_dod1_pos_ableitung_mit_toleranz(tmp_path):
    t = quellen.load_lockstep_tabelle(_schreibe(tmp_path, POS_TABELLE))
    funde = [
        ("3CAIF", "POS1", "2026-11-04",
         _git_kand("Früheres KM", "GRG-POSTHEORIE/3caif/")),
        ("3CAIF", "POS1", "2026-11-11",
         _git_kand("Bipartite Graphen", "GRG-POSTHEORIE/3caif/")),
    ]
    pc = quellen.parallel_candidate(t, "3BAIF", "POS1", "2026-11-13", funde)
    assert pc is not None
    assert pc["source"] == "parallel"
    # Nächster ausgerichteter Termin gewinnt: 11.11 (2 Tage), nicht 04.11.
    assert pc["text"] == "Bipartite Graphen"
    assert pc["evidence"].startswith("Quelle: 3CAIF 11.11., git:")


# ----- DoD 2: PMM-Offset wirkt in beiden Richtungen --------------------------

def test_dod2_pmm_y_aus_x_abgeleitet(tmp_path):
    """06.11. PMMy wird aus dem x-Termin am 10.11. abgeleitet."""
    t = quellen.load_lockstep_tabelle(_schreibe(tmp_path, PMM_TABELLE))
    funde = [("4AHWIT", "PMMx", "2026-11-10",
              _git_kand("R-Kennzahlen und Verteilungen",
                        "GRG-PMM/4ahwit-x/"))]
    pc = quellen.parallel_candidate(t, "4AHWIT", "PMMy", "2026-11-06", funde)
    assert pc is not None
    assert pc["source"] == "parallel"
    assert pc["text"] == "R-Kennzahlen und Verteilungen"
    assert pc["evidence"].startswith("Quelle: 4AHWIT 10.11., git:")


def test_dod2_pmm_x_aus_y_abgeleitet(tmp_path):
    """Umgekehrt: 10.11. PMMx wird aus dem y-Termin am 06.11. abgeleitet —
    derselbe Offset, andere Richtung."""
    t = quellen.load_lockstep_tabelle(_schreibe(tmp_path, PMM_TABELLE))
    funde = [("4AHWIT", "PMMy", "2026-11-06",
              _git_kand("R-Kennzahlen und Verteilungen",
                        "GRG-PMM/4ahwit-y/"))]
    pc = quellen.parallel_candidate(t, "4AHWIT", "PMMx", "2026-11-10", funde)
    assert pc is not None
    assert pc["source"] == "parallel"
    assert pc["text"] == "R-Kennzahlen und Verteilungen"
    assert pc["evidence"].startswith("Quelle: 4AHWIT 06.11., git:")


# ----- Grenzen ---------------------------------------------------------------

def test_toleranz_ueberschritten_ohne_kandidat(tmp_path):
    t = quellen.load_lockstep_tabelle(_schreibe(tmp_path, PMM_TABELLE))
    funde = [("4AHWIT", "PMMx", "2026-11-17",
              _git_kand("Neues KM", "GRG-PMM/4ahwit-x/"))]
    # PMMy am 06.11 vs. x am 17.11: Gruppendaten 06.11 vs. 13.11 -> 7 Tage
    assert quellen.parallel_candidate(
        t, "4AHWIT", "PMMy", "2026-11-06", funde) is None


def test_nicht_uebertragbare_quellen_blockieren(tmp_path):
    """Supplierung/EVENT/Festtext der Fremdklasse sind nicht übertragbar."""
    t = quellen.load_lockstep_tabelle(_schreibe(tmp_path, POS_TABELLE))
    for source in ("supplier", "event", "fixed"):
        funde = [("3CAIF", "POS1", "2026-11-11",
                  {"source": source, "text": "Fremdblock", "evidence": "x"})]
        assert quellen.parallel_candidate(
            t, "3BAIF", "POS1", "2026-11-13", funde) is None, source


def test_leerer_befund_ignoriert(tmp_path):
    t = quellen.load_lockstep_tabelle(_schreibe(tmp_path, POS_TABELLE))
    funde = [("3CAIF", "POS1", "2026-11-11", {"source": "git", "text": ""})]
    assert quellen.parallel_candidate(
        t, "3BAIF", "POS1", "2026-11-13", funde) is None


def test_kein_tabelle_kein_kandidat():
    assert quellen.parallel_candidate(None, "3BAIF", "POS1",
                                      "2026-11-13", []) is None
    t = quellen.LockstepTabelle([])
    assert quellen.parallel_candidate(t, "3BAIF", "POS1",
                                      "2026-11-13", []) is None


def test_evidence_form_vollstaendig(tmp_path):
    """Evidence: 'Quelle: <Klasse> <TT.MM.>, <deren Quelle>: <Beleg>'."""
    t = quellen.load_lockstep_tabelle(_schreibe(tmp_path, POS_TABELLE))
    funde = [("3CAIF", "POS1", "2026-11-11",
              {"source": "readme", "text": "Folie 04",
               "evidence": "GRG-POSTHEORIE/3caif/README.md:12"})]
    pc = quellen.parallel_candidate(t, "3BAIF", "POS1", "2026-11-13", funde)
    assert pc["evidence"] == ("Quelle: 3CAIF 11.11., readme: "
                              "GRG-POSTHEORIE/3caif/README.md:12")
