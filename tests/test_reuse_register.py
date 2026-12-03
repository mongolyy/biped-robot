"""The Open Duck Mini pin matches the reuse register (ADR-0010, issue #13)."""

import configparser
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "docs" / "research" / "reuse-register.md"
GITMODULES = ROOT / ".gitmodules"
SUBMODULE = "third_party/open_duck_mini"

# Full SHAs recorded on 2026-12-03. R01 is vendored; R02-R04 are not.
EXPECTED_COMMITS = {
    "R01": "b23317a485b3cec7d8417f352478778b3475173c",
    "R02": "b9be205ac64488c23504ca42e5ec790337adeec3",
    "R03": "1d6ccf61859c3ff3f06a2d26e1456ad1404cdbce",
    "R04": "3d7bc6fd80e6c35587b2a5279314d946cf63456b",
}


def _cells(row_id: str) -> list[str]:
    for line in REGISTER.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"| {row_id} |"):
            return [cell.strip() for cell in line.strip().strip("|").split("|")]
    raise AssertionError(f"{row_id} row not found in {REGISTER}")


def _rev_parse(spec: str) -> str | None:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", spec],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _gitlink_sha() -> str:
    """SHA of the submodule gitlink recorded in the index.

    A clean checkout and a staged pin update both live in the index, and a
    clean checkout matches HEAD. A staged removal is absent from the index
    and must fail here. Falling back to HEAD would still see the previous SHA.
    """
    indexed = _rev_parse(f":{SUBMODULE}")
    assert indexed is not None, f"gitlink not in the index: {SUBMODULE}"
    return indexed


def test_register_records_full_commits():
    for row_id, sha in EXPECTED_COMMITS.items():
        cells = _cells(row_id)
        assert cells[4] == sha


def test_submodule_gitlink_matches_register():
    assert _gitlink_sha() == _cells("R01")[4] == EXPECTED_COMMITS["R01"]


def test_gitmodules_points_at_open_duck_mini():
    parser = configparser.ConfigParser()
    assert parser.read(GITMODULES, encoding="utf-8") == [str(GITMODULES)]
    section = parser['submodule "third_party/open_duck_mini"']
    assert section["path"] == SUBMODULE
    assert section["url"] == "https://github.com/apirrone/Open_Duck_Mini.git"
    assert section["branch"] == "v2"


def test_unlicensed_repositories_are_not_vendored():
    for row_id in ("R02", "R03", "R04"):
        destination = _cells(row_id)[8]
        assert "未取得" in destination
    assert not (ROOT / "third_party" / "open_duck_playground").exists()
    assert not (ROOT / "third_party" / "open_duck_mini_runtime").exists()
    assert not (ROOT / "third_party" / "open_duck_reference_motion_generator").exists()


def test_unconfirmed_assets_are_listed():
    text = REGISTER.read_text(encoding="utf-8")
    assert "## ライセンス未確認の資産" in text
    for asset_id in ("U01", "U02", "U03", "U04", "U05", "U06", "U07", "U08"):
        assert f"| {asset_id} |" in text


def test_register_does_not_ask_for_outreach():
    text = REGISTER.read_text(encoding="utf-8")
    assert "作者への確認方法" not in text
    assert "送付用の英文" not in text
    assert "antoine.pirrone@gmail.com" not in text
    assert "discord.gg" not in text


def test_license_file_when_submodule_is_checked_out():
    license_path = ROOT / SUBMODULE / "LICENSE"
    if not license_path.is_file():
        pytest.skip("submodule content is not checked out")
    text = license_path.read_text(encoding="utf-8")
    assert "Apache License" in text
    assert "Version 2.0" in text
    assert not (ROOT / SUBMODULE / "NOTICE").exists()
