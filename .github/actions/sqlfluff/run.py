#!/usr/bin/env python3
"""Run the SQLFluff version currently published by Arch Linux Extra."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath

ARCH_PACKAGE_SEARCH_URL = (
    "https://archlinux.org/packages/search/json/?q=sqlfluff"
)
ARCH_PACKAGE_NAME = "sqlfluff"
ARCH_REPOSITORY = "extra"
SQLFLUFF_VERSION_PATTERN = re.compile(
    r"[0-9]+(?:\.[0-9]+)*(?:(?:a|b|rc)[0-9]+)?"
    r"(?:\.post[0-9]+)?(?:\.dev[0-9]+)?",
    re.IGNORECASE,
)
GENERATED_DIRECTORY_NAMES = {"bin", "obj"}
MAX_ARGUMENT_BYTES = 128 * 1024


def get_arch_sqlfluff_version() -> str:
    """Return the SQLFluff version published in Arch Linux Extra."""
    request = urllib.request.Request(
        ARCH_PACKAGE_SEARCH_URL,
        headers={
            "User-Agent": "funfair-server-template SQLFluff version resolver"
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        package_data = json.loads(response.read())

    results = (
        package_data.get("results") if isinstance(package_data, dict) else None
    )
    if not isinstance(results, list):
        raise ValueError("Arch package search did not return a results list")

    packages = [
        package
        for package in results
        if isinstance(package, dict)
        and package.get("pkgname") == ARCH_PACKAGE_NAME
        and package.get("repo") == ARCH_REPOSITORY
    ]
    if not packages:
        raise ValueError(
            "Arch Linux Extra did not return the sqlfluff package"
        )

    packages.sort(
        key=lambda package: {"x86_64": 0, "any": 1}.get(package.get("arch"), 2)
    )
    version = packages[0].get("pkgver")
    if not isinstance(version, str) or not SQLFLUFF_VERSION_PATTERN.fullmatch(
        version
    ):
        raise ValueError(
            "Arch Linux Extra returned an invalid SQLFluff package version"
        )

    return version


def _git_output(repository: Path, arguments: list[str]) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        message = (
            f"Git {' '.join(arguments)} failed with exit code "
            f"{result.returncode}"
        )
        if detail:
            message = f"{message}: {detail}"
        raise RuntimeError(message)

    return result.stdout


def _resolve_base_ref(repository: Path, base_ref: str) -> str:
    if not base_ref.strip():
        raise ValueError("A pull request base-ref is required for PR mode")

    candidates = [base_ref]
    if not base_ref.startswith("refs/"):
        candidates = [
            f"refs/remotes/origin/{base_ref}",
            f"refs/heads/{base_ref}",
            base_ref,
        ]

    for candidate in candidates:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(repository),
                "rev-parse",
                "--verify",
                "--quiet",
                f"{candidate}^{{commit}}",
            ],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if result.returncode == 0:
            return candidate

    raise ValueError(f"Could not resolve pull request base ref {base_ref!r}")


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
        )
        exclude_generated = True
    elif mode == "pr":
        resolved_base_ref = _resolve_base_ref(repository, base_ref)
        paths = _git_output(
            repository,
            [
                "diff",
                "--name-only",
                "--diff-filter=ACMRTUXB",
                "-z",
                f"{resolved_base_ref}...HEAD",
            ],
        )
        exclude_generated = False
    else:
        raise ValueError(
            f"Unsupported SQLFluff mode {mode!r}; expected 'pr' or 'workspace'"
        )

    return sorted(
        os.fsdecode(path)
        for path in paths.split(b"\0")
        if path and _is_lintable_sql_file(repository, path, exclude_generated)
    )


def _virtual_environment_python(environment: Path) -> Path:
    if os.name == "nt":
        return environment / "Scripts" / "python.exe"
    return environment / "bin" / "python"


def prepare_sqlfluff(environment: Path, version: str) -> Path:
    """Install the exact SQLFluff version into an isolated environment."""
    try:
        subprocess.run(
            [sys.executable, "-m", "venv", str(environment)], check=True
        )
    except subprocess.CalledProcessError as error:
        raise RuntimeError(
            "Could not create an isolated SQLFluff environment "
            f"(exit code {error.returncode})"
        ) from error

    python = _virtual_environment_python(environment)
    try:
        subprocess.run(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-cache-dir",
                "--no-input",
                f"sqlfluff=={version}",
            ],
            check=True,
        )
        installed_version = subprocess.run(
            [
                str(python),
                "-c",
                "import importlib.metadata; "
                "print(importlib.metadata.version('sqlfluff'))",
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ).stdout.strip()
    except subprocess.CalledProcessError as error:
        raise RuntimeError(
            f"Could not install SQLFluff {version} "
            f"(exit code {error.returncode})"
        ) from error

    if installed_version != version:
        raise RuntimeError(
            f"Installed SQLFluff {installed_version!r}, "
            f"expected Arch version {version!r}"
        )

    if os.name == "nt":
        return environment / "Scripts" / "sqlfluff.exe"
    return environment / "bin" / "sqlfluff"


def _path_batches(repository: Path, paths: list[str]):
    batch: list[str] = []
    batch_bytes = 0
    for relative_path in paths:
        absolute_path = str(
            repository.joinpath(*PurePosixPath(relative_path).parts)
        )
        argument_bytes = len(os.fsencode(absolute_path)) + 1
        if batch and batch_bytes + argument_bytes > MAX_ARGUMENT_BYTES:
            yield batch
            batch = []
            batch_bytes = 0
        batch.append(absolute_path)
        batch_bytes += argument_bytes
    if batch:
        yield batch


def lint_sql_files(
    executable: Path, repository: Path, paths: list[str]
) -> int:
    """Run SQLFluff on selected files and return its failure status."""
    exit_code = 0
    for batch in _path_batches(repository, paths):
        result = subprocess.run(
            [str(executable), "lint", *batch], cwd=repository, check=False
        )
        if result.returncode != 0:
            exit_code = result.returncode
    return exit_code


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
