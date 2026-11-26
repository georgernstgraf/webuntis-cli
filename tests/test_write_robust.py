"""WP6 (#32): Schreib-Robustheit bei `offen eintragen`.

Overwrite-Schutz (vorhandener Text -> Skip, --force überschreibt),
Block-Partner-Verifikation nach jedem PUT (fehlende Partner werden
nachgezogen) und Receipt-Form. Fake-Server, kein Netz, nur fiktive IDs.
"""

import argparse
import json

from webuntis_cli import cli_offen


class _ServerFake:
    """Fake-Server: Block (111, 112); konfigurierbare Macken.

    - `existing`: bereits hinter den Perioden stehender Text
    - `swallow_partner`: simuliert den Server-Bug vom 2026-10-12 —
      ein PUT auf 111 aktualisiert den Block-Partner 112 NICHT
    - `fail_partner_pid`: PUT auf diese Periode wirft (Nachzug-Fehler)
    """

    def __init__(self, existing=None, swallow_partner=False,
                 fail_partner_pid=None):
        self.store = dict(existing or {})
        self.puts: list[tuple] = []
        self.gets = 0
        self.swallow_partner = swallow_partner
        self.fail_partner_pid = fail_partner_pid
        self.topic_ids = {111: 222, 112: 223}

    def resolve_schoolyear_id(self, override=None):
        return 24

    def get_lesson_topic(self, period_id, nearby=-5, school_year_id=None):
        self.gets += 1
        pts = []
        for pid in (111, 112):
            # leere Topic-Zeile existiert (id vorhanden, Text leer) —
            # wie in der Praxis via Open Periods (API-Referenz)
            pts.append({
                "period": {"id": pid},
                "topic": {"id": self.topic_ids[pid], "periodId": pid,
                          "text": self.store.get(pid, "")},
            })
        return {"periodTopics": pts}

    def set_lesson_topic(self, period_id, topic_id, text,
                         school_year_id=None):
        if period_id == self.fail_partner_pid:
            raise RuntimeError("Server-Fehler beim Nachzug")
        self.puts.append((period_id, topic_id, text))
        self.store[period_id] = text
        if self.swallow_partner and period_id == 111:
            # Block-Partner wird verschluckt (Bug-Nachbau 2026-10-12)
            self.store.pop(112, None)
        return {"topics": [{"id": topic_id, "periodId": period_id,
                            "text": text}]}


def _args(tmp_path, items, **kw):
    f = tmp_path / "batch.json"
    f.write_text(json.dumps(items), encoding="utf-8")
    base = dict(datei=str(f), pause=0.0, testlauf=False,
                school_year_id=None, start=None, end=None, force=False)
    base.update(kw)
    return argparse.Namespace(**base)


def _item(**kw):
    item = {"periodId": 111, "topicId": 222, "text": "Neuer Stoff",
            "blockPeriods": [111, 112]}
    item.update(kw)
    return item


def test_neuer_text_laeuft_ohne_force(tmp_path, monkeypatch, capsys):
    """Komplett leere Periode: Write ohne --force (kein Konflikt)."""
    fake = _ServerFake()
    monkeypatch.setattr(cli_offen, "_make_client", lambda args: fake)
    rc = cli_offen.cmd_offen_eintragen(
        _args(tmp_path, [_item(blockPeriods=[111])]))
    assert rc == 0
    assert fake.puts == [(111, 222, "Neuer Stoff")]
    receipt = json.loads(capsys.readouterr().out)[0]
    assert receipt["ok"] is True
    assert receipt["periodId"] == 111
    assert receipt["updated"] == [222]
    assert receipt["verifiedPartners"] == [
        {"periodId": 111, "textOk": True}]


def test_overwrite_schutz_ueberspringt(tmp_path, monkeypatch, capsys):
    """Anderer Text vorhanden -> Skip + Warnung + Diff, kein Write."""
    fake = _ServerFake(existing={111: "Alter Stoff"})
    monkeypatch.setattr(cli_offen, "_make_client", lambda args: fake)
    rc = cli_offen.cmd_offen_eintragen(_args(tmp_path, [_item()]))
    assert rc == 1
    assert fake.puts == []
    captured = capsys.readouterr()
    out, err = captured.out, captured.err
    receipt = json.loads(out)[0]
    assert receipt["ok"] is False
    assert receipt["skipped"] is True
    assert "--force" in receipt["reason"]
    assert receipt["existingText"] == "Alter Stoff"
    assert "ÜBERSPRUNGEN" in err
    assert "Alter Stoff" in err
    assert "Neuer Stoff" in err


def test_force_ueberschreibt_vorhandenen_text(tmp_path, monkeypatch,
                                              capsys):
    fake = _ServerFake(existing={111: "Alter Stoff"})
    monkeypatch.setattr(cli_offen, "_make_client", lambda args: fake)
    rc = cli_offen.cmd_offen_eintragen(
        _args(tmp_path, [_item(blockPeriods=[111])], force=True))
    assert rc == 0
    assert fake.puts == [(111, 222, "Neuer Stoff")]
    receipt = json.loads(capsys.readouterr().out)[0]
    assert receipt["ok"] is True
    assert receipt["overwritten"] is True
    assert receipt["existingText"] == "Alter Stoff"


def test_identischer_text_ist_kein_konflikt(tmp_path, monkeypatch, capsys):
    """Bereits gesetzter Ziel-Text: kein Write, ok, `unchanged`."""
    fake = _ServerFake(existing={111: "Neuer Stoff", 112: "Neuer Stoff"})
    monkeypatch.setattr(cli_offen, "_make_client", lambda args: fake)
    rc = cli_offen.cmd_offen_eintragen(_args(tmp_path, [_item()]))
    assert rc == 0
    assert fake.puts == []
    receipt = json.loads(capsys.readouterr().out)[0]
    assert receipt["ok"] is True
    assert receipt["unchanged"] is True
    assert all(v["textOk"] for v in receipt["verifiedPartners"])


def test_block_partner_wird_nachgezogen(tmp_path, monkeypatch, capsys):
    """Server verschluckt Block-Partner (Bug vom 2026-10-12): der
    zweite PUT trägt den Text beim Partner nach (topicId aus GET)."""
    fake = _ServerFake(swallow_partner=True)
    monkeypatch.setattr(cli_offen, "_make_client", lambda args: fake)
    rc = cli_offen.cmd_offen_eintragen(_args(tmp_path, [_item()]))
    assert rc == 0
    assert fake.puts == [(111, 222, "Neuer Stoff"),
                         (112, 223, "Neuer Stoff")]
    captured = capsys.readouterr()
    receipt = json.loads(captured.out)[0]
    assert receipt["ok"] is True
    assert receipt["retriedPartners"] == [{"periodId": 112, "ok": True}]
    assert all(v["textOk"] for v in receipt["verifiedPartners"])
    assert "nachgezogen" in captured.err


def test_nachzug_fehler_setzt_ok_false(tmp_path, monkeypatch, capsys):
    fake = _ServerFake(swallow_partner=True, fail_partner_pid=112)
    monkeypatch.setattr(cli_offen, "_make_client", lambda args: fake)
    rc = cli_offen.cmd_offen_eintragen(_args(tmp_path, [_item()]))
    assert rc == 1
    receipt = json.loads(capsys.readouterr().out)[0]
    assert receipt["ok"] is False
    assert receipt["retriedPartners"][0]["periodId"] == 112
    assert receipt["retriedPartners"][0]["ok"] is False
    assert "Block-Partner ohne Lehrstoff-Text" in receipt["error"]


def test_receipt_form_ok_key_camelcase(tmp_path, monkeypatch, capsys):
    """Receipt-Keys bleiben camelCase (JSON-Konvention): ok, periodId,
    updated, verifiedPartners; Partner-Einträge periodId/textOk."""
    fake = _ServerFake()
    monkeypatch.setattr(cli_offen, "_make_client", lambda args: fake)
    rc = cli_offen.cmd_offen_eintragen(
        _args(tmp_path, [_item(blockPeriods=[111])]))
    assert rc == 0
    receipt = json.loads(capsys.readouterr().out)[0]
    assert {"ok", "periodId", "updated", "verifiedPartners"} <= \
        set(receipt)
    assert receipt["verifiedPartners"] == [{"periodId": 111, "textOk": True}]
    assert "retriedPartners" not in receipt  # kein Nachzug nötig


def test_topic_id_aus_vorab_get_aufgeloest(tmp_path, monkeypatch, capsys):
    """Fehlender topicId im Item: aus dem Vorab-GET aufgelöst (die
    leere Topic-Zeile existiert, id 222)."""
    fake = _ServerFake()
    monkeypatch.setattr(cli_offen, "_make_client", lambda args: fake)
    rc = cli_offen.cmd_offen_eintragen(
        _args(tmp_path, [_item(topicId=None, blockPeriods=[111])]))
    assert rc == 0
    assert fake.puts == [(111, 222, "Neuer Stoff")]
