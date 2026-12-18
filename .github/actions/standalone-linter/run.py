"""Run standalone linters in isolated containers on changed PR files."""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import linter_common


@dataclass(frozen=True)
class ToolSpec:
    """Container and executable details for a standalone linter."""

    kind: str
    executable: str
    package_name: str = ""
    package_repository: str = "extra"
    packages: tuple[str, ...] = ()
    registry_packages: tuple[str, ...] = ()
    image: str = "archlinux:latest"


TOOL_SPECS = {
    "ansible-lint": ToolSpec(
        kind="arch",
        executable="ansible-lint",
        package_name="ansible-lint",
        packages=("ansible-lint",),
    ),
    "shellcheck": ToolSpec(
        kind="arch",
        executable="shellcheck",
        package_name="shellcheck",
        packages=("shellcheck",),
    ),
    "cfn-lint": ToolSpec(
        kind="arch",
        executable="cfn-lint",
        package_name="python-cfn-lint",
        packages=("python-cfn-lint",),
    ),
    "stylelint": ToolSpec(
        kind="npm",
        executable="stylelint",
        packages=("nodejs", "npm"),
        registry_packages=(
            "stylelint@latest",
            "stylelint-config-standard@latest",
        ),
    ),
    "hadolint": ToolSpec(
        kind="image",
        executable="hadolint",
        image="hadolint/hadolint:latest",
    ),
    "dockerfilelint": ToolSpec(
        kind="npm",
        executable="dockerfilelint",
        packages=("nodejs", "npm"),
        registry_packages=("dockerfilelint@latest",),
    ),
    "dotenv-linter": ToolSpec(
        kind="cargo",
        executable="dotenv-linter",
        packages=("rust",),
    ),
    "eslint": ToolSpec(
        kind="npm",
        executable="eslint",
        packages=("nodejs", "npm"),
        registry_packages=(
            "eslint@latest",
            "@typescript-eslint/parser@latest",
            "@typescript-eslint/eslint-plugin@latest",
        ),
    ),
    "jsonlint": ToolSpec(
        kind="npm",
        executable="jsonlint",
        packages=("nodejs", "npm"),
        registry_packages=("jsonlint@latest",),
    ),
    "markdownlint": ToolSpec(
        kind="npm",
        executable="markdownlint",
        packages=("nodejs", "npm"),
        registry_packages=("markdownlint-cli@latest",),
    ),
    "psscriptanalyzer": ToolSpec(
        kind="powershell",
        executable="Invoke-ScriptAnalyzer",
        image="mcr.microsoft.com/powershell:latest",
    ),
    "flake8": ToolSpec(
        kind="arch",
        executable="flake8",
        package_name="python-flake8",
        packages=("python-flake8",),
    ),
    "xmllint": ToolSpec(
        kind="arch",
        executable="xmllint",
        package_name="libxml2",
        package_repository="core",
        packages=("libxml2",),
    ),
}

FILE_EXTENSIONS = {
    "ansible-lint": {".yaml", ".yml"},
    "shellcheck": {".bash", ".sh"},
    "cfn-lint": {".json", ".yaml", ".yml"},
    "stylelint": {".css", ".less", ".scss"},
    "hadolint": set(),
    "dockerfilelint": set(),
    "dotenv-linter": set(),
    "eslint": {".cjs", ".js", ".jsx", ".mjs", ".mts", ".ts", ".tsx"},
    "jsonlint": {".json"},
    "markdownlint": {".md", ".markdown"},
    "psscriptanalyzer": {".ps1", ".psd1", ".psm1"},
    "flake8": {".py"},
    "xmllint": {".xml"},
}

ANSIBLE_PATH_MARKERS = {
    "ansible",
    "group_vars",
    "handlers",
    "host_vars",
    "playbooks",
    "roles",
    "tasks",
}
CLOUDFORMATION_PATH_MARKERS = {"cfn", "cloudformation", "sam"}


def _is_lintable_file(repository: Path, path: bytes, tool: str) -> bool:
    """Return whether a changed path belongs to the selected linter."""
    relative_path = PurePosixPath(os.fsdecode(path))
    if relative_path.is_absolute() or ".." in relative_path.parts:
        return False

    filename = relative_path.name.casefold()
    suffix = relative_path.suffix.casefold()
    parts = {part.casefold() for part in relative_path.parts[:-1]}

    if tool in {"hadolint", "dockerfilelint"}:
        if not filename.startswith("dockerfile"):
            return False
    elif tool == "dotenv-linter":
        if filename != ".env" and not filename.startswith(".env."):
            return False
    elif tool == "ansible-lint":
        is_playbook = filename.startswith(("playbook", "site."))
        if suffix not in FILE_EXTENSIONS[tool] or not (
            is_playbook or parts.intersection(ANSIBLE_PATH_MARKERS)
        ):
            return False
    elif tool == "cfn-lint":
        is_template = (
            filename in {"template.json", "template.yaml", "template.yml"}
            or filename.endswith(
                ("-template.json", "-template.yaml", "-template.yml")
            )
        )
        if suffix not in FILE_EXTENSIONS[tool] or not (
            is_template or parts.intersection(CLOUDFORMATION_PATH_MARKERS)
        ):
            return False
    elif suffix not in FILE_EXTENSIONS[tool]:
        return False

    file_path = repository
    for part in relative_path.parts:
        file_path = file_path / part
        if file_path.is_symlink():
            return False

    return file_path.is_file()


def select_files(
    repository: Path, tool: str, mode: str, base_ref: str
) -> list[str]:
    """Return supported changed files, excluding deleted and symlink paths."""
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


def _lint_command(tool: str) -> tuple[str, ...]:
    """Return linter arguments with repository configuration."""
    commands = {
        "ansible-lint": ("ansible-lint", "--config-file", ".ansible-lint"),
        "shellcheck": ("shellcheck",),
        "cfn-lint": (
            "cfn-lint",
            "--config-file",
            ".cfnlintrc.yaml",
            "--template",
        ),
        "stylelint": ("stylelint", "--config", ".stylelintrc.yml"),
        "hadolint": ("hadolint", "--config", ".hadolint.yaml"),
        "dockerfilelint": ("dockerfilelint",),
        "dotenv-linter": ("dotenv-linter", "check"),
        "eslint": ("eslint",),
        "jsonlint": ("jsonlint", "--quiet"),
        "markdownlint": (
            "markdownlint",
            "--config",
            ".markdownlint.yml",
        ),
        "flake8": ("flake8",),
        "xmllint": ("xmllint", "--noout"),
    }
    if tool not in commands:
        raise ValueError(f"No shell linter command for {tool!r}")
    return commands[tool]


def build_docker_command(
    repository: Path,
    tool: str,
    files: list[str],
    version: str = "",
) -> list[str]:
    """Build the isolated container command for one linter invocation."""
    spec = TOOL_SPECS[tool]
    command = [
        "docker",
        "run",
        "--rm",
        "--volume",
        f"{repository.resolve()}:/workspace:ro",
        "--workdir",
        "/workspace",
    ]

    image = spec.image
    arguments = [f"./{file_path}" for file_path in files]

    if spec.kind == "arch":
        command.extend(
            [
                "--env",
                f"ARCH_PACKAGE={spec.package_name}",
                "--env",
                f"ARCH_PACKAGE_VERSION={version}",
            ]
        )
        script = (
            "set -eu; "
            'pacman -Syu --noconfirm --needed "$ARCH_PACKAGE"; '
            'installed=$(pacman -Q "$ARCH_PACKAGE" | cut -d\' \' -f2); '
            'case "$installed" in "$ARCH_PACKAGE_VERSION"-*) ;; '
            '*) echo "Installed $ARCH_PACKAGE $installed, expected '
            '$ARCH_PACKAGE_VERSION" >&2; exit 1 ;; esac; '
            'printf "Using Arch package %s %s\\n" "$ARCH_PACKAGE" '
            '"$installed"; '
            f"exec {shlex.join(_lint_command(tool))} \"$@\""
        )
        command.extend([image, "sh", "-c", script, "--", *arguments])
    elif spec.kind == "npm":
        packages = shlex.join(spec.packages)
        registry_packages = shlex.join(spec.registry_packages)
        script = (
            "set -eu; "
            f"pacman -Syu --noconfirm --needed {packages}; "
            f"npm install --global --no-audit --no-fund {registry_packages}; "
            'export NODE_PATH="$(npm root --global)"; '
            "npm list --global --depth=0; "
        )
        if tool == "eslint":
            script += "export ESLINT_USE_FLAT_CONFIG=false; "
        script += f"{shlex.join(_lint_command(tool))} \"$@\""
        command.extend([image, "sh", "-c", script, "--", *arguments])
    elif spec.kind == "cargo":
        script = (
            "set -eu; pacman -Syu --noconfirm --needed rust; "
            "cargo install --locked dotenv-linter; "
            "dotenv-linter --version; "
            f"{shlex.join(_lint_command(tool))} \"$@\""
        )
        command.extend([image, "sh", "-c", script, "--", *arguments])
    elif spec.kind == "powershell":
        script = (
            "Set-PSRepository -Name PSGallery -InstallationPolicy Trusted; "
            "$module = Find-Module -Name PSScriptAnalyzer "
            "-Repository PSGallery; "
            "Write-Output \"PSScriptAnalyzer $($module.Version)\"; "
            "Install-Module -Name PSScriptAnalyzer "
            "-RequiredVersion $module.Version -Force -Scope CurrentUser; "
            "$issues = @(Invoke-ScriptAnalyzer -Path $args "
            "-Severity Error,Warning); "
            "$issues | Format-Table -AutoSize; "
            "if ($issues.Count -gt 0) { exit 1 }"
        )
        command.extend(
            [
                image,
                "-NoLogo",
                "-NoProfile",
                "-Command",
                script,
                *arguments,
            ]
        )
    elif spec.kind == "image":
        command.extend(
            [image, *_lint_command(tool)[1:], *arguments]
        )
    else:
        raise ValueError(f"Unsupported container type {spec.kind!r}")

    return command


def run_linter(repository: Path, tool: str, base_ref: str) -> None:
    """Select changed files and run the linter in its isolated container."""
    if tool not in TOOL_SPECS:
        raise ValueError(f"Unsupported linter {tool!r}")

    files = select_files(repository, tool, "pr", base_ref)
    if not files:
        print(f"No changed files for {tool}; skipping.")
        return

    if shutil.which("docker") is None:
        raise RuntimeError("Docker is required to run standalone linters")

    spec = TOOL_SPECS[tool]
    version = ""
    if spec.package_name:
        version = linter_common.get_arch_package_version(
            spec.package_name, spec.package_repository
        )
        print(
            f"Arch Linux {spec.package_repository} "
            f"{spec.package_name} version: {version}"
        )
    elif spec.kind == "image":
        version_command = ["docker", "run", "--rm", spec.image, "--version"]
        try:
            subprocess.run(version_command, check=True)
        except subprocess.CalledProcessError as error:
            raise RuntimeError(
                f"Could not determine {tool} image version "
                f"(exit code {error.returncode})"
            ) from error

    try:
        root = repository.resolve()
        for batch in linter_common.path_batches(root, files):
            relative_batch = [
                Path(file_path).relative_to(root).as_posix()
                for file_path in batch
            ]
            command = build_docker_command(
                root, tool, relative_batch, version
            )
            subprocess.run(command, check=True)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(
            f"{tool} failed in its isolated container "
            f"(exit code {error.returncode})"
        ) from error


def main(argv: list[str] | None = None) -> int:
    """Parse command-line options and run one standalone linter."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tool", required=True, choices=sorted(TOOL_SPECS))
    parser.add_argument("--mode", choices=("pr",), default="pr")
    parser.add_argument("--base-ref", required=True)
    arguments = parser.parse_args(argv)

    try:
        run_linter(Path.cwd(), arguments.tool, arguments.base_ref)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Standalone linter error: {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
