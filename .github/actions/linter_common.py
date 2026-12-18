"""Shared helpers for standalone PR linters."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path, PurePosixPath

ARCH_PACKAGE_SEARCH_URL = "https://archlinux.org/packages/search/json/?q={}"
ARCH_REPOSITORY = "extra"
VERSION_PATTERN = re.compile(
    r"[0-9]+(?:\.[0-9]+)*(?:(?:a|b|rc)[0-9]+)?"
    r"(?:\.post[0-9]+)?(?:\.dev[0-9]+)?",
    re.IGNORECASE,
)
MAX_ARGUMENT_BYTES = 128 * 1024


def get_arch_package_version(
    package_name: str, repository: str = ARCH_REPOSITORY
) -> str:
    """Return the supported Arch Linux package version from a repository."""
    request = urllib.request.Request(
        ARCH_PACKAGE_SEARCH_URL.format(package_name),
        headers={"User-Agent": "funfair-server-template Arch linter resolver"},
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
        and package.get("pkgname") == package_name
        and package.get("repo") == repository
        and package.get("arch") in {"x86_64", "any"}
    ]
    if not packages:
        raise ValueError(
            f"Arch Linux {repository} did not return "
            f"the {package_name} package"
        )

    packages.sort(
        key=lambda package: {"x86_64": 0, "any": 1}.get(package.get("arch"), 2)
    )
    version = packages[0].get("pkgver")
    if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
        raise ValueError(
            f"Arch Linux {repository} returned an invalid "
            f"{package_name} version"
        )

    return version


def git_output(repository: Path, arguments: list[str]) -> bytes:
    """Run Git and return its stdout, raising with diagnostics on failure."""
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


def resolve_base_ref(repository: Path, base_ref: str) -> str:
    """Resolve a pull request base branch or fail with a clear message."""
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


def changed_paths(repository: Path, base_ref: str) -> list[bytes]:
    """Return NUL-delimited changed paths while excluding deleted files."""
    resolved_base_ref = resolve_base_ref(repository, base_ref)
    paths = git_output(
        repository,
        [
            "diff",
            "--name-only",
            "--diff-filter=ACMRTUXB",
            "-z",
            f"{resolved_base_ref}...HEAD",
        ],
    )
    return [path for path in paths.split(b"\0") if path]


def virtual_environment_python(environment: Path) -> Path:
    """Return the Python executable for a new virtual environment."""
    if os.name == "nt":
        return environment / "Scripts" / "python.exe"
    return environment / "bin" / "python"


def prepare_python_tool(
    environment: Path,
    distribution_name: str,
    executable_name: str,
    version: str,
    display_name: str,
) -> Path:
    """Install and verify a pinned Python tool in an isolated environment."""
    try:
        subprocess.run(
            [sys.executable, "-m", "venv", str(environment)], check=True
        )
    except subprocess.CalledProcessError as error:
        raise RuntimeError(
            f"Could not create an isolated {display_name} environment "
            f"(exit code {error.returncode})"
        ) from error

    python = virtual_environment_python(environment)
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
                f"{distribution_name}=={version}",
            ],
            check=True,
        )
        installed_version = subprocess.run(
            [
                str(python),
                "-c",
                "import importlib.metadata; "
                f"print(importlib.metadata.version('{distribution_name}'))",
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ).stdout.strip()
    except subprocess.CalledProcessError as error:
        raise RuntimeError(
            f"Could not install {display_name} {version} "
            f"(exit code {error.returncode})"
        ) from error

    if installed_version != version:
        raise RuntimeError(
            f"Installed {display_name} {installed_version!r}, "
            f"expected Arch version {version!r}"
        )

    if os.name == "nt":
        return environment / "Scripts" / f"{executable_name}.exe"
    return environment / "bin" / executable_name


def path_batches(repository: Path, paths: list[str]):
    """Yield absolute file paths in argument-size-safe batches."""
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


def run_batched(
    command_prefix: list[str], repository: Path, paths: list[str]
) -> int:
    """Run a command over safe path batches and return its failure status."""
    exit_code = 0
    for batch in path_batches(repository, paths):
        result = subprocess.run(
            [*command_prefix, *batch], cwd=repository, check=False
        )
        if result.returncode != 0:
            exit_code = result.returncode
    return exit_code


def run_individually(
    command_prefix: list[str], repository: Path, paths: list[str]
) -> int:
    """Run each file separately when the linter compares input modules."""
    exit_code = 0
    for path in paths:
        result = run_batched(command_prefix, repository, [path])
        if result != 0:
            exit_code = result
    return exit_code
