"""Tests for the shared Arch-aligned lint runner."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import arch_linter as run


class ArchLinterRunnerTests(unittest.TestCase):
    """Cover Arch versions, PR selection, isolated installs, and linting."""

    def setUp(self) -> None:
        self.repository = Path(tempfile.mkdtemp(prefix="arch-linter-test-"))
        self.addCleanup(shutil.rmtree, self.repository)
        self.git("init", "--quiet")
        self.git("config", "user.name", "Arch linter test")
        self.git("config", "user.email", "arch-linter@example.invalid")
        self.git("config", "core.hooksPath", "/dev/null")
        self.git("config", "commit.gpgsign", "false")

    def test_composite_actions_setup_python_before_python_linters(
        self,
    ) -> None:
        """Provision Python with venv support before running Python linters."""
        repository = Path(__file__).resolve().parents[3]
        arch_linter_action = (
            repository / ".github/actions/arch-linter/action.yml"
        ).read_text(encoding="utf-8")
        sqlfluff_action = (
            repository / ".github/actions/sqlfluff/action.yml"
        ).read_text(encoding="utf-8")

        setup_python = (
            '    - name: "Setup Python"\n'
            "      uses: actions/setup-python@"
            "42375524e23c412d93fb67b49958b491fce71c38 # v5.6.0\n"
            "      with:\n"
            '        python-version: "3.13"\n'
        )
        arch_linter_python_setup = (
            '    - name: "Setup Python"\n'
            "      if: inputs.tool != 'actionlint'\n"
            "      uses: actions/setup-python@"
            "42375524e23c412d93fb67b49958b491fce71c38 # v5.6.0\n"
            "      with:\n"
            '        python-version: "3.13"\n'
        )

        self.assertIn(arch_linter_python_setup, arch_linter_action)
        self.assertLess(
            arch_linter_action.index(arch_linter_python_setup),
            arch_linter_action.index(
                '    - name: "Run linter at Arch version"'
            ),
        )
        self.assertIn("if: inputs.tool == 'actionlint'", arch_linter_action)
        self.assertIn(setup_python, sqlfluff_action)
        self.assertLess(
            sqlfluff_action.index(setup_python),
            sqlfluff_action.index(
                '    - name: "Run SQLFluff at Arch version"'
            ),
        )

    def test_linter_configs_are_centralized_with_discovery_symlinks(
        self,
    ) -> None:
        """Keep tool-discovery paths as links to canonical linter configs."""
        repository = Path(__file__).resolve().parents[3]
        symlinks = {
            ".ansible-lint": ".github/linters/.ansible-lint",
            ".cfnlintrc.yaml": ".github/linters/.cfnlintrc.yaml",
            ".eslintrc.yml": ".github/linters/.eslintrc.yml",
            ".gitleaks": ".github/linters/.gitleaks",
            ".gitleaks.toml": ".github/linters/.gitleaks.toml",
            ".hadolint.yaml": ".github/linters/.hadolint.yaml",
            ".markdownlint.yml": ".github/linters/.markdown-lint.yml",
            ".markdownlintignore": ".github/linters/.markdownlintignore",
            ".poutine.yml": ".github/linters/.poutine.yml",
            ".pylintrc": ".github/linters/.python-lint",
            ".sqlfluff": ".github/linters/.sqlfluff",
            ".stylelintrc.yml": ".github/linters/.stylelintrc.yml",
            ".tsqllintrc": ".github/linters/.tsqllintrc",
            ".yamllint.yml": ".github/linters/.yamllint.yml",
            ".github/actionlint.yaml": "linters/actionlint.yaml",
            ".github/zizmor.yml": "linters/zizmor.yml",
            "trivy.yaml": ".github/linters/trivy.yaml",
        }

        for link_name, target_name in symlinks.items():
            with self.subTest(link=link_name):
                link = repository / link_name
                self.assertTrue(link.is_symlink())
                self.assertEqual(link.readlink().as_posix(), target_name)
                self.assertTrue(link.resolve().is_file())

        legacy_gitleaks_config = (
            repository / ".github/linters/.gitleaks"
        ).read_text(encoding="utf-8")
        current_gitleaks_config = (
            repository / ".github/linters/.gitleaks.toml"
        ).read_text(encoding="utf-8")
        self.assertNotEqual(legacy_gitleaks_config, current_gitleaks_config)

    def test_standalone_lint_jobs_are_required(self) -> None:
        """Keep every single-tool linter as an individually required job."""
        repository = Path(__file__).resolve().parents[3]
        workflow = (repository / ".github/workflows/pr-lint.yml").read_text(
            encoding="utf-8"
        )

        for tool in (
            "sqlfluff",
            "actionlint",
            "pylint",
            "yamllint",
            "trufflehog",
            "poutine",
            "zizmor",
            "ansible-lint",
            "shellcheck",
            "cfn-lint",
            "stylelint",
            "hadolint",
            "dockerfilelint",
            "dotenv-linter",
            "eslint",
            "jsonlint",
            "markdownlint",
            "psscriptanalyzer",
            "flake8",
            "xmllint",
        ):
            with self.subTest(tool=tool):
                self.assertRegex(
                    workflow,
                    rf"(?m)^  # @@required: merge\n  lint-code-{tool}:",
                )

        for legacy_job in (
            "does-not-contain-secrets",
            "poutine",
            "zizmor",
        ):
            with self.subTest(legacy_job=legacy_job):
                self.assertNotRegex(
                    workflow, rf"(?m)^  {legacy_job}:",
                )

    def git(self, *arguments: str) -> None:
        """Run Git against this test's temporary repository."""
        subprocess.run(
            ["git", "-C", str(self.repository), *arguments],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def write(self, relative_path: str, content: str = "# fixture\n") -> None:
        """Write a fixture file, creating its parent directories as needed."""
        file_path = self.repository / relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")

    def commit_all(self, message: str) -> None:
        """Commit fixture changes without using host-level Git hooks."""
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", message)

    def test_arch_version_selects_requested_extra_package(self) -> None:
        """Select the matching Extra package and prefer x86_64 metadata."""
        package_data = {
            "results": [
                {
                    "pkgname": "unrelated",
                    "repo": "extra",
                    "arch": "x86_64",
                    "pkgver": "99.0",
                },
                {
                    "pkgname": "python-pylint",
                    "repo": "extra",
                    "arch": "any",
                    "pkgver": "4.1.0",
                },
                {
                    "pkgname": "python-pylint",
                    "repo": "extra",
                    "arch": "x86_64",
                    "pkgver": "4.2.0",
                },
            ]
        }
        response = io.BytesIO(json.dumps(package_data).encode("utf-8"))

        with patch.object(
            run.linter_common.urllib.request,
            "urlopen",
            return_value=response,
        ) as urlopen:
            self.assertEqual(run.get_arch_tool_version("pylint"), "4.2.0")

        urlopen.assert_called_once()
        self.assertIn(
            "q=python-pylint", urlopen.call_args.args[0].full_url
        )

    def test_arch_version_rejects_missing_or_invalid_package(self) -> None:
        """Reject absent Arch results and versions unsafe to install."""
        for package_data in (
            {"results": []},
            {
                "results": [
                    {
                        "pkgname": "yamllint",
                        "repo": "extra",
                        "arch": "any",
                        "pkgver": "--latest",
                    }
                ]
            },
        ):
            with self.subTest(package_data=package_data):
                response = io.BytesIO(json.dumps(package_data).encode("utf-8"))
                with patch.object(
                    run.linter_common.urllib.request,
                    "urlopen",
                    return_value=response,
                ):
                    with self.assertRaises(ValueError):
                        run.get_arch_tool_version("yamllint")

    def test_pr_scope_selects_changed_files_for_each_linter(self) -> None:
        """Filter changes by tool and exclude deleted and symlink paths."""
        self.write(".github/workflows/unchanged.yml")
        self.write("unchanged.py")
        self.write("deleted.py")
        self.write("deleted.yaml")
        self.commit_all("base files")
        self.git("branch", "base")

        self.write(".github/workflows/changed.yml")
        self.write(".github/workflows/new workflow.yaml")
        self.write(".github/actions/action.yml")
        self.write("yaml file.yml")
        self.write("line\nbreak.py")
        self.write("changed.py")
        (self.repository / "deleted.py").unlink()
        (self.repository / ".github/workflows/link.yml").symlink_to(
            "changed.yml"
        )
        self.commit_all("lint changes")

        self.assertEqual(
            run.select_files(self.repository, "actionlint", "pr", "base"),
            [
                ".github/workflows/changed.yml",
                ".github/workflows/new workflow.yaml",
            ],
        )
        self.assertEqual(
            run.select_files(self.repository, "pylint", "pr", "base"),
            ["changed.py", "line\nbreak.py"],
        )
        self.assertEqual(
            run.select_files(self.repository, "yamllint", "pr", "base"),
            [
                ".github/actions/action.yml",
                ".github/workflows/changed.yml",
                ".github/workflows/new workflow.yaml",
                "yaml file.yml",
            ],
        )

    def test_pr_scope_requires_a_resolvable_base_ref(self) -> None:
        """Require a resolvable base branch before selecting changed files."""
        with self.assertRaisesRegex(ValueError, "base-ref is required"):
            run.select_files(self.repository, "pylint", "pr", "")

    def test_no_matching_files_skips_version_lookup(self) -> None:
        """Skip Arch lookups when the PR has no files for a selected tool."""
        self.write("README.md")
        self.commit_all("base README")
        self.git("branch", "base")
        self.write("README.md", "Updated\n")
        self.commit_all("README update")
        arguments = run.argparse.Namespace(
            tool="pylint",
            mode="pr",
            base_ref="base",
            repo_root=self.repository,
        )

        with patch.object(run, "get_arch_tool_version") as get_version:
            self.assertEqual(run.run(arguments), 0)

        get_version.assert_not_called()

    def test_python_linter_install_is_pinned_and_isolated(self) -> None:
        """Install and verify the exact Python package version in a venv."""
        environment = self.repository / "venv"
        completed = subprocess.CompletedProcess(args=[], returncode=0)
        installed_version = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="4.2.0\n", stderr=""
        )

        with patch.object(
            run.subprocess,
            "run",
            side_effect=[completed, completed, installed_version],
        ) as run_command:
            executable = run.prepare_python_linter(
                environment, run.TOOL_SPECS["pylint"], "4.2.0"
            )

        self.assertEqual(executable, environment / "bin" / "pylint")
        self.assertEqual(
            run_command.call_args_list[1].args[0][-1], "pylint==4.2.0"
        )
        self.assertIn("--no-cache-dir", run_command.call_args_list[1].args[0])
        self.assertIn("venv", run_command.call_args_list[1].args[0][0])

    def test_python_linter_install_failure_is_reported(self) -> None:
        """Do not fall back to a system linter after installation fails."""
        completed = subprocess.CompletedProcess(args=[], returncode=0)
        failure = subprocess.CalledProcessError(1, ["pip", "install"])

        with patch.object(
            run.subprocess, "run", side_effect=[completed, failure]
        ):
            with self.assertRaisesRegex(
                RuntimeError, "Could not install pylint"
            ):
                run.prepare_python_linter(
                    self.repository / "venv",
                    run.TOOL_SPECS["pylint"],
                    "4.2.0",
                )

    def test_actionlint_build_uses_isolated_go_paths_and_verifies_version(
        self,
    ) -> None:
        """Build actionlint without writing to global Go paths."""
        environment = self.repository / "actionlint-env"
        installed = subprocess.CompletedProcess(args=[], returncode=0)
        version = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="1.7.12\n", stderr=""
        )

        with patch.object(
            run.subprocess, "run", side_effect=[installed, version]
        ) as run_command:
            executable = run.prepare_actionlint(environment, "1.7.12")

        self.assertEqual(executable, environment / "bin" / "actionlint")
        self.assertEqual(
            run_command.call_args_list[0].args[0][-1],
            "github.com/rhysd/actionlint/cmd/actionlint@v1.7.12",
        )
        go_environment = run_command.call_args_list[0].kwargs["env"]
        self.assertEqual(go_environment["GOBIN"], str(environment / "bin"))
        self.assertEqual(
            go_environment["GOPATH"], str(environment / "go-path")
        )
        self.assertEqual(
            go_environment["GOMODCACHE"], str(environment / "module-cache")
        )

    def test_actionlint_build_uses_windows_executable_name(self) -> None:
        """Use the executable suffix expected by Go on Windows hosts."""
        installed = subprocess.CompletedProcess(args=[], returncode=0)
        version = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="1.7.12\n", stderr=""
        )

        with patch.object(run.os, "name", "nt"):
            with patch.object(
                run.subprocess, "run", side_effect=[installed, version]
            ):
                executable = run.prepare_actionlint(
                    self.repository / "actionlint-env", "1.7.12"
                )

        self.assertEqual(executable.name, "actionlint.exe")

    def test_lint_commands_use_repository_configs(self) -> None:
        """Pass project-specific actionlint and yamllint configurations."""
        executable = self.repository / "bin" / "lint"
        self.assertIn(
            str(self.repository / ".github/actionlint.yaml"),
            run.build_lint_command("actionlint", executable, self.repository),
        )
        self.assertIn(
            str(self.repository / ".yamllint.yml"),
            run.build_lint_command("yamllint", executable, self.repository),
        )

    def test_lint_failure_status_is_returned(self) -> None:
        """Propagate a linter's nonzero exit status."""
        failure = subprocess.CompletedProcess(args=[], returncode=1)

        with patch.object(run.subprocess, "run", return_value=failure):
            self.assertEqual(
                run.lint_files(
                    "yamllint",
                    self.repository / "yamllint",
                    self.repository,
                    ["changed.yml"],
                ),
                1,
            )

    def test_pylint_checks_each_file_in_a_separate_invocation(self) -> None:
        """Avoid cross-file duplicate-code reports for independent PR files."""
        success = subprocess.CompletedProcess(args=[], returncode=0)
        paths = ["first.py", "second.py"]

        with patch.object(
            run.linter_common.subprocess, "run", return_value=success
        ) as run_command:
            self.assertEqual(
                run.lint_files(
                    "pylint",
                    self.repository / "pylint",
                    self.repository,
                    paths,
                ),
                0,
            )

        self.assertEqual(run_command.call_count, 2)
        self.assertEqual(
            run_command.call_args_list[0].args[0][-1],
            str(self.repository / "first.py"),
        )
        self.assertEqual(
            run_command.call_args_list[1].args[0][-1],
            str(self.repository / "second.py"),
        )


if __name__ == "__main__":
    unittest.main()
