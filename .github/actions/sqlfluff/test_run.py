"""Tests for the shared SQLFluff runner."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

import run


class SqlFluffRunnerTests(unittest.TestCase):
    """Cover version lookup, file selection, setup failures, and linting."""

    def test_sqlfluff_has_its_own_required_pr_lint_job(self) -> None:
        """Run SQLFluff separately from the remaining Super-Linter checks."""
        repository = Path(__file__).resolve().parents[3]
        super_linter_action = (
            repository / ".github/actions/super-linter/action.yml"
        ).read_text(encoding="utf-8")
        workflow = (repository / ".github/workflows/pr-lint.yml").read_text(
            encoding="utf-8"
        )

        self.assertNotIn("sqlfluff", super_linter_action.casefold())
        self.assertRegex(
            workflow,
            r"(?m)^  # @@required: merge\n  lint-code-sqlfluff:",
        )
        self.assertIn("uses: ./.github/actions/sqlfluff", workflow)

    def setUp(self) -> None:
        self.repository = Path(tempfile.mkdtemp(prefix="sqlfluff-test-"))
        self.addCleanup(shutil.rmtree, self.repository)
        self.git("init", "--quiet")
        self.git("config", "user.name", "SQLFluff test")
        self.git("config", "user.email", "sqlfluff-test@example.invalid")
        self.git("config", "core.hooksPath", "/dev/null")
        self.git("config", "commit.gpgsign", "false")

    def git(self, *arguments: str) -> None:
        """Run Git against this test's temporary repository."""
        subprocess.run(
            ["git", "-C", str(self.repository), *arguments],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def write(self, relative_path: str, content: str = "SELECT 1;\n") -> None:
        """Write a fixture file, creating its parent directories as needed."""
        file_path = self.repository / relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")

    def commit_all(self, message: str) -> None:
        """Commit all fixture changes without using host-level Git hooks."""
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", message)

    def test_arch_version_uses_arch_extra_package(self) -> None:
        """Choose the x86_64 Arch Extra SQLFluff package version."""
        package_data = {
            "results": [
                {
                    "pkgname": "unrelated",
                    "repo": "extra",
                    "arch": "x86_64",
                    "pkgver": "99.0",
                },
                {
                    "pkgname": "sqlfluff",
                    "repo": "extra",
                    "arch": "aarch64",
                    "pkgver": "4.5.0",
                },
                {
                    "pkgname": "sqlfluff",
                    "repo": "extra",
                    "arch": "x86_64",
                    "pkgver": "4.6.0",
                },
            ]
        }
        response = io.BytesIO(json.dumps(package_data).encode("utf-8"))

        with patch.object(
            run.linter_common.urllib.request,
            "urlopen",
            return_value=response,
        ) as urlopen:
            self.assertEqual(run.get_arch_sqlfluff_version(), "4.6.0")

        urlopen.assert_called_once()
        self.assertIn(
            "archlinux.org/packages/search/json/",
            urlopen.call_args.args[0].full_url,
        )

    def test_arch_version_rejects_missing_or_invalid_package(self) -> None:
        """Reject missing Arch results and versions unsafe to install."""
        for package_data in (
            {"results": []},
            {
                "results": [
                    {
                        "pkgname": "sqlfluff",
                        "repo": "extra",
                        "arch": "x86_64",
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
                        run.get_arch_sqlfluff_version()

    def test_workspace_scope_skips_ignored_generated_deleted_and_symlink_files(
        self,
    ) -> None:
        """Exclude ignored, generated, deleted, and symlink SQL files."""
        self.write(".gitignore", "ignored/\n")
        self.write("src/kept.sql")
        self.write("src/space name.SQL")
        self.write("bin/generated.sql")
        self.write("Obj/generated.sql")
        self.write("deleted.sql")
        self.write("ignored/tracked.sql")
        self.repository.joinpath("link.sql").symlink_to("src/kept.sql")
        self.commit_all("base files")

        (self.repository / "deleted.sql").unlink()
        self.write("ignored/untracked.sql")
        self.write("untracked path/new file.sql")

        self.assertEqual(
            run.select_sql_files(self.repository, "workspace"),
            [
                "src/kept.sql",
                "src/space name.SQL",
                "untracked path/new file.sql",
            ],
        )

    def test_pr_scope_includes_changed_and_added_sql_but_not_deleted_files(
        self,
    ) -> None:
        """Include changed SQL, including under bin, but not deleted SQL."""
        self.write("unchanged.sql")
        self.write("changed.sql")
        self.write("deleted.sql")
        self.write("notes.md", "Before\n")
        self.commit_all("base files")
        self.git("branch", "base")

        self.write("changed.sql", "SELECT 2;\n")
        self.write("added path/added file.sql")
        self.write("line\nbreak.sql")
        self.write("bin/pr-generated.sql")
        self.write("notes.md", "After\n")
        (self.repository / "deleted.sql").unlink()
        self.commit_all("SQL changes")

        self.assertEqual(
            run.select_sql_files(self.repository, "pr", "base"),
            [
                "added path/added file.sql",
                "bin/pr-generated.sql",
                "changed.sql",
                "line\nbreak.sql",
            ],
        )

    def test_pr_scope_requires_a_resolvable_base_ref(self) -> None:
        """Require a base ref before selecting changed SQL files."""
        with self.assertRaisesRegex(ValueError, "base-ref is required"):
            run.select_sql_files(self.repository, "pr")

    def test_sqlfluff_install_is_pinned_to_arch_version_in_virtual_environment(
        self,
    ) -> None:
        """Install the exact Arch version in a new virtual environment."""
        environment = self.repository / "venv"
        completed = subprocess.CompletedProcess(args=[], returncode=0)
        installed_version = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="4.6.0\n",
            stderr="",
        )

        with patch.object(
            run.linter_common.subprocess,
            "run",
            side_effect=[completed, completed, installed_version],
        ) as run_command:
            executable = run.prepare_sqlfluff(environment, "4.6.0")

        self.assertEqual(executable, environment / "bin" / "sqlfluff")
        self.assertEqual(
            run_command.call_args_list[1].args[0][-1], "sqlfluff==4.6.0"
        )
        self.assertIn("--no-cache-dir", run_command.call_args_list[1].args[0])
        self.assertIn("venv", run_command.call_args_list[1].args[0][0])

    def test_sqlfluff_install_failure_is_reported(self) -> None:
        """Fail clearly when pip cannot install the requested version."""
        completed = subprocess.CompletedProcess(args=[], returncode=0)
        failure = subprocess.CalledProcessError(1, ["pip", "install"])

        with patch.object(
            run.linter_common.subprocess,
            "run",
            side_effect=[completed, failure],
        ):
            with self.assertRaisesRegex(
                RuntimeError, "Could not install SQLFluff 4.6.0"
            ):
                run.prepare_sqlfluff(self.repository / "venv", "4.6.0")

    def test_sqlfluff_lint_failure_is_reported(self) -> None:
        """Return a nonzero SQLFluff lint status to the caller."""
        failure = subprocess.CompletedProcess(args=[], returncode=1)
        with patch.object(
            run.linter_common.subprocess,
            "run",
            return_value=failure,
        ) as run_command:
            exit_code = run.lint_sql_files(
                self.repository / "sqlfluff",
                self.repository,
                ["name with spaces.sql"],
            )

        self.assertEqual(exit_code, 1)
        self.assertEqual(run_command.call_count, 1)
        self.assertEqual(
            run_command.call_args.args[0][-1],
            str(self.repository / "name with spaces.sql"),
        )

    def test_arch_metadata_failure_fails_without_falling_back(self) -> None:
        """Fail without a fallback when Arch metadata is unavailable."""
        stderr = io.StringIO()
        with (
            patch.object(
                run, "select_sql_files", return_value=["changed.sql"]
            ),
            patch.object(
                run,
                "get_arch_sqlfluff_version",
                side_effect=URLError("offline"),
            ),
            redirect_stderr(stderr),
        ):
            exit_code = run.main(
                ["--mode", "workspace", "--repo-root", str(self.repository)]
            )

        self.assertEqual(exit_code, 1)
        self.assertIn("SQLFluff failed", stderr.getvalue())
        self.assertIn("offline", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
