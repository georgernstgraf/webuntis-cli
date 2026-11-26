"""CLI common commands (split from cli.py, see #15)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path

from typing import TYPE_CHECKING, NoReturn

from webuntis_cli.errors import (
    NotFoundError,
    ServerError,
    UsageError,
)

if TYPE_CHECKING:
    from webuntis_cli.client import Client

from dataclasses import dataclass


def _print_help_and_error(parser: argparse.ArgumentParser,
                          message: str) -> None:
    """Print a parser's full help, then the error line, both to stderr.

    Help first, error last — the same order for every usage error, so
    the output is predictable (and matches what `-h` shows plus a
    trailing explanation).
    """
    parser.print_help(sys.stderr)
    print(f"\n{parser.prog}: Fehler: {message}\n", file=sys.stderr)


class _HelpfulParser(argparse.ArgumentParser):
    """ArgumentParser that reports usage errors as a full help screen.

    `add_subparsers` defaults `parser_class=type(self)`, so every
    nested subparser inherits this behavior automatically.
    """

    def error(self, message: str):  # type: ignore[override]
        raise UsageError(message, parser=self)


def usage_error(args: argparse.Namespace, message: str) -> NoReturn:
    """Raise a usage error, attaching the owning subparser for help.

    `main()` renders the subcommand help + the error line. When no
    parser is attached (e.g. in unit tests) the message still reaches
    stderr via `main()`.
    """
    parser = getattr(args, "_parser", None)
    raise UsageError(message, parser=parser)


@dataclass(frozen=True)
class PeriodFields:
    """Typed view of the DOMAIN.md `Period` base fields.

    Wire format stays a plain dict (`to_dict`, original key order) so
    CLI JSON output is byte-identical — this only replaces the raw-dict
    plumbing inside `_base_period_fields`.
    """

    period_id: int | None
    topic_id: int | None
    class_name: str | None
    class_id: int | None
    subject: str | None
    subject_long: str | None
    date: str
    time: str

    @classmethod
    def from_raw(cls, per: dict, topic_id: int | None) -> "PeriodFields":
        classes = per.get("classes") or []
        first_cls = (classes[0] or {}) if classes else {}
        cls_el = first_cls.get("el") or {}
        subj_el = (per.get("subject") or {}).get("el") or {}
        dt = per.get("dtRange") or {}
        return cls(
            period_id=per.get("id"),
            topic_id=topic_id,
            class_name=cls_el.get("name"),
            class_id=cls_el.get("id"),
            subject=subj_el.get("nameShort"),
            subject_long=subj_el.get("name"),
            date=(dt.get("start") or "")[:10],
            time=(dt.get("start") or "")[11:16],
        )

    def to_dict(self) -> dict:
        return {
            "periodId": self.period_id,
            "topicId": self.topic_id,
            "class": self.class_name,
            "classId": self.class_id,
            "subject": self.subject,
            "subjectLong": self.subject_long,
            "date": self.date,
            "time": self.time,
        }


@dataclass
class LessonGroup:
    """Typed view of a DOMAIN.md lesson block (`lsId` group).

    `to_dict` keeps the original key order so `lessons` JSON output is
    byte-identical.
    """

    ls_id: int | None
    subject: str
    subject_long: str
    class_name: str | None
    class_id: int | None
    periods: int
    first_date: str
    last_date: str
    open_topic_ids: list
    teachers: list
    teacher_shorts: list
    rooms: list
    entries: list

    def to_dict(self) -> dict:
        return {
            "lsId": self.ls_id,
            "subject": self.subject,
            "subjectLong": self.subject_long,
            "class": self.class_name,
            "classId": self.class_id,
            "periods": self.periods,
            "firstDate": self.first_date,
            "lastDate": self.last_date,
            "openTopicIds": self.open_topic_ids,
            "teachers": self.teachers,
            "teacherShorts": self.teacher_shorts,
            "rooms": self.rooms,
            "entries": self.entries,
        }


@dataclass(frozen=True)
class SubmitItem:
    """Typed view of one DOMAIN.md `Topic` write (`lehrstoff` PUT item)."""

    period_id: int
    topic_id: int | None
    text: str
    class_id: int | None = None
    start: str | None = None
    end: str | None = None
    date: str | None = None
    block_periods: tuple[int, ...] = ()  # WP6: Block-Partner (Verifikation)

    @classmethod
    def from_dict(cls, d: dict) -> "SubmitItem":
        return cls(
            period_id=d["periodId"],
            topic_id=d.get("topicId"),
            text=d["text"],
            class_id=d.get("classId"),
            start=d.get("start"),
            end=d.get("end"),
            date=d.get("date"),
            block_periods=tuple(d.get("blockPeriods") or ()),
        )


def _load_env() -> None:
    try:
        from pathlib import Path
        p = Path(__file__).resolve().parents[2] / ".env"
        if not p.exists():
            return
        aliases = {"user": "WEBUNTIS_USER", "password": "WEBUNTIS_PASSWORD",
                   "school": "WEBUNTIS_SCHOOL", "host": "WEBUNTIS_HOST"}
        for line in p.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            env_key = aliases.get(k.lower(), k.upper())
            os.environ.setdefault(env_key, v.strip())
    except Exception:
        pass


def _session_path() -> str:
    """Persisted-login cache file, next to .env in the repo root."""
    from pathlib import Path
    return str(Path(__file__).resolve().parents[2] / ".webuntis_session.json")


def _make_client(args: argparse.Namespace):
    _load_env()
    from webuntis_cli.client import Client
    c = Client(
        host=os.environ.get("WEBUNTIS_HOST",
                            "https://spengergasse.webuntis.com"),
        school=os.environ.get("WEBUNTIS_SCHOOL", "spengergasse"),
        session_path=_session_path(),
    )
    c.load_cached_session()
    return c


def _find_klasse(c: Client, sy: int, needle: int | str) -> dict:
    """Klassen-Dict (getKlassen) per ID oder exaktem Name suchen.

    Einzige Quelle für classId (für timetable/entries mit
    resourceType=CLASS). Bei einem Namens-Fehltreffer werden per
    tokenisierender Suche Kandidaten ermittelt ("meinst du ...?").
    Wirft NotFoundError, wenn nicht gefunden.
    """
    res = c.get_klassen(schoolyear_id=sy)
    klassen = res.get("result", []) if isinstance(res, dict) else res
    original = needle
    if isinstance(needle, str) and needle.isdigit():
        needle = int(needle)
    for k in klassen:
        if isinstance(needle, int) and k.get("id") == needle:
            return k
        if (isinstance(needle, str)
                and k.get("name", "").lower() == needle.lower()):
            return k
    hint = ""
    if isinstance(original, str) and not original.isdigit():
        for cand in _klasse_kandidaten(c, sy, original):
            hint += f"\n  - {cand}"
    if hint:
        hint = "\nMeinst du eine dieser Klassen?" + hint
    raise NotFoundError(f"Klasse '{original}' nicht gefunden{hint}")


def _klasse_kandidaten(c: Client, sy: int, query: str) -> list[str]:
    """Klassen-Kurznamen, die per Suche am besten zu `query` passen."""
    try:
        hits = c.search_timetable_tokens(query, school_year_id=sy)
    except Exception:
        return []
    names = {
        ((h.get("resource") or {}).get("shortName")
         or (h.get("resource") or {}).get("longName") or "")
        for h in hits if h.get("type") == "CLASS"
    }
    return sorted(n for n in names if n)


def _add_school_year_arg(sp):
    """Allow --schuljahr-id AFTER the subcommand (both positions work).

    The top-level parser also defines it (before the subcommand). This
    copy uses default=SUPPRESS so it only overwrites when explicitly
    given — otherwise the global value is preserved.
    """
    sp.add_argument("--schuljahr-id", dest="school_year_id", type=int,
                    default=argparse.SUPPRESS,
                    help="Schuljahr-ID festlegen "
                         "(Standard: über Datumsbereich auflösen)")


def _sleep_between(i: int, delay: float) -> None:
    """Sleep `delay` seconds between write-loop iterations (not before #0).

    Single source of truth for the IP rate-limit pause (TCP resets, not
    HTTP 429) shared by `_submit_topic_entries`, `batch-check` and
    `check-all`.
    """
    if i and delay > 0:
        time.sleep(delay)


def _fixed_text(subject: str) -> str | None:
    """Return a fixed text for subjects like SS/BESP that don't need git-log."""
    from webuntis_cli.client import FIXED_TEXT_SUBJECTS
    return FIXED_TEXT_SUBJECTS.get(subject)


def _date_arg(s: str) -> str:
    # accept yyyy-MM-dd
    date.fromisoformat(s)
    return s


def _split_klasse_fach(value: str) -> tuple[str, str]:
    """Split a validated KLASSE/FACH address into (klasse, fach)."""
    klasse, fach = value.split("/", 1)
    return klasse.strip(), fach.strip()


def _datum_arg(value: str) -> str:
    """Resolve --datum: 'heute' -> today (YYYY-MM-DD), else validated date."""
    if value.lower() == "heute":
        return date.today().isoformat()
    return _date_arg(value)


def _lesson_details_url(host: str, period_id: int, class_id: int,
                        start_iso: str, end_iso: str,
                        ref_date: str,
                        element_type: int = 1) -> str:
    """Construct a browser-clickable URL for the lesson details view.

    Pattern (from captured browser navigation):
      /timetable/class/lessonDetails/{periodId}/{classId}/{elementType}/
      {startISO}/{endISO}/{bool}?date={refDate}&entityId={classId}
    """
    return (
        f"{host}/timetable/class/lessonDetails/"
        f"{period_id}/{class_id}/{element_type}/"
        f"{start_iso}/{end_iso}/true"
        f"?date={ref_date}&entityId={class_id}"
    )


def _block_bounds(periods: list[dict]) -> tuple[str, str]:
    """Given a list of period entries (same lsId), return (start, end) of
    the whole block in ISO format."""
    starts = [p.get("_start_iso", "") for p in periods if p.get("_start_iso")]
    ends = [p.get("_end_iso", "") for p in periods if p.get("_end_iso")]
    s = min(starts) if starts else ""
    e = max(ends) if ends else ""
    return s, e


def _base_period_fields(per: dict, topic_id: int | None) -> dict:
    """Shared period/class/subject/dtRange extraction (single source).

    Used by `_open_period_entries` and `_period_summary` — both read the
    same `period.classes[0].el`, `period.subject.el` and `dtRange` shape.
    Typed via `PeriodFields`; wire format (dict) unchanged.
    """
    return PeriodFields.from_raw(per, topic_id).to_dict()


def _open_period_entries(c: Client, sy: int, start: str, end: str,
                         filter_: str = "TOPIC_OR_ABSENCE_OPEN") -> list[dict]:
    """Fetch open periods and build enriched, flat period entries.

    Shared by `offen liste`, `klasse faecher` and the lsId resolver.
    """
    data = c.get_open_periods(start, end, filter_=filter_, school_year_id=sy)
    raw = data.get("periods") or []
    entries: list[dict] = []
    blocks: dict[int | None, list[dict]] = {}
    for p in raw:
        p = p or {}
        per = p.get("period") or {}
        dt = per.get("dtRange") or {}
        teachers = [t["el"] for t in (per.get("teachers") or [])
                    if t and t.get("el")]
        rooms = []
        for r in per.get("rooms") or []:
            el = (r or {}).get("el") or {}
            org = ((r or {}).get("orgEl") or {}).get("name")
            label = el.get("name", "")
            if org and org != label:
                label = f"{label} (org {org})"
            if label:
                rooms.append(label)
        entry = _base_period_fields(per, p.get("topicId"))
        entry.update({
            "_start_iso": (dt.get("start") or "").replace(" ", "T"),
            "_end_iso": (dt.get("end") or "").replace(" ", "T"),
            "lsId": per.get("lsId"),
            "hr": per.get("hr"),
            "teachers": [t.get("name") for t in teachers],
            "teacherShorts": [t.get("nameShort") for t in teachers],
            "rooms": rooms,
        })
        entries.append(entry)
        blocks.setdefault(per.get("lsId"), []).append(entry)
    # Enrich each entry with block bounds + lesson details URL.
    for e in entries:
        siblings = blocks.get(e.get("lsId"), [e])
        bstart, bend = _block_bounds(siblings)
        ref_date = e["date"]
        if e["periodId"] is not None and e["classId"] is not None:
            e["lessonDetailsUrl"] = _lesson_details_url(
                c.host, e["periodId"], e["classId"], bstart, bend, ref_date,
            )
        else:
            e["lessonDetailsUrl"] = None
    return entries


def _group_lesson_entries(entries: list[dict]) -> list[dict]:
    """Group period entries by lsId; returns groups sorted by first date."""
    groups: dict[int | None, list[dict]] = {}
    for e in entries:
        groups.setdefault(e.get("lsId"), []).append(e)
    out = []
    for lsid, g in groups.items():
        g_sorted = sorted(g, key=lambda e: (e["date"], e["time"]))
        subj = g_sorted[0].get("subject") or "?"
        subj_long = g_sorted[0].get("subjectLong") or ""
        teachers: list[str] = []
        for e in g_sorted:
            for t in e.get("teachers", []):
                if t and t not in teachers:
                    teachers.append(t)
        shorts: list[str] = []
        for e in g_sorted:
            for t in e.get("teacherShorts", []):
                if t and t not in shorts:
                    shorts.append(t)
        rooms: list[str] = []
        for e in g_sorted:
            for r in e.get("rooms", []):
                if r and r not in rooms:
                    rooms.append(r)
        out.append(LessonGroup(
            ls_id=lsid,
            subject=subj,
            subject_long=subj_long,
            class_name=g_sorted[0].get("class"),
            class_id=g_sorted[0].get("classId"),
            periods=len(g_sorted),
            first_date=g_sorted[0]["date"],
            last_date=g_sorted[-1]["date"],
            open_topic_ids=sorted({e["topicId"] for e in g_sorted
                                   if e.get("topicId")}),
            teachers=teachers,
            teacher_shorts=shorts,
            rooms=rooms,
            entries=g_sorted,
        ).to_dict())
    out.sort(key=lambda g: (g["firstDate"], g["subject"]))
    return out


def _period_summary(p: dict) -> dict:
    """Extract a flat dict from a raw open-period entry."""
    per = p.get("period") or {}
    dt = per.get("dtRange") or {}
    summary = _base_period_fields(per, p.get("topicId"))
    summary.update({
        "startIso": dt.get("start"),
        "endIso": dt.get("end"),
        "lsId": per.get("lsId"),
        "hr": per.get("hr"),
        "topicNeeded": p.get("topicNeeded"),
        "absCheckNeeded": p.get("absCheckNeeded"),
    })
    return summary


def _fetch_open_periods(args: argparse.Namespace,
                        vorrat: bool | None = None):
    """Shared helper: create client, resolve schoolyear, fetch periods.

    --von/--bis optional (Schuljahr-Default via _resolve_von_bis).
    WP7 (#33): --seit/--neu filtern den Arbeitsvorrat zusaetzlich
    (Termin-Datum >= Filter-Datum; null/fehlende dtRange faellt durch).

    `vorrat=False` unterdrueckt die Arbeitsvorrat-Logik komplett
    (kein --seit/--neu-Filter, keine Watermark-Schreibung) — fuer
    Zweit-Fetches innerhalb desselben Laufs: die abschliessen-
    Verifizierungs-Stufe prueft das GESAMTERGEBNIS, nicht das
    --neu-Fenster, und die Watermark wird nur einmal am Lauf-Anfang
    geschrieben (Review-Fix zu #33, siehe #29).
    """
    c = _make_client(args)
    sy = c.resolve_schoolyear_id(override=args.school_year_id)
    start, end = _resolve_von_bis(args, c, sy)
    data = c.get_open_periods(start, end, school_year_id=sy)
    periods = data.get("periods") or []
    seit = None if vorrat is False else _vorrat_starten(args)
    if seit:
        periods = [p for p in periods
                   if (((((p or {}).get("period") or {})
                         .get("dtRange") or {}).get("start") or "")[:10]
                      >= seit)]
    return c, sy, periods


def _default_von_bis(c: Client, sy: int) -> tuple[str, str]:
    """Schuljahr-Default für offen-Zeiträume: Start..heute (UI-Semantik).

    Quelle: open-periods/meta (schoolYear.start/end); Ende auf heute
    gedeckelt — Zukunft ist nie offen (s. /open-periods-Mitschnitt).
    Wirft ServerError ohne Meta-Range.
    """
    meta = c.get_open_periods_meta(school_year_id=sy)
    yr = meta.get("schoolYear") or {}
    start, end = yr.get("start"), yr.get("end")
    if not start or not end:
        raise ServerError("open-periods/meta ohne schoolYear-Range — "
                          "--von/--bis explizit angeben")
    return start, min(date.today().isoformat(), end)


def _resolve_von_bis(args: argparse.Namespace, c: Client,
                     sy: int) -> tuple[str, str]:
    """--von/--bis auflösen: beide oder keins (Schuljahr-Default).

    Halb angegeben (nur eins) ist ein Usage-Fehler (Exit 2); der Default
    wird nach stderr gemeldet (stdout bleibt weiterverarbeitbar).
    """
    start = getattr(args, "start", None)
    end = getattr(args, "end", None)
    if start and end:
        return start, end
    if bool(start) != bool(end):
        usage_error(args, "nötig: --von und --bis gemeinsam "
                          "(oder keins: Schuljahr-Default)")
    start, end = _default_von_bis(c, sy)
    print(f"Zeitraum-Default: Schuljahr {start}..{end}", file=sys.stderr)
    return start, end


def _no_open_periods(args: argparse.Namespace) -> int:
    """Shared empty-result output for open-period commands (single source).

    Used by `offen liste/status/verifizieren/vorschlag/festtexte`: JSON callers
    get `[]`, text callers `(no open periods)`.

    `--json` is optional per subcommand (`vorschlag` has none — its output
    IS JSON, or a `--tabelle`/`--edit` mode), so read it defensively
    (#29, live run 2026-11-26).
    """
    print("[]" if getattr(args, "json", False) else "(keine offenen Perioden)")
    return 0


def _anzeige(v) -> str:
    """WP7 (#33): null-feste Textanzeige — None/'' als „—“.

    WebUntis liefert Felder auch als JSON `null`, nicht nur als
    fehlenden Key (PITFALLS: `dict.get(k, default)` greift nur bei
    fehlendem Key). Textausgaben zeigen dafür einen Gedankenstrich;
    JSON-Ausgaben bleiben unberührt (`null` bleibt `null`).
    """
    return "—" if v is None or v == "" else str(v)


def _watermark_path() -> str:
    """Datei der --neu-Watermark (letzter Arbeitsvorrat-Lauf, WP7)."""
    base = os.environ.get("XDG_CONFIG_HOME") \
        or os.path.join(os.path.expanduser("~"), ".config")
    return str(Path(base) / "webuntis-cli" / "offen-seit.json")


def _read_watermark() -> str | None:
    """Gespeicherten Watermark-Timestamp lesen (None bei Fehlen/Korrektur)."""
    try:
        with open(_watermark_path(), encoding="utf-8") as fh:
            ts = (json.load(fh) or {}).get("lastRun")
        return ts if isinstance(ts, str) and ts else None
    except Exception:
        return None


def _write_watermark(ts: str) -> None:
    """Watermark-Timestamp persistieren (Verzeichnis bei Bedarf anlegen)."""
    p = _watermark_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump({"lastRun": ts}, fh)


def _vorrat_starten(args: argparse.Namespace) -> str | None:
    """WP7 (#33): --seit/--neu für den Arbeitsvorrat auflösen.

    Liefert das Filter-Datum (None = kein Filter): bei --seit das
    gegebene Datum, bei --neu das Datum der Watermark des letzten
    Laufs. Watermark-Semantik ist die TERMINDATUMS-Ebene (Termin-Datum
    >= Watermark-Datum) — derselbe Tag bleibt sichtbar, verpasste
    Lücken bleiben damit eine Obermenge. --neu setzt die Watermark
    zu Beginn des Laufs auf den Lauf-Zeitpunkt; ohne vorhandene
    Watermark filtert --neu nicht (Hinweis auf stderr). --seit und
    --neu schließen sich aus.
    """
    seit = getattr(args, "seit", None)
    if not getattr(args, "neu", False):
        return seit
    if seit:
        usage_error(args, "--seit und --neu schließen sich aus")
    ts = _read_watermark()
    if not ts:
        print("keine Watermark — --neu zeigt alle Perioden", file=sys.stderr)
    else:
        seit = ts[:10]
    _write_watermark(datetime.now().isoformat(timespec="seconds"))
    return seit


def _read_text_arg(args: argparse.Namespace) -> str:
    """Resolve --text / --text-datei / --text-stdin (exactly one required)."""
    sources = [
        ("--text", getattr(args, "text", None)),
        ("--text-datei", getattr(args, "text_file", None)),
    ]
    if getattr(args, "text_stdin", False):
        sources.append(("--text-stdin", True))
    present = [(n, v) for n, v in sources if v]
    if not present:
        usage_error(args, "genau eine Quelle nötig: "
                          "--text / --text-datei / --text-stdin")
    if len(present) > 1:
        usage_error(args,
                    "nur eine Quelle erlaubt "
                    f"(angegeben: {[n for n, _ in present]})")
    name, _ = present[0]
    if name == "--text":
        return args.text
    if name == "--text-datei":
        from pathlib import Path
        return Path(args.text_file).read_text(encoding="utf-8")
    import sys
    return sys.stdin.read()


def _resolve_topic_id(c, sy: int, period_id: int,
                      topic_id: int | None) -> int:
    """Resolve a missing topicId via GET lesson-topic (single source of truth).

    Shared by `lehrstoff eintragen` and `_submit_topic_entries`: returns the
    given id when present, otherwise the existing row id, or 0 to create
    a new topic row (server creates it on PUT).
    """
    if topic_id is not None:
        return topic_id
    topic = c.get_lesson_topic(period_id, school_year_id=sy)
    pts = topic.get("periodTopics", [])
    if pts and pts[0].get("topic"):
        return pts[0]["topic"]["id"]
    return 0  # Neuanlage: server creates new topic row


def _pt_for_period(pts: list | None, period_id: int) -> dict | None:
    """periodTopics-Element einer Periode finden (null-sicher, WP6).

    Elemente der Liste selbst können JSON null sein; `period` ebenso.
    """
    for pt in pts or []:
        per = (pt or {}).get("period") or {}
        if per.get("id") == period_id:
            return pt or {}
    return None


def _pt_text(pt: dict | None) -> str:
    """Vorhandenen Lehrstoff-Text aus einem periodTopics-Element lesen.

    `topic` kann fehlen oder JSON null sein (PITFALLS) — dann kein Text.
    """
    topic = ((pt or {}).get("topic") or {})
    return topic.get("text") or ""


def _verify_partners(c, sy: int, item: "SubmitItem", entry: dict,
                     pts: list | None, delay: float) -> None:
    """WP6 (#32): Block-Partner nach dem PUT verifizieren, ggf. nachziehen.

    Erwartete Partner = `blockPeriods` des Items + die Periode selbst.
    Gelesen wird per GET lesson-topic (zählt als Call, Pause davor —
    Hintergrund: 2026-10-12 verschluckte der Server Block-Partner
    6236553, obwohl `updated` Erfolg meldete). Partnern ohne Ziel-Text
    zieht ein zweiter PUT nach (topicId aus dem GET, sonst 0 =
    Neuanlage), danach einmalige Re-Verifikation. Ergebnis ins Receipt
    (`verifiedPartners`, `retriedPartners`); bleibt ein Partner ohne
    Text, wird `ok` auf False gesetzt.
    """
    expected = list(dict.fromkeys(
        list(item.block_periods or ()) + [item.period_id]))

    if pts is None:
        _sleep_between(1, delay)
        try:
            data = c.get_lesson_topic(item.period_id, school_year_id=sy)
            pts = data.get("periodTopics") or []
        except Exception as e:
            entry["ok"] = False
            entry["error"] = f"Partner-Verifikation fehlgeschlagen: {e}"
            entry["verifiedPartners"] = [
                {"periodId": pid, "textOk": None} for pid in expected]
            return

    def _check(current_pts: list) -> list[dict]:
        return [{"periodId": pid,
                 "textOk": _pt_text(_pt_for_period(current_pts, pid))
                 == item.text}
                for pid in expected]

    verified = _check(pts)
    missing = [v["periodId"] for v in verified if not v["textOk"]]
    retried: list[dict] = []
    for pid in missing:
        _sleep_between(1, delay)
        pt = _pt_for_period(pts, pid)
        ntid = (((pt or {}).get("topic") or {}).get("id")) or 0
        try:
            c.set_lesson_topic(pid, ntid, item.text, school_year_id=sy)
            retried.append({"periodId": pid, "ok": True})
            print(f"[eintragen] periodId {item.period_id}: Partner {pid} "
                  "hatte den Text nicht — nachgezogen", file=sys.stderr)
        except Exception as e:
            retried.append({"periodId": pid, "ok": False, "error": str(e)})
            print(f"[eintragen] periodId {item.period_id}: Nachzug Partner "
                  f"{pid} fehlgeschlagen: {e}", file=sys.stderr)
    if retried:
        _sleep_between(1, delay)
        try:
            data = c.get_lesson_topic(item.period_id, school_year_id=sy)
            verified = _check(data.get("periodTopics") or [])
        except Exception as e:
            entry.setdefault("warning",
                             f"Re-Verifikation fehlgeschlagen: {e}")
    entry["verifiedPartners"] = verified
    if retried:
        entry["retriedPartners"] = retried
    open_missing = [v["periodId"] for v in verified if not v["textOk"]]
    if open_missing:
        entry["ok"] = False
        entry["error"] = ("Block-Partner ohne Lehrstoff-Text (auch nach "
                          f"Nachzug): {open_missing}")


def _submit_topic_entries(c, sy: int, items: list[dict],
                          delay: float = 1.0,
                          url_fields: bool = False,
                          verify: bool = False,
                          force: bool = False) -> list[dict]:
    """Shared write loop for lehrstoff topic submissions.

    Single source of truth for `offen eintragen`, `offen festtexte`
    (write path): per item, resolve a
    missing topicId via `_resolve_topic_id` (GET lesson-topic; id=0
    creates a new topic row), PUT the topic, sleep `delay` between PUTs
    (rate-limit). With `url_fields`, items may carry classId/start/end/
    date to enrich the result with a lessonDetailsUrl.

    NOTE (url_fields decision, #14): only `offen eintragen` passes
    `url_fields=True`. `festtexte` intentionally does not enrich
    URLs — the pre-refactor code had no URLs there either (no
    regression); `eintragen` remains the single URL producer.

    WP6 (#32), nur mit `verify=True` (offen eintragen; festtexte
    bleibt beim alten Verhalten):
    - Overwrite-Schutz: steht hinter der Periode schon ein anderer
      Text, wird der Eintrag ÜBERSPRUNGEN (Warnung + Diff auf stderr,
      Receipt `skipped`/`reason`); `force=True` (--force) überschreibt.
      Bereits gesetzter identischer Text ist kein Konflikt (`unchanged`,
      kein Write).
    - Partner-Verifikation per `_verify_partners` (Nachzüge zählen als
      Calls, Pause dazwischen) und Logzeile je Aktion auf stderr.
    """
    results: list[dict] = []
    for i, raw in enumerate(items):
        _sleep_between(i, delay)
        try:
            item = SubmitItem.from_dict(raw)
        except KeyError as e:
            results.append({
                "periodId": raw.get("periodId"),
                "ok": False,
                "error": f"malformed item: missing {e}",
            })
            continue
        entry: dict = {"periodId": item.period_id}
        tid = item.topic_id
        pts: list | None = None
        existing_text = ""
        if verify:
            try:
                data = c.get_lesson_topic(item.period_id,
                                          school_year_id=sy)
                pts = data.get("periodTopics") or []
                own = _pt_for_period(pts, item.period_id)
                existing_text = _pt_text(own)
                if tid is None:
                    tid = (((own or {}).get("topic") or {})
                           .get("id")) or 0
            except Exception as e:
                entry["warning"] = f"Vorab-Prüfung fehlgeschlagen: {e}"
        if tid is None:
            try:
                tid = _resolve_topic_id(c, sy, item.period_id, None)
            except Exception as e:
                entry["ok"] = False
                entry["error"] = f"topicId resolution failed: {e}"
                results.append(entry)
                continue
        if verify and existing_text.strip():
            entry["existingText"] = existing_text
            print(f"  vorhanden    : {existing_text!r}", file=sys.stderr)
            print(f"  vorgeschlagen: {item.text!r}", file=sys.stderr)
            if existing_text == item.text:
                entry["ok"] = True
                entry["unchanged"] = True
                print(f"[eintragen] periodId {item.period_id}: Text "
                      "bereits gesetzt — kein Write nötig", file=sys.stderr)
                _verify_partners(c, sy, item, entry, pts, delay)
                results.append(entry)
                continue
            if not force:
                entry["ok"] = False
                entry["skipped"] = True
                entry["reason"] = ("vorhandener Lehrstoff-Text — "
                                   "--force zum Überschreiben")
                print(f"[eintragen] periodId {item.period_id}: "
                      "ÜBERSPRUNGEN — vorhandener Text (--force zum "
                      "Überschreiben)", file=sys.stderr)
                results.append(entry)
                continue
            entry["overwritten"] = True
            print(f"[eintragen] periodId {item.period_id}: --force — "
                  "vorhandener Text wird überschrieben", file=sys.stderr)
        try:
            res = c.set_lesson_topic(
                item.period_id, tid, item.text, school_year_id=sy)
            entry["ok"] = True
            entry["updated"] = [t.get("id") for t in res.get("topics", [])]
            if url_fields:
                ref_date = item.date or (item.start or "")[:10]
                if item.class_id and item.start and item.end:
                    entry["lessonDetailsUrl"] = _lesson_details_url(
                        c.host, item.period_id, item.class_id,
                        item.start, item.end, ref_date,
                    )
        except Exception as e:
            entry["ok"] = False
            entry["error"] = str(e)
            results.append(entry)
            continue
        if verify:
            print(f"[eintragen] periodId {item.period_id}: PUT ok "
                  f"({len(entry['updated'])} topic(s))", file=sys.stderr)
            _verify_partners(c, sy, item, entry, None, delay)
        results.append(entry)
    return results


def _verifiziere_perioden(c, sy: int, periods: list[dict]):
    """WP7 (#33): "wirklich leer" vs. "hat Text" je offener Periode.

    Baustein von `offen verifizieren` und `offen abschliessen`: je
    Periode ein GET lesson-topic. Null-fest über `_pt_for_period`/
    `_pt_text` (periodTopics-Elemente und `topic` können JSON null
    sein). Liefert (wirklich_leer, mit_text) als Summary-Listen.
    """
    wirklich_leer: list[dict] = []
    mit_text: list[dict] = []
    for p in periods:
        per = p.get("period") or {}
        pid = per.get("id")
        summary = _period_summary(p)
        try:
            topic = c.get_lesson_topic(pid, school_year_id=sy)
            text = _pt_text(_pt_for_period(
                topic.get("periodTopics") or [], pid))
            if text:
                summary["topicText"] = text[:80]
                mit_text.append(summary)
            else:
                summary["topicText"] = None
                wirklich_leer.append(summary)
        except Exception as e:
            summary["error"] = str(e)
            wirklich_leer.append(summary)
    return wirklich_leer, mit_text


def _pruefe_absenzen(c, pids: list, delay: float) -> list[dict]:
    """WP7 (#33): Absenzen-Checks je Periode (Pause dazwischen).

    Baustein von `offen pruefen` und `offen abschliessen` (statt der
    Schleife zu kopieren).
    """
    results: list[dict] = []
    for i, pid in enumerate(pids):
        _sleep_between(i, delay)
        entry: dict = {"periodId": pid}
        try:
            res = c.check_absences(pid)
            entry["ok"] = res.get("success", False)
        except Exception as e:
            entry["ok"] = False
            entry["error"] = str(e)
        results.append(entry)
    return results


def _format_search_hit(hit: dict) -> str:
    res = hit.get("resource") or {}
    line = (
        f"{hit.get('type', '?'):>8}  id={res.get('id'):>6}  "
        f"{res.get('shortName', ''):12} "
        f"{res.get('displayName') or res.get('longName', '')}"
    )
    if hit.get("searchNote"):
        line += f"  [{hit['searchNote']}]"
    if hit.get("current") is False:
        year = hit.get("schoolYear") or {}
        line += (f"  [SJ {year.get('name', '?')} (id {year.get('id', '?')})"
                 f" — NICHT AKTUELL]")
    return line


def _annotate_search_hits(hits: list[dict], c: Client,
                          school_year_id: int, current_id: int) -> list[dict]:
    """Additive annotation for fallback/multi-year search output.

    Adds `schoolYear: {id, name}` + `current: bool` to each hit (shallow
    copies — server payload untouched). The default single-year path
    does NOT call this, so its output is byte-identical to before.
    """
    label = c.schoolyear_label(school_year_id)
    out = []
    for h in hits:
        h = dict(h)
        h["schoolYear"] = {"id": school_year_id, "name": label}
        h["current"] = (school_year_id == current_id)
        out.append(h)
    return out


