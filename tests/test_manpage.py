"""Man page drift test: man/wu.1 must document the full CLI surface.

No network, no live data. The test derives the command/option inventory
straight from the argparse wiring in src/webuntis_cli/cli*.py
(every add_parser/add_argument literal) and asserts each appears in
man/wu.1. Adding a command or flag without documenting it fails the
suite. A groff render check (skipped when groff is missing) guards the
markup itself.
"""

import re
import shutil
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MAN = REPO / "man" / "wu.1"
SRC = REPO / "src" / "webuntis_cli"


def _cli_sources() -> str:
    return "\n".join(
        (SRC / name).read_text(encoding="utf-8")
        for name in ("cli.py", "cli_common.py")
    )


def _subcommands() -> set[str]:
    src = _cli_sources()
    names = set(re.findall(r'add_parser\(\s*"([a-z][a-z-]*)"', src))
    # top-level commands must all be present (guards renames, too)
    assert {"klasse", "lesson", "student", "lehrer", "offen",
            "raum", "intern"} <= names
    return names


def _long_options() -> set[str]:
    src = _cli_sources()
    flags = set(re.findall(r'add_argument\(\s*"(--[a-z0-9-]+)"', src))
    assert {"--json", "--testlauf", "--ausfuehren",
            "--schuljahr-id"} <= flags
    return flags


def _man_text() -> str:
    text = MAN.read_text(encoding="utf-8")
    # groff escapes every literal dash as \- : normalize back
    return text.replace("\\-", "-")


def test_manpage_exists():
    assert MAN.is_file(), "man/wu.1 fehlt"


def test_manpage_covers_all_subcommands():
    text = _man_text()
    missing = [c for c in sorted(_subcommands())
               if not re.search(rf"\b{re.escape(c)}\b", text)]
    assert not missing, f"nicht in man/wu.1 dokumentiert: {missing}"


def test_manpage_covers_all_options():
    text = _man_text()
    missing = [f for f in sorted(_long_options())
               if f not in text]
    assert not missing, f"nicht in man/wu.1 dokumentiert: {missing}"


def test_manpage_renders_with_groff():
    if shutil.which("groff") is None:
        import pytest
        pytest.skip("groff nicht installiert")
    proc = subprocess.run(
        ["groff", "-man", "-Tutf8", str(MAN)],
        capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, f"groff rc={proc.returncode}: {proc.stderr}"
    assert not proc.stderr.strip(), f"groff-Warnungen: {proc.stderr}"
    assert "wu" in proc.stdout.lower()


# --- WP8 (#35): Qualitaets-Assertions ueber reine Existenz hinaus ---

def _offen_subcommands() -> set[str]:
    """offen-Unterbefehle aus der Verdrahtung abgeleitet (off_sub.add_parser)."""
    src = (SRC / "cli.py").read_text(encoding="utf-8")
    names = set(re.findall(r'off_sub\.add_parser\(\s*"([a-z-]+)"', src))
    assert names, "offen-Unterbefehle nicht in cli.py gefunden"
    return names


def _offen_section() -> str:
    """Man-Text des .SS-Abschnitts `offen` (bis zum naechsten .SS)."""
    text = _man_text()
    m = re.search(r"^\.SS offen\b.*?$(.*?)(?=^\.SS |\Z)", text,
                  re.MULTILINE | re.DOTALL)
    assert m, "Abschnitt .SS offen fehlt in man/wu.1"
    return m.group(1)


def test_manpage_offen_section_covers_all_subcommands():
    section = _offen_section()
    fehlen = [c for c in sorted(_offen_subcommands()) if c not in section]
    assert not fehlen, f"nicht im offen-Abschnitt dokumentiert: {fehlen}"


def test_manpage_offen_section_covers_own_flags():
    # offen-eigene Flags (aus den off_*-add_argument-Literalen bzw.
    # _add_vorrat); generische Flags (--json, --von/--bis, ...) deckt
    # test_manpage_covers_all_options ab.
    section = _offen_section()
    flags = ["--alle-commits", "--tabelle", "--edit", "--ausgabe",
             "--parallel-tabelle", "--nur", "--force", "--ersetzen",
             "--seit", "--neu"]
    fehlen = [f for f in flags if f not in section]
    assert not fehlen, f"nicht im offen-Abschnitt dokumentiert: {fehlen}"


def test_manpage_documents_offen_concepts():
    # Kernbegriffe der Workflows #31-#34 muessen im Man-Text erklaert
    # sein (Vorkommen genuegt — keine Struktur-Assertions).
    text = _man_text()
    begriffe = ["candidates", "evidence", "kind",
                "regular|exam|additional|event|supplier",
                "parallel", "parallelklassen.json",
                "WEBUNTIS_PARALLELKLASSEN",
                "verifiedPartners", "retriedPartners",
                "existingText", "unchanged", "overwritten", "skipped",
                "PLF/Test", "abschliessen", "offen-seit.json"]
    fehlen = [b for b in begriffe if b not in text]
    assert not fehlen, f"nicht in man/wu.1 erklaert: {fehlen}"


def test_manpage_source_priority_order():
    # Quellen-Prioritaet in Code-Reihenfolge dokumentiert (#31/#32/#34):
    # fixed -> event -> supplier -> exam -> readme -> ordner ->
    # semesterplan -> stoff -> parallel -> git -> untis (dummy/skipped).
    # Je Quellbegriff zaehlt die Listennummer des letzten "(n) "-Markers
    # davor (Begriffe koennen auf Folgzeilen stehen).
    section = _offen_section()
    quellen = ["Festtext", "EVENT", "Supplierung", "EXAM", "README",
               "Datumsordner", "Semesterplaene", ".stoff.md", "parallel",
               "Git-Verlauf", "Modulmarker"]
    marker = [(m.start(), int(m.group(1)))
              for m in re.finditer(r"(?<!\S)\((\d)\) ", section)]
    positionen = []
    ab = 0
    for q in quellen:
        pos = section.find(q, ab)
        assert pos >= 0, f"Quelle {q!r} fehlt im offen-Abschnitt"
        vorher = [n for p, n in marker if p <= pos]
        assert vorher, f"Quelle {q!r} ohne Listennummer im offen-Abschnitt"
        positionen.append(vorher[-1])
        ab = pos
    # readme/ordner/semesterplan/stoff teilen sich als eine Quelle-
    # Gruppe die Nummer 5 — erwartet: 1,2,3,4, dann 4x die 5, dann
    # parallel/git/untis als 6/7/8.
    assert positionen == [1, 2, 3, 4, 5, 5, 5, 5, 6, 7, 8], (
        f"Quellen-Prioritaet falsch dokumentiert (Code-Reihenfolge "
        f"fixed/event/supplier/exam/readme/ordner/semesterplan/stoff/"
        f"parallel/git/untis): {list(zip(quellen, positionen))}"
    )
