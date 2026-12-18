"""Tests for the standalone linter runner."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

import run


class StandaloneLinterTests(unittest.TestCase):
    """Cover changed-file selection, job coverage, and isolated execution."""

    def setUp(self) -> None:
        self.repository = Path(tempfile.mkdtemp(prefix="standalone-linter-"))
        self.addCleanup(shutil.rmtree, self.repository)
        self.git("init", "--quiet", "-b", "main")
        self.git("config", "user.name", "Standalone linter test")
        self.git("config", "user.email", "standalone-linter@example.invalid")
        self.git("config", "core.hooksPath", "/dev/null")
        self.git("config", "commit.gpgsign", "false")
        self.write("README.md")
        self.write("scripts/deleted.sh")
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", "base")
        self.base_ref = subprocess.run(
            ["git", "-C", str(self.repository), "rev-parse", "HEAD"],
            check=True,
            stdout=subprocess.PIPE,
            text=True,
        ).stdout.strip()

    def git(self, *arguments: str) -> None:
        """Run Git against this test's temporary repository."""
        subprocess.run(
            ["git", "-C", str(self.repository), *arguments],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def write(
        self, relative_path: str, content: str = "placeholder\n"
    ) -> None:
        """Write a fixture file, creating parent directories as needed."""
        file_path = self.repository / relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")

    def commit_changes(self) -> None:
        """Commit fixture changes after the base branch."""
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", "changes")

    def test_every_linter_has_an_individually_required_pr_job(self) -> None:
        """Keep every linter standalone and remove the combined job."""
        project = Path(__file__).resolve().parents[3]
        workflow = (project / ".github/workflows/pr-lint.yml").read_text(
            encoding="utf-8"
        )
        reusable_workflow = (
            project / ".github/workflows/reusable-pr-linter.yml"
        ).read_text(encoding="utf-8")
        tools = (
            *run.TOOL_SPECS,
            "sqlfluff",
            "actionlint",
            "pylint",
            "yamllint",
        )

        for tool in tools:
            with self.subTest(tool=tool):
                self.assertRegex(
                    workflow,
                    rf"(?m)^  # @@required: merge\n  lint-code-{tool}:",
                )
        for tool in run.TOOL_SPECS:
            with self.subTest(tool_input=tool):
                self.assertIn(f'tool: "{tool}"', workflow)

        self.assertIn(
            "uses: ./.github/workflows/reusable-pr-linter.yml", workflow
        )
        self.assertIn(
            "uses: ./.github/actions/standalone-linter", reusable_workflow
        )
        self.assertNotRegex(workflow, r"(?m)^  lint-code:")
        self.assertNotIn("super-linter", workflow.casefold())
        self.assertFalse(
            (project / ".github/actions/super-linter/action.yml").exists()
        )
        self.assertFalse(
            (project / ".github/linters/.yaml-lint.yml").exists()
        )

    def test_select_files_matches_each_tool_and_ignores_non_targets(
        self,
    ) -> None:
        """Select intended inputs, not arbitrary YAML for special tools."""
        fixtures = {
            "playbooks/site.yml": "---\n- hosts: all\n",
            "infra/cloudformation/template.yaml": "Resources: {}\n",
            "scripts/space name\n.sh": "#!/bin/sh\ntrue\n",
            "styles/site.css": "body { color: red; }\n",
            "Dockerfile.dev": "FROM scratch\n",
            ".env.example": "KEY=value\n",
            "src/example.ts": "export const value = 1;\n",
            "src/settings.json": "{}\n",
            "docs/guide.md": "# Guide\n",
            "scripts/check.ps1": "Write-Output 'ok'\n",
            "src/example.py": "print('ok')\n",
            "schemas/data.xml": "<root />\n",
            "ordinary.yml": "value: true\n",
            "ordinary.json": "{}\n",
            "scripts/real.sh": "#!/bin/sh\ntrue\n",
        }
        for relative_path, content in fixtures.items():
            self.write(relative_path, content)
        (self.repository / "scripts/link.sh").symlink_to("real.sh")
        (self.repository / "scripts/deleted.sh").unlink()
        self.commit_changes()

        expected = {
            "ansible-lint": ["playbooks/site.yml"],
            "shellcheck": [
                "scripts/real.sh",
                "scripts/space name\n.sh",
            ],
            "cfn-lint": ["infra/cloudformation/template.yaml"],
            "stylelint": ["styles/site.css"],
            "hadolint": ["Dockerfile.dev"],
            "dockerfilelint": ["Dockerfile.dev"],
            "dotenv-linter": [".env.example"],
            "eslint": ["src/example.ts"],
            "jsonlint": ["ordinary.json", "src/settings.json"],
            "markdownlint": ["docs/guide.md"],
            "psscriptanalyzer": ["scripts/check.ps1"],
            "flake8": ["src/example.py"],
            "xmllint": ["schemas/data.xml"],
        }
        for tool, expected_files in expected.items():
            with self.subTest(tool=tool):
                self.assertEqual(
                    run.select_files(
                        self.repository, tool, "pr", self.base_ref
                    ),
                    expected_files,
                )

        self.assertEqual(
            run.select_files(
                self.repository, "shellcheck", "pr", self.base_ref
            ),
            ["scripts/real.sh", "scripts/space name\n.sh"],
        )

    def test_unmatched_yaml_is_not_sent_to_ansible_or_cfn_lint(self) -> None:
        """Only conventional Ansible and CloudFormation inputs match."""
        self.write("config/application.yml", "setting: true\n")
        self.write("config/application.json", "{}\n")
        self.commit_changes()

        self.assertEqual(
            run.select_files(
                self.repository, "ansible-lint", "pr", self.base_ref
            ),
            [],
        )
        self.assertEqual(
            run.select_files(self.repository, "cfn-lint", "pr", self.base_ref),
            [],
        )

    def test_no_matching_files_skip_without_docker(self) -> None:
        """A tool with no changed inputs does not require Docker or setup."""
        self.write("config/application.yml", "setting: true\n")
        self.commit_changes()

        with patch.object(run.shutil, "which", return_value=None):
            run.run_linter(self.repository, "ansible-lint", self.base_ref)

    def test_arch_tool_resolves_version_and_runs_expected_container(
        self,
    ) -> None:
        """Install the exact current Arch package version."""
        self.write("scripts/check.sh", "#!/bin/sh\ntrue\n")
        self.write("schemas/data.xml", "<root />\n")
        self.commit_changes()

        real_run = subprocess.run

        def run_docker(command: list[str], **kwargs: object) -> object:
            if command[0] == "docker":
                return None
            return real_run(command, **kwargs)

        with (
            patch.object(run.shutil, "which", return_value="/usr/bin/docker"),
            patch.object(
                run.linter_common,
                "get_arch_package_version",
                return_value="1.2.3",
            ) as get_version,
            patch.object(
                run.subprocess, "run", side_effect=run_docker
            ) as docker_run,
        ):
            run.run_linter(self.repository, "shellcheck", self.base_ref)
            run.run_linter(self.repository, "xmllint", self.base_ref)

        self.assertEqual(
            get_version.call_args_list,
            [call("shellcheck", "extra"), call("libxml2", "core")],
        )
        command = docker_run.call_args_list[-1].args[0]
        self.assertIn("ARCH_PACKAGE=libxml2", command)
        self.assertIn("ARCH_PACKAGE_VERSION=1.2.3", command)
        self.assertIn("Using Arch package", " ".join(command))
        self.assertEqual(command[-1], "./schemas/data.xml")

    def test_arch_version_lookup_failure_is_not_silently_ignored(self) -> None:
        """Fail rather than use a stale or unverified installed version."""
        self.write("scripts/check.sh", "#!/bin/sh\ntrue\n")
        self.commit_changes()

        with (
            patch.object(run.shutil, "which", return_value="/usr/bin/docker"),
            patch.object(
                run.linter_common,
                "get_arch_package_version",
                side_effect=ValueError("metadata unavailable"),
            ),
            self.assertRaisesRegex(ValueError, "metadata unavailable"),
        ):
            run.run_linter(self.repository, "shellcheck", self.base_ref)

    def test_large_changed_file_sets_run_in_argument_safe_batches(
        self,
    ) -> None:
        """Split long changed-file lists into separate bounded containers."""
        self.write("scripts/first.sh", "#!/bin/sh\ntrue\n")
        self.write("scripts/second.sh", "#!/bin/sh\ntrue\n")
        self.commit_changes()

        real_run = subprocess.run

        def run_docker(command: list[str], **kwargs: object) -> object:
            if command[0] == "docker":
                return None
            return real_run(command, **kwargs)

        with (
            patch.object(run.shutil, "which", return_value="/usr/bin/docker"),
            patch.object(run.linter_common, "MAX_ARGUMENT_BYTES", 1),
            patch.object(
                run.linter_common,
                "get_arch_package_version",
                return_value="1.2.3",
            ),
            patch.object(
                run.subprocess, "run", side_effect=run_docker
            ) as docker_run,
        ):
            run.run_linter(self.repository, "shellcheck", self.base_ref)

        commands = [
            invocation.args[0]
            for invocation in docker_run.call_args_list
            if invocation.args[0][0] == "docker"
        ]
        self.assertEqual(len(commands), 2)
        self.assertEqual(
            {command[-1] for command in commands},
            {"./scripts/first.sh", "./scripts/second.sh"},
        )

    def test_container_failure_is_reported(self) -> None:
        """Propagate a linter or package-install failure as a job failure."""
        self.write("scripts/check.sh", "#!/bin/sh\ntrue\n")
        self.commit_changes()
        real_run = subprocess.run

        def fail_docker(command: list[str], **kwargs: object) -> object:
            if command[0] == "docker":
                raise subprocess.CalledProcessError(1, command)
            return real_run(command, **kwargs)

        with (
            patch.object(run.shutil, "which", return_value="/usr/bin/docker"),
            patch.object(
                run.linter_common,
                "get_arch_package_version",
                return_value="1.2.3",
            ),
            patch.object(run.subprocess, "run", side_effect=fail_docker),
            self.assertRaisesRegex(RuntimeError, "shellcheck failed"),
        ):
            run.run_linter(self.repository, "shellcheck", self.base_ref)

    def test_docker_commands_mount_read_only_and_keep_paths_as_arguments(
        self,
    ) -> None:
        """Keep paths as arguments and mount the checkout read-only."""
        files = ["scripts/has space\nand newline.sh"]
        for tool in run.TOOL_SPECS:
            with self.subTest(tool=tool):
                command = run.build_docker_command(
                    self.repository, tool, files, "1.2.3"
                )
                self.assertEqual(command.count("--volume"), 1)
                self.assertTrue(
                    any(
                        argument.endswith(":/workspace:ro")
                        for argument in command
                    )
                )
                self.assertIn("./scripts/has space\nand newline.sh", command)

        hadolint = run.build_docker_command(
            self.repository, "hadolint", ["Dockerfile"], ""
        )
        self.assertLess(
            hadolint.index("--workdir"),
            hadolint.index("hadolint/hadolint:latest"),
        )

    def test_commands_use_repository_linter_configurations(self) -> None:
        """Use the centralized configurations supported by each tool."""
        expected_arguments = {
            "ansible-lint": "--config-file .ansible-lint",
            "cfn-lint": "--config-file .cfnlintrc.yaml --template",
            "stylelint": "--config .stylelintrc.yml",
            "hadolint": "--config .hadolint.yaml",
            "markdownlint": "--config .markdownlint.yml",
        }
        for tool, expected in expected_arguments.items():
            with self.subTest(tool=tool):
                command = run.build_docker_command(
                    self.repository, tool, ["fixture"], "1.2.3"
                )
                self.assertIn(expected, " ".join(command))


if __name__ == "__main__":
    unittest.main()
