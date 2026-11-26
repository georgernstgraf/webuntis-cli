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

Datums-Quellen (readme/ordner/semesterplan/stoff) matchen den EXAKTEN
Termintag — ihre Daten sind Unterrichtsdaten, keine Commit-Daten. Nur
der Git-Kandidat bleibt im ±10/±30-Fenster (Commits können nachgeführt
sein).
"""

from __future__ import annotations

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

    Zwei Formate: Datums-Überschriften (`## YYYY-MM-DD …` mit Bullets
    darunter) und `- YYYY-MM-DD: text`-Aufgaben-Bullets (auch unter
    einer `## Aufgaben`-Überschrift). Je Treffer Text + Datei/Zeile als
    Evidence.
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
        (relevant if commit_relevance(ci) >= 0 else excluded).append(ci)
    return relevant, excluded
