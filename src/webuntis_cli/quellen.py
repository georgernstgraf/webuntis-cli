"""Lehrstoff-Textquellen jenseits der Git-Commits (Issue #31, WP1+WP2).

Sammelt strukturierte Kandidaten (`{source, text, evidence}`) aus den
Dateien der gemappten GRG-*-Fach-Repos und bewertet Git-Commits nach
Relevanz. Alle Funktionen sind rein lesend und nehmen den Repos-Root
als Parameter (Tests bauen synthetische Fixture-Repos in tmp_path,
NIEMALS echte ~/repos/georgernstgraf/GRG-*-Repos lesen).

Quellen-Priorität (nach fixed/event/supplier/exam, vor git):
1. `readme`        — Kohorten-README-DatumsTabellen (`<klasse>/README.md`,
                     Überschriften `## YYYY-MM-DD …` mit Aufgabenlisten
                     darunter sowie `- YYYY-MM-DD: …`-Aufgaben-Bullets)
2. `ordner`        — Datumsordner mit Unterrichtsmaterial
                     (`<klasse>/YYYY-MM-DD*/`)
3. `semesterplan`  — `lehrplan/**/*semesterplan*.md`, Zeile mit dem
                     Block-Datum
4. `stoff`         — `*.stoff.md`-Stoffabgrenzungen (Muster generisch:
                     jede solche Datei ist eine Stoffabgrenzung), wenn
                     ihr `datum:`-Frontmatter das Block-Datum trägt
5. `untis`         — WebUntis `lessonInfo`/`lessonText`-Modulmarker aus
                     der Perioden-Payload (schwächster Kandidat)

Nicht in dieser Datei erzeugt, aber als Quellen-Name hier verankert:
`exam` (Prüfungstermin, Typ EXAM im Klassen-Stundenplan — Textmuster
`EXAM_TEXT_PREFIX + " <Fach>"`, gebaut in `cmd_offen_vorschlag`).

WP4 (#34) — `parallel`: Parallelklassen-Lockstep. Bleibt ein Block
ohne eigenen Befund, liefert eine Parallelklasse derselben Lockstep-
Gruppe (deklarative Tabelle `parallelklassen.json`, siehe unten) an
einem ausgerichteten Termin ihren besten Kandidaten als
Parallel-Kandidat; Loader (`load_lockstep_tabelle`) und Matching
(`parallel_candidate`) sind ebenfalls hier verankert.

Datums-Quellen (readme/ordner/semesterplan/stoff) matchen den EXAKTEN
Termintag — ihre Daten sind Unterrichtsdaten, keine Commit-Daten. Nur
der Git-Kandidat bleibt im ±10/±30-Fenster (Commits können nachgeführt
sein).
"""

from __future__ import annotations

import json
import os
import re
from datetime import date
from pathlib import Path

from webuntis_cli.gitlog import REPOS_ROOT, CommitInfo
from webuntis_cli.gitlog import resolve_class_folders_for_date

# Quellen-Namen als Konstanten (Single Source für Kandidaten-Erzeugung
# und Konsumenten wie das fill-open-periods-Skill).
SOURCE_FIXED = "fixed"
SOURCE_EVENT = "event"
SOURCE_SUPPLIER = "supplier"
SOURCE_EXAM = "exam"
SOURCE_README = "readme"
SOURCE_ORDNER = "ordner"
SOURCE_SEMESTERPLAN = "semesterplan"
SOURCE_STOFF = "stoff"
SOURCE_GIT = "git"
SOURCE_UNTIS = "untis"
SOURCE_DUMMY = "dummy"
SOURCE_SKIPPED = "skipped"

MAX_CANDIDATE_TEXT = 240

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
_BULLET_RE = re.compile(r"^[-*+]\s+(.*)$")
_PATH_DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}")
# Pipe-Tabellen-Zeile, deren ERSTE Zelle ein ISO-Datum ist (Fix #29):
# `| 2026-11-06 | … | …` — fuehrender `|` optional, `|` nach der
# Datumzelle Pflicht (eine nackte `2026-11-06 …`-Zeile ist keine Tabelle).
_TABLE_ROW_RE = re.compile(r"^\s*\|?\s*(\d{4}-\d{2}-\d{2})\s*\|(.*)$")

# WP2 — Commit-Relevanz aus Pfaden. Abwerten: Prüf-/Verwaltungsdateien
# und Archive; aufwerten: Unterrichtsmaterial, Aufgaben, README-Listen
# und Datumsordner (case-insensitive). -T-Companion-Repos werden über
# die Datei-Pfad-Komponente bzw. den Repo-Namen abgewertet (die Commits
# kommen über get_commits_for_class mit repo_filter — filtern nach
# Repo-Name allein greift deshalb nicht immer).
LOW_FILE_TOKENS = ("grading.md", "_email.json", "noten.tsv")
LOW_DIR_NAMES = ("archiv",)
LOW_DIR_PREFIXES = ("sj",)
HIGH_FILE_NAMES = ("lesson.html", "aufgabe.md")
HIGH_DIR_NAMES = ("unterricht",)
HIGH_FILE_PREFIXES = ("readme",)
SCORE_STEP = 2


def _clean(text: str) -> str:
    """Markdown-Rauschen (Tabelle, Emphasis, Links) aus Kandidaten-Text."""
    t = text.strip()
    t = t.strip("|")
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"\[(.+?)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip()


def _cand(source: str, text: str, evidence: str) -> dict:
    return {"source": source, "text": _clean(text)[:MAX_CANDIDATE_TEXT],
            "evidence": evidence}


def readme_candidates(repo_path: Path, folders: list[str],
                      when: date) -> list[dict]:
    """Kandidaten aus `<klasse>/README.md`-Datumstabellen (Quelle 1).

    Drei Formate: Datums-Überschriften (`## YYYY-MM-DD …` mit Bullets
    darunter), `- YYYY-MM-DD: text`-Aufgaben-Bullets (auch unter einer
    `## Aufgaben`-Überschrift) und Pipe-Tabellen-Zeilen, deren erste
    Zelle das Datum trägt (`| 2026-11-06 | Thema | Aufgabe |`; Text =
    Zellen ab der zweiten, mit „ — " zusammengefügt). Je Treffer Text
    + Datei/Zeile als Evidence.
    """
    iso = when.isoformat()
    out: list[dict] = []
    for folder in folders:
        base = folder.rstrip("/")
        readme = repo_path / base / "README.md"
        if not readme.is_file():
            continue
        try:
            lines = readme.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        rel = f"{repo_path.name}/{base}/README.md"
        for i, line in enumerate(lines):
            hm = _HEADING_RE.match(line)
            if hm:
                dm = _DATE_RE.search(hm.group(2))
                if not dm or dm.group(1) != iso:
                    continue
                # Bullets bis zur nächsten Überschrift sammeln
                heading_rest = _DATE_RE.sub("", hm.group(2)).strip(" :_-")
                bullets: list[str] = []
                for follow in lines[i + 1:]:
                    if _HEADING_RE.match(follow):
                        break
                    bm = _BULLET_RE.match(follow.strip())
                    if bm:
                        bullets.append(_clean(bm.group(1)))
                text = "; ".join(b for b in bullets if b) or heading_rest
                if text:
                    out.append(_cand(
                        SOURCE_README, text,
                        f"{rel}:{i + 1} (Überschrift „{hm.group(2)}“)"))
                continue
            bm = _BULLET_RE.match(line.strip())
            if bm:
                dm = _DATE_RE.match(bm.group(1))
                if not dm or dm.group(1) != iso:
                    continue
                rest = bm.group(1)[len(iso):].lstrip(": \t-_")
                # Fortsetzungszeilen (mehrzeilige Aufgaben-Bullets)
                cont: list[str] = []
                for follow in lines[i + 1:]:
                    f = follow.strip()
                    if not f or _HEADING_RE.match(follow) \
                            or _BULLET_RE.match(f):
                        break
                    cont.append(_clean(f))
                if cont:
                    rest = f"{rest} {' '.join(cont)}"
                out.append(_cand(
                    SOURCE_README, rest,
                    f"{rel}:{i + 1} (Aufgaben-Bullet {iso})"))
                continue
            tm = _TABLE_ROW_RE.match(line.strip())
            if tm and tm.group(1) == iso:
                cells = [c.strip() for c in tm.group(2).split("|")]
                text = " — ".join(c for c in cells if c)
                if text:
                    out.append(_cand(
                        SOURCE_README, text,
                        f"{rel}:{i + 1} (Tabellen-Zeile {iso})"))
    return out


def date_folder_candidates(repo_path: Path, folders: list[str],
                           when: date) -> list[dict]:
    """Kandidaten aus Datumsordnern `<klasse>/YYYY-MM-DD*/` (Quelle 2).

    Text aus dem Ordnernamen (Datum-Präfix abgezogen); Evidence: Pfad.
    """
    iso = when.isoformat()
    out: list[dict] = []
    for folder in folders:
        base = repo_path / folder.rstrip("/")
        if not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            if not child.is_dir() or not child.name.startswith(iso):
                continue
            title = child.name[len(iso):].strip("_- ")
            out.append(_cand(
                SOURCE_ORDNER, title or child.name,
                f"{repo_path.name}/{base.name}/{child.name}/"))
    return out


def semesterplan_candidates(repo_path: Path, when: date) -> list[dict]:
    """Kandidaten aus Semesterplänen mit Block-Datum in der Zeile (Quelle 3)."""
    iso = when.isoformat()
    plans: set[Path] = set()
    plans.update(repo_path.glob("lehrplan/**/*semesterplan*.md"))
    plans.update(repo_path.glob("*/semesterplan*.md"))
    out: list[dict] = []
    for plan in sorted(plans):
        if not plan.is_file():
            continue
        try:
            lines = plan.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        rel = f"{repo_path.name}/{plan.relative_to(repo_path)}"
        for i, line in enumerate(lines):
            if iso not in line:
                continue
            out.append(_cand(
                SOURCE_SEMESTERPLAN, _clean(line),
                f"{rel}:{i + 1} (Zeile mit {iso})"))
    return out


def stoff_candidates(repo_path: Path, when: date) -> list[dict]:
    """Kandidaten aus `*.stoff.md`-Stoffabgrenzungen (Quelle 4).

    Generisches Muster: jede `*.stoff.md` im Fach-Repo (praktisch im
    `-T`-Companion) ist eine Stoffabgrenzung; Kandidat, wenn ihr
    `datum:`-Frontmatter das Block-Datum trägt. Text aus `description`.
    """
    iso = when.isoformat()
    out: list[dict] = []
    for p in sorted(repo_path.rglob("*.stoff.md")):
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        meta = _frontmatter(lines)
        if meta.get("datum") != iso:
            continue
        text = meta.get("description") or meta.get("title") or p.stem
        rel = f"{repo_path.name}/{p.relative_to(repo_path)}"
        out.append(_cand(SOURCE_STOFF, text, rel))
    return out


def _frontmatter(lines: list[str]) -> dict[str, str]:
    """Sehr kleines Frontmatter-Lesen (Zeilen `key: value`, nur String)."""
    if not lines or lines[0].strip() != "---":
        return {}
    meta: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if not m:
            continue
        val = m.group(2).strip().strip('"')
        meta[m.group(1)] = val
    return meta


def untis_marker(raw_period: dict) -> str | None:
    """WebUntis-Modulmarker aus der Perioden-Payload (Quelle 5, am
    schwächsten).

    Felder können fehlen ODER JSON `null` sein (PITFALLS) — deshalb
    `or`-Ketten statt `dict.get(k, default)` allein.
    """
    raw = raw_period or {}
    per = raw.get("period") or {}
    for key in ("lessonInfo", "lessonText"):
        val = per.get(key) or raw.get(key)
        if val and str(val).strip():
            return str(val).strip()
    return None


def collect_repo_candidates(cls: str, when: date, repos: list[str],
                            root: Path = REPOS_ROOT) -> list[dict]:
    """Alle Repo-Datei-Kandidaten je Block, geordnet nach Priorität
    (readme → ordner → semesterplan → stoff)."""
    folders = resolve_class_folders_for_date(cls, when)
    out: list[dict] = []
    for name in repos:
        repo_path = root / name
        if not repo_path.is_dir():
            continue
        out += readme_candidates(repo_path, folders, when)
        out += date_folder_candidates(repo_path, folders, when)
        out += semesterplan_candidates(repo_path, when)
        out += stoff_candidates(repo_path, when)
    return out


def _is_low_path(path: str) -> bool:
    parts = [p for p in path.replace("\\", "/").split("/") if p]
    if not parts:
        return False
    base = parts[-1].lower()
    if any(t in base for t in LOW_FILE_TOKENS):
        return True
    return any(p.lower() in LOW_DIR_NAMES
               or p.lower().startswith(LOW_DIR_PREFIXES) for p in parts[:-1])


def _is_high_path(path: str) -> bool:
    parts = [p for p in path.replace("\\", "/").split("/") if p]
    if not parts:
        return False
    base = parts[-1].lower()
    if base in HIGH_FILE_NAMES or base.startswith(HIGH_FILE_PREFIXES):
        return True
    if any(_PATH_DATE_PREFIX.match(p) for p in parts):
        return True
    return any(p.lower() in HIGH_DIR_NAMES for p in parts[:-1])


def commit_relevance(ci: CommitInfo) -> int:
    """Relevanz-Score je Commit aus den Datei-Pfaden (WP2).

    ≥ 0 = relevant (in den Default-Vorschlag), < 0 = irrelevanter
    Verwaltungs-/Archiv-Commit (fliegt raus, zählt als Evidence).

    Die Relevanz-ENTSCHEIDUNG trifft `commit_relevant` — dort gilt
    zusätzlich die Veto-Regel für gemischte Commits (Review-Fix #29);
    deshalb niemals direkt gegen den Roh-Score entscheiden.
    """
    score = 0
    if ci.repo.upper().endswith("-T"):
        score -= SCORE_STEP
    for f in ci.files:
        if _is_low_path(f):
            score -= SCORE_STEP
        elif _is_high_path(f):
            score += SCORE_STEP
    return score


def commit_relevant(ci: CommitInfo) -> bool:
    """Relevanz-Entscheidung je Commit (WP2 + Veto-Regel, Review-Fix #29).

    Score ≥ 0 gilt als relevant — AUSSER bei der Veto-Regel: Berührt
    der Commit mindestens einen abwertenden Pfad (`grading.md`,
    `*_email.json`, `noten.tsv`, `archiv/`, `SJ*`) UND der Gesamt-Score
    bleibt ≤ 0 (gemischter Commit: `grading.md` UND `lesson.html`
    heben sich rechnerisch auf), wird er als irrelevant eingestuft —
    kein Grading-/Archiv-Commit rutscht in den Default-Vorschlag
    (WP2-DoD). Reine Content-Commits ohne abwertenden Pfad bleiben
    auch bei Score 0 relevant; `split_relevant(alle=True)` übersteht
    das Veto (Debug-Ausnahme `--alle-commits`).
    """
    score = commit_relevance(ci)
    if score > 0:
        return True
    return not any(_is_low_path(f) for f in ci.files)


def split_relevant(commits: list[CommitInfo],
                   alle: bool = False) -> tuple[list[CommitInfo],
                                               list[CommitInfo]]:
    """Partition nach Relevanz; `alle=True` (Debug `--alle-commits`)
    deaktiviert den Filter (alles gilt als relevant)."""
    if alle:
        return list(commits), []
    relevant: list[CommitInfo] = []
    excluded: list[CommitInfo] = []
    for ci in commits:
        (relevant if commit_relevant(ci) else excluded).append(ci)
    return relevant, excluded


# ---------------------------------------------------------------------------
# WP4 (#34) — Parallelklassen-Lockstep: deklarative Parallel-Tabelle
# ---------------------------------------------------------------------------
# Wenn ein Block ohne eigenen Text-Befund bleibt, aber eine Parallelklasse
# derselben Lockstep-Gruppe an einem ausgerichteten Termin einen Text hat,
# wird deren bester Kandidat als Quelle `parallel` übernommen (Bestätigung
# bleibt Pflicht).

SOURCE_PARALLEL = "parallel"

# Toleranz in Tagen: |Gruppendatum-Differenz| <= Toleranz gilt als
# ausgerichteter Termin (fängt die 3-4-Tage-Schwankbreite der PMM-Kohorten).
LOCKSTEP_TOLERANZ = 2

# Umgebungsvariable für Tabellen-Override (Tests/Skill; Flag
# --parallel-tabelle gewinnt weiter vor ihr).
LOCKSTEP_ENV = "WEBUNTIS_PARALLELKLASSEN"

# Mitgelieferte Tabelle (im Paket, damit das CLI sie immer dabei hat).
DEFAULT_PARALLEL_TABLE = Path(__file__).with_name("parallelklassen.json")

# Eigene Befunde, die die Parallelklasse verdrängen: Blocktyp-Texte
# (fixed/event/supplier/exam) und eigene Datums-Quellen schlagen die
# Fremdklasse immer.
PARALLEL_BLOCKING = frozenset({
    SOURCE_FIXED, SOURCE_EVENT, SOURCE_SUPPLIER, SOURCE_EXAM,
    SOURCE_README, SOURCE_ORDNER, SOURCE_SEMESTERPLAN, SOURCE_STOFF,
})

# Quellen, deren Text auf eine Parallelklasse übertragbar ist —
# Lehrstoff-Inhalte samt Prüfungs- und Git-Befund. Blocktyp-Texte
# (Supplierung/EVENT/Festtext) beschreiben den Block der FREMDEN Klasse
# und sind nicht übertragbar.
PARALLEL_TRANSFER = frozenset({
    SOURCE_README, SOURCE_ORDNER, SOURCE_SEMESTERPLAN, SOURCE_STOFF,
    SOURCE_EXAM, SOURCE_GIT,
})


def _member_key(key: str) -> tuple[str, str | None]:
    """Tabellen-Mitglied 'KLASSE' oder 'KLASSE/FACHSUFFIX' (PMMx/PMMy)
    -> (Klassenstamm upper, Fach-Suffix upper oder None)."""
    k = key.strip()
    if "/" in k:
        cls, fach = k.split("/", 1)
        return cls.strip().upper(), fach.strip().upper()
    return k.upper(), None


class LockstepTabelle:
    """Geladene Parallelklassen-Tabelle.

    `gruppen` enthält je Gruppe `name`, `fach` (optionaler Fach-Präfix)
    und `mitglieder` als {(Klasse, Fach-Suffix|None): Offset}. Offset =
    wie viele Tage die Klasse der Gruppe hinterherhinkt (wirksames
    Gruppendatum = Termin - Offset); `toleranz` fasst Rest-Abweichungen.
    """

    def __init__(self, gruppen: list[dict],
                 toleranz: int = LOCKSTEP_TOLERANZ,
                 pfad: Path | None = None):
        self.gruppen = gruppen
        self.toleranz = toleranz
        self.pfad = pfad

    def gruppe_fuer(self, cls: str | None,
                    subj: str | None) -> tuple[dict, int] | None:
        """Gruppe + Offset für einen Block (Klasse, Fach) — sonst None.

        Klassen werden exakt (case-insensitiv) verglichen, das Fach der
        Gruppe bzw. des Mitglieds als Präfix (POS1 → POS, PMMx → PMMx).
        """
        cu = (cls or "").strip().upper()
        su = (subj or "").strip().upper()
        for g in self.gruppen:
            fach = g["fach"]
            if fach and not su.startswith(fach):
                continue
            for (mk, mf), off in g["mitglieder"].items():
                if mk != cu:
                    continue
                if mf and not su.startswith(mf):
                    continue
                return g, off
        return None


def _validate_lockstep(data, pfad: Path) -> LockstepTabelle:
    """Schema-Prüfung: {gruppen: [{name, klassen[>=2], fach?,
    offsetTage?}], toleranzTage?} — Fehler als ValueError (deutsch)."""
    if not isinstance(data, dict):
        raise ValueError(f"{pfad}: oberste Ebene muss ein Objekt sein")
    raw = data.get("gruppen")
    if not isinstance(raw, list):
        raise ValueError(f"{pfad}: 'gruppen' (Liste) fehlt")
    toleranz = data.get("toleranzTage", LOCKSTEP_TOLERANZ)
    if isinstance(toleranz, bool) or not isinstance(toleranz, int) \
            or toleranz < 0:
        raise ValueError(f"{pfad}: 'toleranzTage' muss nicht-negativer "
                         "Integer sein")
    gruppen: list[dict] = []
    gesehen: dict[tuple[str, str | None], str] = {}
    for g in raw:
        if not isinstance(g, dict):
            raise ValueError(f"{pfad}: Gruppen-Eintrag muss ein Objekt sein")
        name = g.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{pfad}: Gruppe ohne 'name'")
        klassen = g.get("klassen")
        if not isinstance(klassen, list) or len(klassen) < 2 or not all(
                isinstance(k, str) and k.strip() for k in klassen):
            raise ValueError(f"{pfad}: Gruppe {name!r} braucht 'klassen' "
                             "als Liste mit mindestens 2 Klassennamen")
        fach = g.get("fach")
        if fach is not None and (not isinstance(fach, str)
                                 or not fach.strip()):
            raise ValueError(f"{pfad}: Gruppe {name!r}: 'fach' muss ein "
                             "nicht-leerer String sein")
        offs = g.get("offsetTage", {})
        if not isinstance(offs, dict):
            raise ValueError(f"{pfad}: Gruppe {name!r}: 'offsetTage' muss "
                             "ein Objekt sein")
        mitglieder: dict[tuple[str, str | None], int] = {}
        for k in klassen:
            mk = _member_key(k)
            vor = gesehen.get(mk)
            # Dieselbe Klasse darf in mehreren Gruppen stecken (POS + WMC),
            # nur im selben Fach wäre der erste Treffer mehrdeutig.
            if vor is not None and vor[1] == (fach or "").upper():
                raise ValueError(f"{pfad}: Mitglied {k!r} steckt mehrfach "
                                 f"im Fach '{vor[1] or '?'}' "
                                 f"({vor[0]!r} und {name!r})")
            gesehen[mk] = (name, (fach or "").upper())
            mitglieder[mk] = 0
        for k, v in offs.items():
            mk = _member_key(str(k))
            if mk not in mitglieder:
                raise ValueError(f"{pfad}: Gruppe {name!r}: offsetTage-"
                                 f"Schlüssel {k!r} ist kein Gruppen-Mitglied")
            if isinstance(v, bool) or not isinstance(v, int):
                raise ValueError(f"{pfad}: Gruppe {name!r}: offsetTage-"
                                 f"Wert für {k!r} muss Integer sein")
            mitglieder[mk] = v
        gruppen.append({"name": name.strip(), "fach": (fach or "").upper(),
                        "mitglieder": mitglieder})
    return LockstepTabelle(gruppen, toleranz=toleranz, pfad=pfad)


def load_lockstep_tabelle(pfad: str | Path | None = None) -> LockstepTabelle:
    """Parallelklassen-Tabelle laden (JSON).

    Auflösung: Flag `pfad` > Umgebungsvariable `LOCKSTEP_ENV` >
    mitgelieferte `DEFAULT_PARALLEL_TABLE`. Fehlt nur die Default-Tabelle,
    entsteht eine leere Tabelle (Verhalten wie vor WP4); ein explizit
    angegebener fehlender/ungültiger Pfad wirft (FileNotFoundError /
    ValueError) — im CLI als Usage-Fehler.
    """
    ist_default = pfad is None and LOCKSTEP_ENV not in os.environ
    if pfad is None:
        pfad = os.environ.get(LOCKSTEP_ENV, DEFAULT_PARALLEL_TABLE)
    p = Path(pfad)
    if not p.is_file():
        if ist_default:
            return LockstepTabelle([], pfad=p)
        raise FileNotFoundError(
            f"Parallelklassen-Tabelle nicht gefunden: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ValueError(f"{p}: ungültige Parallelklassen-Tabelle: "
                         f"{e}") from None
    return _validate_lockstep(data, p)


def parallel_candidate(tabelle: LockstepTabelle | None, cls: str | None,
                       subj: str | None, when_iso: str,
                       funde: list[tuple]) -> dict | None:
    """Bester Parallel-Kandidat für einen Block ohne eigenen Befund (WP4).

    `funde` sind die Befund-Blöcke dieses Laufs als
    (Klasse, Fach, Datum, bester Kandidat) — nur Kandidaten aus
    `PARALLEL_TRANSFER` gelten als Quelle. Gesucht wird eine andere
    Klasse derselben Lockstep-Gruppe, deren wirksames Gruppendatum
    (Termin - eigener Offset) dem des Blocks innerhalb der Toleranz
    entspricht — der Offset wirkt dabei automatisch in beiden
    Richtungen (voraus wie hinterher). Nächster Treffer gewinnt;
    Evidence: Klasse + Datum + deren Quelle/Zeilenbezug.
    """
    if tabelle is None or not tabelle.gruppen:
        return None
    try:
        when = date.fromisoformat(when_iso)
    except (TypeError, ValueError):
        return None
    match = tabelle.gruppe_fuer(cls, subj)
    if match is None:
        return None
    gruppe, own_off = match
    own_ref = when.toordinal() - own_off
    best: tuple[int, str, str, dict] | None = None
    for k2, f2, d2, cand in funde:
        if not cand or not cand.get("text"):
            continue
        if cand.get("source") not in PARALLEL_TRANSFER:
            continue
        m2 = tabelle.gruppe_fuer(k2, f2)
        if m2 is None or m2[0] is not gruppe:
            continue
        if (k2 or "").strip().upper() == (cls or "").strip().upper() \
                and (f2 or "").strip().upper() == \
                (subj or "").strip().upper():
            continue  # eigener Klassenstamm + eigenes Fach
        try:
            d2d = date.fromisoformat(d2)
        except (TypeError, ValueError):
            continue
        delta = abs(d2d.toordinal() - m2[1] - own_ref)
        if delta > tabelle.toleranz:
            continue
        if best is None or delta < best[0]:
            best = (delta, k2, d2, cand)
    if best is None:
        return None
    _, k2, d2, cand = best
    dotted = date.fromisoformat(d2).strftime("%d.%m.")
    evidence = (f"Quelle: {k2} {dotted}, {cand.get('source')}: "
                f"{cand.get('evidence', '')}")
    return {"source": SOURCE_PARALLEL, "text": cand["text"],
            "evidence": evidence}
