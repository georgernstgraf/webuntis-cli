"""OKF-Bundle-Check: docs/ai muss den Skill-Checker bestehen (#30).

Der Checker lebt in der Skill-Ablage (opencode-helpers,
skills/knowledge-persistence/scripts/okf-check) und wird NICHT in dieses
Repo vendored — fehlt er, skippt der Test sichtbar (siehe
georgernstgraf/opencode-helpers#141). LOCAL.md ist gitignored und fehlt
dem frischen Clone; der Checker toleriert das über `--allow-missing`
(Amenderung in opencode-helpers#141) — auf Maschinen mit LOCAL.md wird
die Datei normal geprüft.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BUNDLE = REPO_ROOT / "docs" / "ai"
CHECKER_REL = Path("knowledge-persistence") / "scripts" / "okf-check"


def _find_checker() -> Path | None:
    """Checker über $OPENCODE_SKILLS_DIR oder die Skill-Ablage finden."""
    candidates = []
    skills_dir = os.environ.get("OPENCODE_SKILLS_DIR")
    if skills_dir:
        candidates.append(Path(skills_dir) / CHECKER_REL)
    candidates.append(
        Path.home() / ".config" / "opencode" / "skills" / CHECKER_REL
    )
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def test_okf_bundle_passes_skill_checker():
    checker = _find_checker()
    if checker is None:
        pytest.skip(
            "okf-check nicht gefunden (OPENCODE_SKILLS_DIR / "
            "~/.config/opencode/skills) — siehe "
            "georgernstgraf/opencode-helpers#141"
        )
    result = subprocess.run(
        [
            "python3",
            str(checker),
            "--root",
            str(BUNDLE),
            # LOCAL.md ist gitignored — im frischen Clone fehlt es, im
            # index.md bleibt der Link; der Checker meldet das nur als
            # LOCAL-Info (kein Error, keine Warnung). Auf Maschinen mit
            # lokalem LOCAL.md wird es normal geprüft.
            "--allow-missing",
            "LOCAL.md",
            # Bundle hat kein hosts/ — ohne das Flag meldet der Checker
            # den übersprungenen Placement-Lint als Warnung.
            "--no-placement-lint",
        ],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )
    assert result.returncode == 0, (
        f"okf-check fehlgeschlagen (exit {result.returncode})\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert "0 warning(s)" in result.stdout, f"Checker-Warnung: {result.stdout}"
    assert "ERROR" not in result.stdout and "WARN" not in result.stdout


def test_tracked_concepts_have_frontmatter():
    """Alle getrackten docs/ai-Dateien tragen Envelope mit nicht-leerem type."""
    tracked = subprocess.run(
        ["git", "ls-files", "docs/ai"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=True,
    ).stdout.splitlines()
    tracked = [line for line in tracked if line.endswith(".md")]
    assert tracked, "git ls-files docs/ai lieferte nichts"
    reserved = {"index.md", "log.md"}
    for rel in tracked:
        path = REPO_ROOT / rel
        lines = path.read_text(encoding="utf-8").splitlines()
        if Path(rel).name in reserved:
            continue  # Reserved Files: index nur okf_version, log ohne FM
        assert lines[0].strip() == "---", f"{rel}: kein Frontmatter-Block"
        close = next(
            (i for i in range(1, len(lines)) if lines[i].strip() == "---"),
            None,
        )
        assert close is not None, f"{rel}: Frontmatter nicht geschlossen"
        types = [
            line
            for line in lines[1:close]
            if line.startswith("type:")
            and line[len("type:"):].strip()
        ]
        assert types, f"{rel}: kein nicht-leeres type im Frontmatter"
