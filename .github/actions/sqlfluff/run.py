#!/usr/bin/env python3
"""Run the SQLFluff version currently published by Arch Linux Extra."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import urllib.error
from pathlib import Path, PurePosixPath

import linter_common

ARCH_PACKAGE_NAME = "sqlfluff"
GENERATED_DIRECTORY_NAMES = {"bin", "obj"}


def get_arch_sqlfluff_version() -> str:
    """Return the SQLFluff version published in Arch Linux Extra."""
    return linter_common.get_arch_package_version(ARCH_PACKAGE_NAME)


def _git_output(repository: Path, arguments: list[str]) -> bytes:
    return linter_common.git_output(repository, arguments)


def _resolve_base_ref(repository: Path, base_ref: str) -> str:
    return linter_common.resolve_base_ref(repository, base_ref)


def _is_lintable_sql_file(
    repository: Path, path: bytes, exclude_generated: bool
) -> bool:
    relative_path = PurePosixPath(os.fsdecode(path))
    if relative_path.is_absolute() or ".." in relative_path.parts:
        return False
    if relative_path.suffix.casefold() != ".sql":
        return False
    if exclude_generated and any(
        part.casefold() in GENERATED_DIRECTORY_NAMES
        for part in relative_path.parts
    ):
        return False

    file_path = repository.joinpath(*relative_path.parts)
    return file_path.is_file() and not file_path.is_symlink()


def select_sql_files(
    repository: Path, mode: str, base_ref: str = ""
) -> list[str]:
    """Return SQL files in the requested PR or workspace scope."""
    if mode == "workspace":
        paths = _git_output(
            repository,
            ["ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        ).split(b"\0")
        exclude_generated = True
    elif mode == "pr":
        paths = linter_common.changed_paths(repository, base_ref)
        exclude_generated = False
    else:
        raise ValueError(
            f"Unsupported SQLFluff mode {mode!r}; expected 'pr' or 'workspace'"
        )

    return sorted(
        os.fsdecode(path)
        for path in paths
        if path and _is_lintable_sql_file(repository, path, exclude_generated)
    )


def _virtual_environment_python(environment: Path) -> Path:
    return linter_common.virtual_environment_python(environment)


def prepare_sqlfluff(environment: Path, version: str) -> Path:
    """Install the exact SQLFluff version into an isolated environment."""
    return linter_common.prepare_python_tool(
        environment, "sqlfluff", "sqlfluff", version, "SQLFluff"
    )


def _path_batches(repository: Path, paths: list[str]):
    return linter_common.path_batches(repository, paths)


def lint_sql_files(
    executable: Path, repository: Path, paths: list[str]
) -> int:
    """Run SQLFluff on selected files and return its failure status."""
    return linter_common.run_batched(
        [str(executable), "lint"], repository, paths
    )


def parse_arguments(arguments: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line options for the runner."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("pr", "workspace"), required=True)
    parser.add_argument("--base-ref", default="")
    parser.add_argument("--repo-root", type=Path, default=None)
    return parser.parse_args(arguments)


def run(arguments: argparse.Namespace) -> int:
    """Lint selected files using the current Arch SQLFluff version."""
    workspace = os.environ.get("GITHUB_WORKSPACE", os.fspath(Path.cwd()))
    repository = arguments.repo_root or Path(workspace)
    repository = repository.resolve()
    base_ref = arguments.base_ref or os.environ.get("GITHUB_BASE_REF", "")

    paths = select_sql_files(repository, arguments.mode, base_ref)
    if not paths:
        print(f"No SQL files to lint in {arguments.mode} scope")
        return 0

    version = get_arch_sqlfluff_version()
    print(f"Arch Linux Extra SQLFluff version: {version}")

    with tempfile.TemporaryDirectory(
        prefix="sqlfluff-"
    ) as temporary_directory:
        executable = prepare_sqlfluff(
            Path(temporary_directory) / "venv", version
        )
        return lint_sql_files(executable, repository, paths)


def main(arguments: list[str] | None = None) -> int:
    """Run the SQLFluff action and report setup or discovery errors."""
    try:
        return run(parse_arguments(arguments))
    except (OSError, RuntimeError, ValueError, urllib.error.URLError) as error:
        print(f"❌ SQLFluff failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
