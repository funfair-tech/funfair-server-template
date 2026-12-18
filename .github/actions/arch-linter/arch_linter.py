#!/usr/bin/env python3
"""Run Arch Linux Extra versions of selected linters on changed files."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import linter_common


@dataclass(frozen=True)
class ToolSpec:
    """Arch package and installation details for a linter."""

    package_name: str
    executable_name: str
    installer: str
    distribution_name: str = ""
    go_module: str = ""


TOOL_SPECS = {
    "actionlint": ToolSpec(
        package_name="actionlint",
        executable_name="actionlint",
        installer="go",
        go_module="github.com/rhysd/actionlint/cmd/actionlint",
    ),
    "pylint": ToolSpec(
        package_name="python-pylint",
        executable_name="pylint",
        installer="pip",
        distribution_name="pylint",
    ),
    "yamllint": ToolSpec(
        package_name="yamllint",
        executable_name="yamllint",
        installer="pip",
        distribution_name="yamllint",
    ),
}


def get_arch_tool_version(tool: str) -> str:
    """Return the current Arch Linux Extra package version for a linter."""
    if tool not in TOOL_SPECS:
        raise ValueError(f"Unsupported linter {tool!r}")

    package_name = TOOL_SPECS[tool].package_name
    return linter_common.get_arch_package_version(package_name)


def _git_output(repository: Path, arguments: list[str]) -> bytes:
    return linter_common.git_output(repository, arguments)


def _resolve_base_ref(repository: Path, base_ref: str) -> str:
    return linter_common.resolve_base_ref(repository, base_ref)


def _is_lintable_file(repository: Path, path: bytes, tool: str) -> bool:
    relative_path = PurePosixPath(os.fsdecode(path))
    if relative_path.is_absolute() or ".." in relative_path.parts:
        return False

    suffix = relative_path.suffix.casefold()
    if tool == "actionlint":
        if (
            relative_path.parts[:2] != (".github", "workflows")
            or suffix not in {".yml", ".yaml"}
        ):
            return False
    elif tool == "pylint":
        if suffix != ".py":
            return False
    elif tool == "yamllint":
        if suffix not in {".yml", ".yaml"}:
            return False
    else:
        raise ValueError(f"Unsupported linter {tool!r}")

    file_path = repository
    for part in relative_path.parts:
        file_path = file_path / part
        if file_path.is_symlink():
            return False

    return file_path.is_file()


def select_files(
    repository: Path, tool: str, mode: str, base_ref: str
) -> list[str]:
    """Return changed files supported by the selected linter."""
    if mode != "pr":
        raise ValueError(f"Unsupported mode {mode!r}; expected 'pr'")
    if tool not in TOOL_SPECS:
        raise ValueError(f"Unsupported linter {tool!r}")

    paths = linter_common.changed_paths(repository, base_ref)

    return sorted(
        os.fsdecode(path)
        for path in paths
        if _is_lintable_file(repository, path, tool)
    )


def prepare_python_linter(
    environment: Path, spec: ToolSpec, version: str
) -> Path:
    """Install and verify a pinned Python linter in an isolated environment."""
    return linter_common.prepare_python_tool(
        environment,
        spec.distribution_name,
        spec.executable_name,
        version,
        spec.executable_name,
    )


def prepare_actionlint(environment: Path, version: str) -> Path:
    """Build and verify actionlint at the requested version in isolation."""
    binary_directory = environment / "bin"
    module_cache = environment / "module-cache"
    build_cache = environment / "build-cache"
    executable_name = "actionlint.exe" if os.name == "nt" else "actionlint"
    for directory in (binary_directory, module_cache, build_cache):
        directory.mkdir(parents=True, exist_ok=True)

    go_environment = os.environ.copy()
    go_environment.update(
        {
            "GOBIN": str(binary_directory),
            "GOPATH": str(environment / "go-path"),
            "GOMODCACHE": str(module_cache),
            "GOCACHE": str(build_cache),
            "GOENV": "off",
        }
    )
    try:
        subprocess.run(
            [
                "go",
                "install",
                f"{TOOL_SPECS['actionlint'].go_module}@v{version}",
            ],
            check=True,
            env=go_environment,
        )
        executable = binary_directory / executable_name
        version_output = subprocess.run(
            [str(executable), "-version"],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ).stdout
    except subprocess.CalledProcessError as error:
        raise RuntimeError(
            f"Could not install actionlint {version} "
            f"(exit code {error.returncode})"
        ) from error

    version_pattern = rf"(?<![\w.])v?{re.escape(version)}(?![\w.])"
    if not re.search(version_pattern, version_output):
        raise RuntimeError(
            f"Installed actionlint did not report expected Arch version "
            f"{version!r}: {version_output.strip()}"
        )

    return executable


def build_lint_command(
    tool: str, executable: Path, repository: Path
) -> list[str]:
    """Build the command prefix with the repository's linter configuration."""
    if tool == "actionlint":
        return [
            str(executable),
            "-config-file",
            str(repository / ".github/actionlint.yaml"),
        ]
    if tool == "yamllint":
        return [
            str(executable),
            "-c",
            str(repository / ".yamllint.yml"),
        ]
    return [str(executable)]


def lint_files(
    tool: str, executable: Path, repository: Path, paths: list[str]
) -> int:
    """Run a linter and return its failure status."""
    command = build_lint_command(tool, executable, repository)
    if tool == "pylint":
        return linter_common.run_individually(command, repository, paths)
    return linter_common.run_batched(command, repository, paths)


def parse_arguments(arguments: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line options for the runner."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tool", choices=tuple(TOOL_SPECS), required=True)
    parser.add_argument("--mode", choices=("pr",), required=True)
    parser.add_argument("--base-ref", required=True)
    parser.add_argument("--repo-root", type=Path, default=None)
    return parser.parse_args(arguments)


def run(arguments: argparse.Namespace) -> int:
    """Resolve changed files and run the matching Arch-version linter."""
    workspace = os.environ.get("GITHUB_WORKSPACE", os.fspath(Path.cwd()))
    repository = (arguments.repo_root or Path(workspace)).resolve()
    paths = select_files(
        repository, arguments.tool, arguments.mode, arguments.base_ref
    )
    if not paths:
        print(f"No {arguments.tool} files to lint in {arguments.mode} scope")
        return 0

    version = get_arch_tool_version(arguments.tool)
    print(f"Arch Linux Extra {arguments.tool} version: {version}")
    spec = TOOL_SPECS[arguments.tool]

    with tempfile.TemporaryDirectory(prefix=f"{arguments.tool}-") as temporary:
        environment = Path(temporary) / "environment"
        if spec.installer == "go":
            executable = prepare_actionlint(environment, version)
        else:
            executable = prepare_python_linter(environment, spec, version)
        return lint_files(arguments.tool, executable, repository, paths)


def main(arguments: list[str] | None = None) -> int:
    """Run the linter and report setup or discovery errors."""
    try:
        return run(parse_arguments(arguments))
    except (OSError, RuntimeError, ValueError, urllib.error.URLError) as error:
        print(f"❌ Arch-aligned lint failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
