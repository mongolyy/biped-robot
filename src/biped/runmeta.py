"""Run metadata for reproducibility (requirement F08)."""

from __future__ import annotations

import os
import platform
import subprocess
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

TRACKED_PACKAGES = (
    "gymnasium",
    "mujoco",
    "stable-baselines3",
    "torch",
    "numpy",
    "tensorboard",
)

# These variables redirect Git away from the repository at cwd.
_GIT_LOCATION_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
)


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def new_run_id(env_id: str, seed: int, *, suffix: int | None = None) -> str:
    """Sortable id, e.g. 20261204T010203456789Z_Walker2d-v5_s0.

    Microseconds keep two runs started in the same second distinct.
    ``suffix`` is appended when that id is already taken.
    """
    now = datetime.now(UTC)
    stamp = now.strftime("%Y%m%dT%H%M%S") + f"{now.microsecond:06d}Z"
    run_id = f"{stamp}_{env_id}_s{seed}"
    if suffix:
        run_id = f"{run_id}_{suffix}"
    return run_id


def _git(args: list[str], cwd: Path) -> str | None:
    env = os.environ.copy()
    for key in _GIT_LOCATION_VARS:
        env.pop(key, None)
    try:
        out = subprocess.run(
            ["git", *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip()


def git_state(cwd: Path | None = None) -> dict:
    """Commit ID and whether the working tree has uncommitted changes."""
    cwd = cwd or Path.cwd()
    commit = _git(["rev-parse", "HEAD"], cwd)
    status = _git(["status", "--porcelain"], cwd)
    return {
        "commit": commit,
        "dirty": None if status is None else bool(status),
    }


def package_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for name in TRACKED_PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def environment_info() -> dict:
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "packages": package_versions(),
    }
