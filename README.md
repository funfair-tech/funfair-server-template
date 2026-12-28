# funfair-server-template

Template repository for C# / server code

## Build Status

<!-- Add in significant CI badges for your repo here. -->
<!-- For example, if you have a pre-release and release workflow, -->
<!-- add both badges. -->
<!-- When using this template, make sure the badge URLs point -->
<!-- to the ones in this repo. -->

| Branch  | Status                                                       |
|---------|--------------------------------------------------------------|
| main    | [![Build: Pre-Release][pre-release-img]][pre-release-link]   |
| release | [![Build: Release][release-img]][release-link]               |

## Documentation

See [NuGet Trusted Publishing][nuget-trusted-publishing] for the nuget.org and repository secret configuration a repository derived from this template needs to publish packages.

## AWS credentials: ECS task role

Services must not use long-lived IAM user access keys (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_KEY`). Give the ECS task a task role instead, so the container receives short-lived credentials that rotate automatically.

- Create a per-service `AWS::IAM::Role` trusted by `ecs-tasks.amazonaws.com`, with an inline policy granting only the permissions that service needs (for example `cloudformation:DescribeStacks` and the specific `sns` actions it uses).
- Reference it from the ECS task definition as `TaskRoleArn` (this is separate from `ExecutionRoleArn`, which ECS itself uses to pull images and read secrets).
- `cloudformation-deploy` passes `--capabilities CAPABILITY_IAM`, so stacks may create the role. Use `CAPABILITY_NAMED_IAM` instead only if a template sets an explicit `RoleName`.
- Construct AWS SDK clients with the default credential chain (no `BasicAWSCredentials`) so the task role is picked up automatically. For local development supply credentials through environment variables or an AWS profile.
- Remove the access-key and secret-key settings and their `Secrets` entries once a service has moved over, then rotate and delete the old IAM user keys.

```json
{
  "ServiceTaskRole": {
    "Type": "AWS::IAM::Role",
    "Properties": {
      "AssumeRolePolicyDocument": {
        "Version": "2012-10-17",
        "Statement": [
          {
            "Effect": "Allow",
            "Principal": { "Service": "ecs-tasks.amazonaws.com" },
            "Action": "sts:AssumeRole"
          }
        ]
      },
      "Policies": [
        {
          "PolicyName": "service-access",
          "PolicyDocument": {
            "Version": "2012-10-17",
            "Statement": [
              {
                "Effect": "Allow",
                "Action": ["cloudformation:DescribeStacks"],
                "Resource": "*"
              }
            ]
          }
        }
      ]
    }
  },
  "TaskDefinition": {
    "Type": "AWS::ECS::TaskDefinition",
    "Properties": {
      "TaskRoleArn": { "Fn::GetAtt": ["ServiceTaskRole", "Arn"] }
    }
  }
}
```

## Workflow runners

Every job, apart from those listed under Exceptions below, reads its `runs-on` from a repository (or organisation) variable for its workflow's category:

- `PRE_RELEASE_BUILD_ENVIRONMENT` (build): `build-and-publish-pre-release.yml`.
- `RELEASE_BUILD_ENVIRONMENT` (build): `build-and-publish-release.yml`.
- `CHECK_ENVIRONMENT` (check): `pr-lint.yml`, `pr-update.yml`, `test-check-no-files-actions.yml`, `test-dotnet-tool-run-action.yml`,
  `test-changelog-unreleased-action.yml`, `test-check-checkout-persist-credentials.yml`, `test-check-attestation-steps-guarded.yml`,
  `test-check-repo-visibility-valid.yml`, `test-check-required-tags.yml`, `test-check-no-em-dashes.yml`, `test-lint-embedded-scripts.yml`,
  `test-verify-attestation-action.yml`, `check-composite-action-versions.yml`.
- `DEPLOY_ENVIRONMENT` (deploy): `deploy.yml`.
- `MAINTENANCE_ENVIRONMENT` (maintenance): `pull-request.yml`, `branch-protection-sync.yml`, `create-prs-for-stale-branches.yml`,
  `missing-releases.yml`, `on-pr-closed.yml`, `update-labels.yml`, `approve-dependabot.yml`, `dependabot.yml`, `dotnet-version.yml`,
  `linter-versions.yml`.

Variable values:

- A value is a single runner label (for example `ubuntu-latest`) or a JSON array of labels,
  for example `["self-hosted","linux","build"]`; a value starting with `[` is parsed as JSON.
- An unset variable defaults to `ubuntu-latest`.

Exceptions:

- Every `pr-lint.yml`, `test-check-no-files-actions.yml`, `test-dotnet-tool-run-action.yml`, `test-changelog-unreleased-action.yml`,
  `test-check-checkout-persist-credentials.yml`, `test-check-attestation-steps-guarded.yml`,
  `test-check-repo-visibility-valid.yml`, `test-check-required-tags.yml`, `test-check-no-em-dashes.yml`, `test-lint-embedded-scripts.yml` and
  `test-verify-attestation-action.yml` job runs a pull request from a fork on `ubuntu-latest`, whatever `CHECK_ENVIRONMENT` says.
- `pr-update.yml` skips pull requests from forks. `pr-update-fork.yml` records each fork pull request's number as an
  artifact, and `pr-update-fork-apply.yml`, which runs on `workflow_run` when that completes, labels and assigns it.
  Both always run on `ubuntu-latest`, reading no variable: the first runs an untrusted pull request's workflow and the
  second holds a writable token while handling one.
- `on-pr-closed.yml` skips pull requests from forks, because their read-only token cannot delete caches;
  those caches are left to expire.
- `approve-dependabot.yml` skips pull requests from forks, because it must never approve or auto-merge one.
- In `build-and-publish-pre-release.yml`, the `define-build-version` and `build-pre-release` jobs run on `ubuntu-latest`
  for a fork pull request and an in-repo pull request run that does not build. `define-build-version` also does for a
  Dependabot build, and `build-pre-release` also does after a failed or cancelled `define-build-version`.

The fork exceptions in `pr-lint.yml`, `test-check-no-files-actions.yml`, `test-dotnet-tool-run-action.yml`,
`test-changelog-unreleased-action.yml`, `test-check-checkout-persist-credentials.yml`, `test-check-attestation-steps-guarded.yml`,
`test-check-repo-visibility-valid.yml`, `test-check-required-tags.yml`, `test-check-no-em-dashes.yml`, `test-lint-embedded-scripts.yml`,
`test-verify-attestation-action.yml`, `pr-update.yml`, `on-pr-closed.yml`, `approve-dependabot.yml` and `build-and-publish-pre-release.yml` are best effort, not an enforced boundary. A `pull_request` run uses the workflow
files from the pull request's merge ref, so a fork can edit those guards in its own copy and pick a self-hosted label.
`pr-update-fork.yml` is a `pull_request` workflow too, so a fork can edit it, and `pr-update-fork-apply.yml` treats its
artifact as untrusted: it checks the pull request number against the pull request's head repository and commits
before using it. `pr-update-fork-apply.yml` itself runs on `workflow_run` from the default branch, so a fork cannot
change it and its guards are enforced. Two repository or organisation settings are what actually keep fork pull requests off
self-hosted runners:

- "Require approval for fork pull request workflows", set to all external contributors.
- Restrict self-hosted runner groups so that public repositories and fork pull requests cannot use them.

### Secrets on fork pull requests

The workflows never pass a secret to a pull request from a fork, even in a private repository that sends secrets
to fork pull request workflows. A fork pull request gets only `github.token`, which GitHub makes read-only
for fork pull requests by default:

- `pr-lint.yml` reads no secret for any pull request: the only token its jobs use is `github.token`.
- `build-and-publish-pre-release.yml` blanks every secret input to the build action except the NuGet feed, which
  falls back to the public `https://api.nuget.org/v3/index.json`. It uses `github.token` as its token, does not
  publish, and skips every step of the `define-build-version` job that needs `SOURCE_PUSH_TOKEN`, using a local version.
- The build action passes the AWS and Docker Hub credentials to `docker-setup` only when it publishes, so a fork
  pull request's Docker image must build from public base images.
- `pr-update.yml`, `on-pr-closed.yml` and `approve-dependabot.yml` skip fork pull requests, and `pr-update-fork.yml` and
  `pr-update-fork-apply.yml` read no secret.
- The `build-pre-release` job in `build-and-publish-pre-release.yml` and the `lint-code-poutine` job in `pr-lint.yml`
  request write permissions, so their checkout never keeps `github.token` in the git config, for a fork pull request
  or any other run.

Like the runner guards, these are best effort for `pull_request` workflows, because a fork can edit its own copy.
Workflow permissions cannot be set per event, so a fork pull request run asks for the same scopes as an in-repo run.
The enforced controls are repository settings. Public repositories never send secrets or write tokens to fork pull
requests. For a private repository, the settings are in the organisation or repository settings under Actions, then
General, in the "Fork pull request workflows in private repositories" section, which GitHub shows only for private
repositories:

- "Run workflows from fork pull requests": while this is off, the repository never runs fork pull request
  workflows, so none of the fork handling above applies.
- "Send write tokens to workflows from fork pull requests" and "Send secrets and variables to workflows from fork
  pull requests" appear only once "Run workflows from fork pull requests" is on. If it is turned on, both must stay off.

"Require approval for fork pull request workflows", set to require approval for all external contributors, means a
maintainer approves each run before it starts. That approval is what keeps an edited fork workflow off self-hosted
runners, so review any change under `.github/` before approving the run.

### Dependabot secrets

`approve-dependabot.yml` approves Dependabot pull requests and enables auto-merge on them with `SOURCE_PUSH_TOKEN`.
It runs on `pull_request`, and a run that Dependabot triggers reads Dependabot secrets, not Actions secrets, so
`SOURCE_PUSH_TOKEN` must also be set as a Dependabot secret, for example:

```bash
gh secret set SOURCE_PUSH_TOKEN --app dependabot -R <owner>/<repo>
```

Run it for each repository built from this template. Without it the workflow's "Check Required Secrets" step fails
and names the missing Dependabot secret.

No workflow uses the `pull_request_target` trigger, because GitHub's default Actions event policy blocks it on public
repositories. The `no-privileged-pull-request-trigger` job in `pr-lint.yml` fails a pull request that adds it to any
file under `.github/workflows/`.

## PR lint jobs

Each PR linter runs in its own required `lint-code-<tool>` job; Super-Linter is not used. The tool set and file
triggers follow the "Super-linter equivalent" table of `credfeto-global-pre-commit`, except for `lint-code-github-script`
and `lint-code-shellcheck-actions`, which have no counterpart in the global pre-commit hooks yet;
[credfeto-global-pre-commit issue 398][credfeto-global-pre-commit-issue-398] tracks adding
them. Each job calls a composite action
at `.github/actions/lint-<tool>/action.yml` that holds its logic inline (the npm jobs take their Node and npm
setup from the `npm-install` action, and the Python jobs their Python from the `python-install` action, both described
below), except the jobs for the `pre-commit-hooks` PyPI package's hooks, which use the shared `lint-pre-commit-hook`
action for its read-only checks and the shared `lint-pre-commit-hooks-fixer` action for its fixers (both described
below). Every job except `lint-code-ansible-lint`, which lints the whole repository except `.github`,
lists every tracked file in the repository that its files rule matches with the `select-files` action (described
below), whether or not the pull request changed it, skips with an `ℹ️` message when none match, without installing or running anything
(a job that selects by file type installs only Python and `identify` to decide that, never its linter),
and otherwise installs the tool and lints those files with the repository's configuration. Nothing runs in a
container.

Each action pins its tool to an exact version in its `version` input default; callers pass none. `pre-commit-hooks` is
pinned once, in the `lint-pre-commit-hooks-install` action that both shared actions install it through, `cfn-lint`
once, in the `cfn-lint-install` action that `lint-cfn-lint` and the deployment's `cfn-lint` action install it
through, `shellcheck-py` once, in the `lint-shellcheck-install` action that `lint-actionlint`, `lint-shellcheck` and
`lint-shellcheck-actions` install it through, `eslint`, `@typescript-eslint/parser`, `typescript` and `jiti` once, in the
`lint-eslint-install` action that `lint-eslint` and `lint-github-script` install them through, and `@eslint/js` and
`globals` once, in `lint-github-script`, the only action that uses them. Tools are
installed under the runner's temporary folder and removed when the job ends:

<!-- Sort order: alphabetical by job name, ascending, case-insensitive -->

| Job | Tool and source | Files |
| --- | --- | --- |
| `lint-code-actionlint` | actionlint release binary, installed by the shared `install-release-binary` action (see below) and verified against the SHA-256 inputs pinned in the action, with ShellCheck from the `shellcheck-py` PyPI package for `run:` scripts, installed by the shared `lint-shellcheck-install` action (see below) and run through the shared `run-shellcheck-wrapper` action (see below) under the global `run-shellcheck` script's memory and time caps, as the global hook's `actionlint -shellcheck=run-shellcheck` does | `*.yml/yaml` anywhere under `.github/workflows` |
| `lint-code-ansible-lint` | pinned `ansible-lint` and `ansible` from PyPI (no Galaxy requests) | The whole repository except `.github` on every pull request, as the global pre-commit hook's `ansible-lint -v --force-color --exclude .github` does |
| `lint-code-cfn-lint` | `cfn-lint` from PyPI, installed by the shared `cfn-lint-install` action (see below) | `*.yaml/yml/json/template` (in that case) whose content contains `AWSTemplateFormatVersion` |
| `lint-code-check-compose-volumes` | `actions/github-script`, with the check inline in `.github/actions/lint-check-compose-volumes` (see below) | `compose.yml/yaml`, `docker-compose.yml/yaml` and `[docker-]compose.<suffix>.yml/yaml`, as the global pre-commit hook's `files` regular expression takes them |
| `lint-code-check-end-of-file` | `end-of-file-fixer` from the `pre-commit-hooks` PyPI package, run by the shared `lint-pre-commit-hooks-fixer` action (see below), so it only reports the files it would change and never changes the checkout | Text files, as pre-commit's `identify` tags them (see `filter-file-types` below), except the root `CHANGELOG.md`, as the global pre-commit hook's `exclude` does |
| `lint-code-check-executables-have-shebangs` | `check-executables-have-shebangs` from the `pre-commit-hooks` PyPI package, run by the shared `lint-pre-commit-hook` action (see below) | Executable text files, as pre-commit's `identify` tags them (see `filter-file-types` below), with no exclusions, because the global pre-commit hook has no `exclude` |
| `lint-code-check-json` | `check-json` from the `pre-commit-hooks` PyPI package, run by the shared `lint-pre-commit-hook` action (see below) | JSON files, as pre-commit's `identify` tags them (see `filter-file-types` below) |
| `lint-code-check-mixed-line-ending` | `mixed-line-ending` from the `pre-commit-hooks` PyPI package, run by the shared `lint-pre-commit-hooks-fixer` action (see below) with no arguments, as the global pre-commit hook gives it none, so it uses its default `--fix=auto` and fails a file whose lines do not all end the same way (LF, CRLF or CR) | Text files, as pre-commit's `identify` tags them (see `filter-file-types` below), including `CHANGELOG.md`, because the global pre-commit hook has no `exclude` |
| `lint-code-check-msbuild-path-separator` | `actions/github-script`, with the check inline in `.github/actions/lint-check-msbuild-path-separator` (see below) | `*.props`, `*.targets`, `*.csproj` and `*.slnx` (in that case), as the global pre-commit hook's `files` regular expression takes them, so `.sln` is not checked |
| `lint-code-check-shebang-scripts-are-executable` | `check-shebang-scripts-are-executable` from the `pre-commit-hooks` PyPI package, run by the shared `lint-pre-commit-hook` action (see below), which fails a file that starts with `#!` but whose mode in the git index is not executable | Text files, as pre-commit's `identify` tags them (see `filter-file-types` below), including `CHANGELOG.md`, because the global pre-commit hook has no `exclude` |
| `lint-code-check-toml` | `check-toml` from the `pre-commit-hooks` PyPI package, run by the shared `lint-pre-commit-hook` action (see below) | TOML files, as pre-commit's `identify` tags them (see `filter-file-types` below) |
| `lint-code-check-trailing-whitespace` | `trailing-whitespace-fixer` from the `pre-commit-hooks` PyPI package, run by the shared `lint-pre-commit-hooks-fixer` action (see below) with no arguments, as the global pre-commit hook gives it none, so it strips every trailing whitespace character and keeps no Markdown two-space line break | Text files, as pre-commit's `identify` tags them (see `filter-file-types` below), including `CHANGELOG.md`, because the global pre-commit hook has no `exclude` |
| `lint-code-check-xml` | `check-xml` from the `pre-commit-hooks` PyPI package, run by the shared `lint-pre-commit-hook` action (see below) | XML files, as pre-commit's `identify` tags them (see `filter-file-types` below) |
| `lint-code-check-yaml` | `check-yaml` from the `pre-commit-hooks` PyPI package, run by the shared `lint-pre-commit-hook` action (see below) with `--unsafe`, so it checks the syntax without loading the values and accepts custom tags such as `!Ref` | YAML files, as pre-commit's `identify` tags them (see `filter-file-types` below) |
| `lint-code-check-zone-files` | the global pre-commit hook's own `check-zone-files`, `check-zone-names` and `zone_files.py` scripts, carried unchanged inside `.github/actions/lint-check-zone-files` (see below), with `named-checkzone` provided by the runner, or from the `bind9-utils` apt package when the runner has none | `*.db` (in that case), as the global pre-commit hook's `files` regular expression takes them; the check itself then keeps only the BIND zone files among them |
| `lint-code-composite-action-lint` | `composite-action-lint` built with a pinned `go install` | `*.yml/yaml` anywhere under `.github/actions` |
| `lint-code-detect-private-key` | `detect-private-key` from the `pre-commit-hooks` PyPI package, run by the shared `lint-pre-commit-hook` action (see below) | Text files, as pre-commit's `identify` tags them (see `filter-file-types` below), except `certs/<name>.local.pem/key` and `certs/localhost.pem/key`, as the global pre-commit hook's `exclude` does |
| `lint-code-dotenv-linter` | dotenv-linter release binary, installed by the shared `install-release-binary` action (see below) and verified against the SHA-256 inputs pinned in the action | `.env` / `.env.<suffix>` |
| `lint-code-eslint` | `eslint`, `@typescript-eslint/parser`, `typescript` and `jiti` from npm, installed by the shared `lint-eslint-install` action (see below) | `*.js/jsx/ts/tsx`; skipped without an `eslint.config.*` flat config in the root or `src`; only `src` is linted when the root has none |
| `lint-code-flake8` | `flake8` from PyPI | Python files, as pre-commit's `identify` tags them (see `filter-file-types` below) |
| `lint-code-github-script` | ESLint's `Linter` class with `@eslint/js`'s recommended rules, run by the shared `lint-github-script` action (see below), with `eslint` from npm installed by the shared `lint-eslint-install` action (see below), `@eslint/js` and `globals` from npm, and the scripts extracted by the shared `extract-embedded-scripts` action (see below) | The `actions/github-script` `script:` bodies in `*.yml/yaml` (in that case) anywhere under `.github/workflows` or `.github/actions` whose content contains `actions/github-script@` |
| `lint-code-hadolint` | Hadolint release binary, installed by the shared `install-release-binary` action (see below) and verified against the SHA-256 inputs pinned in the action | `Dockerfile*` |
| `lint-code-markdownlint` | `markdownlint-cli` from npm | Markdown files, as pre-commit's `identify` tags them (see `filter-file-types` below), except the root `CHANGELOG.md`, as the global pre-commit hook's `exclude` does |
| `lint-code-package-lock` | `actions/github-script`, with the check inline in `.github/actions/lint-package-lock` (see below) | `package-lock.json` |
| `lint-code-pylint` | `pylint` from PyPI | Python files, as pre-commit's `identify` tags them (see `filter-file-types` below) |
| `lint-code-shellcheck` | ShellCheck from the `shellcheck-py` PyPI package, installed by the shared `lint-shellcheck-install` action (see below) and run through the shared `run-shellcheck-wrapper` action (see below), a port of the global `run-shellcheck` script: one process per file, under its memory and time caps; it fails with exit 1 for findings and 2 when a file could not be checked | Shell scripts, as pre-commit's `identify` tags them (see `filter-file-types` below), and dotless regular files whose first line is a `# shellcheck shell=...` directive |
| `lint-code-shellcheck-actions` | ShellCheck from the `shellcheck-py` PyPI package, run by the shared `lint-shellcheck-actions` action (see below) with the arguments actionlint uses for workflow `run:` scripts, installed by the shared `lint-shellcheck-install` action (see below) and run through the shared `run-shellcheck-wrapper` action (see below) under the global `run-shellcheck` script's memory and time caps, with the scripts extracted by the shared `extract-embedded-scripts` action (see below) | The `bash` and `sh` `run:` bodies in `*.yml/yaml` (in that case) anywhere under `.github/actions` whose content has a `shell: bash` or `shell: sh` line; workflow `run:` scripts are left to `lint-code-actionlint` |
| `lint-code-sqlfluff` | `sqlfluff` from PyPI | `*.sql` |
| `lint-code-stylelint` | `stylelint` and `stylelint-config-standard` from npm | `*.css` |
| `lint-code-trivy` | Trivy release binary, installed by the shared `install-release-binary` action (see below) and verified against the SHA-256 inputs pinned in the action | The whole repository, scanned once for HIGH and CRITICAL dependency vulnerabilities, when any `package-lock.json`, `packages.lock.json`, `go.sum`, `requirements*.txt`, `Gemfile.lock`, `poetry.lock` or `Pipfile.lock` is tracked, as the global pre-commit hook does |
| `lint-code-xmllint` | `xmllint` provided by the runner, or from the `libxml2-utils` apt package when the runner has none | XML files, as pre-commit's `identify` tags them (see `filter-file-types` below) |
| `lint-code-yamllint` | `yamllint` from PyPI | YAML files, as for `lint-code-check-yaml` |

PyPI tools are installed into a Python 3.13 virtual environment and npm tools with `--ignore-scripts`. The
`lint-code-trufflehog`, `lint-code-poutine` and `lint-code-zizmor` jobs keep their own actions. These versions can
differ from the tools installed on a developer's host by `credfeto-global-pre-commit`.

PowerShell is deliberately not linted: Super-Linter's `VALIDATE_POWERSHELL` has no replacement job, because PowerShell
is being phased out.

On a self-hosted runner, the `lint-code-eslint`, `lint-code-github-script`, `lint-code-markdownlint`,
`lint-code-shellcheck-actions` and `lint-code-stylelint` jobs choose their npm registry only from the npm cache:
`NPM_CACHE` when `USE_NUGET_CACHE` is `true` (both repository variables), with `NPM_CACHE_CERT` as that cache's
certificate. When both the registry and the certificate are set, npm trusts only that
certificate, because every request then goes to that registry; with the registry alone, npm keeps its default trust
store. Without the registry, and always on a GitHub-hosted runner or for a fork pull request, they use the public
registry `https://registry.npmjs.org/` with npm's default trust store, as the `npm-install` section below describes.

Each job except `lint-code-github-script` and `lint-code-shellcheck-actions`, which have no global pre-commit hook yet
(see above), selects the files its global pre-commit hook selects under `pre-commit run --all-files`, with one known
exception: the CloudFormation and `package-lock.json` checks follow symlinks in the hook but not, or not in the same
way, in `select-files`. The jobs whose hooks select by `identify` type ask `identify` itself through
`filter-file-types` (see below), as pre-commit does, rather than copying its tables of extensions, file names and
shebangs: `lint-code-check-json` (`types: [json]`), `lint-code-check-toml` (`types: [toml]`), `lint-code-check-xml`
and `lint-code-xmllint` (`types: [xml]`), `lint-code-check-yaml` and `lint-code-yamllint` (`types: [yaml]`),
`lint-code-markdownlint` (`types: [markdown]`), `lint-code-flake8` and `lint-code-pylint` (`types: [python]`) and
`lint-code-shellcheck` (`types: [shell]`). `lint-code-check-end-of-file`, `lint-code-check-mixed-line-ending`,
`lint-code-check-trailing-whitespace` and `lint-code-detect-private-key`, whose hooks have `types: [text]`, ask
`identify` the same way, because `identify` reads a file's content to tell text from binary when the name gives no
answer.
`lint-code-check-executables-have-shebangs`, whose hook has `types: [text, executable]`, asks `identify` the same way,
which also tags a file `executable` from its mode on disk, set by the checkout from the tracked `100755` mode.
`lint-code-check-shebang-scripts-are-executable`, whose hook has `types: [text]`, asks `identify` the same way; its
checker then reads each file's mode from `git ls-files --stage`, so it judges the tracked mode whatever `core.fileMode`
or the mode on disk says. The other jobs match their hook's `files` regular
expression, which is case-sensitive, so for example `lint-code-eslint` takes `a.js` but not `a.JS`.

Like those hooks, the `identify` jobs leave out symlinks, which `identify` tags only as `symlink`: they select every
regular file and let `filter-file-types` keep the ones with the hook's type. Every other job whose hook is in that
configuration leaves out symlinks too, because pre-commit's default `types: [file]` does. The
`lint-code-cfn-lint`, `lint-code-package-lock` and `lint-code-sqlfluff` jobs follow the checks that the hook script
runs itself rather than through pre-commit.

### select-files

`.github/actions/select-files` lists the tracked files in the repository that match a set of git pathspecs, whether or
not the pull request changed them. A job calls it after a normal shallow checkout, passing `pathspecs`, one git pathspec
per line, with any magic such as `:(glob,icase)**/*.md` or `:(exclude)CHANGELOG.md`. Blank lines and surrounding
whitespace are ignored, and each line is passed to git as its own argument, so the shell never splits or expands it. It
fails when no pathspec is left, because git would then list every tracked file.

It selects every tracked file, not only the files the pull request changed, so each lint job except
`lint-code-github-script` and `lint-code-shellcheck-actions`, which have no global pre-commit hook yet (see above),
checks the same files as `pre-commit run --all-files` does with the matching global pre-commit hook, and catches a file
that was committed without that hook running.

It runs `git ls-files -z -- <pathspecs>`, so only tracked files are listed (the checkout leaves no deleted or untracked
files), and writes the NUL-separated list to a new scratch file under the runner's temporary folder, a different one
on every call. It has two outputs: `count`, the number of selected files, and `files`, the path of that
scratch file. The list is never put in an output itself, so a pull request of any size works.

Three optional inputs select by a path rule no pathspec can express, or by file type and content, for linters that do
not choose their files by pathspec alone. When none is given, the list is exactly the `git ls-files` output above. When
any is given, an `actions/github-script` step rewrites the scratch file in place, keeping git's order, and a file is
selected when it matches the pathspecs or a `path-patterns` entry and passes `regular-files` and `content-patterns`:

<!-- Sort order: input order in the action -->

- `path-patterns`: JavaScript regular expressions, one per line, matched against the repository-relative path of every
  tracked file; a file whose path matches one counts as a pathspec match, so `regular-files` and `content-patterns`
  still apply to it. It is for a rule a git pathspec cannot express, such as a hook's `files` regular expression.
- `regular-files`: `true` keeps only the pathspec matches that are regular files, leaving out symlinks and submodules
  (`false` by default).
- `content-patterns`: JavaScript regular expressions, one per line, matched with the `m` flag against each file's whole
  content. When given, a pathspec match is kept only when it is a regular file whose content matches one of them.

They are JavaScript regular expressions rather than `grep` patterns so that `\t`, `\s` and a match across lines (a JSON
key and its colon on different lines) work as they did in the lint actions that used to select these files.

Each job that uses it gives the step the id `select-files`, and when nothing matched it reports that and succeeds
without installing or running anything, because its install and lint steps run only when `count` is not `0`.
Otherwise it installs what its tool needs and passes `files` to its lint action, which lints exactly the files listed
there. The shared id lets the jobs reuse the same gated "Install Python" and "Install npm" steps as YAML aliases. A job
that then narrows the list with `filter-file-types` (see below) gates its lint step on that step's `count` instead, so
when no file has the hook's type it installs only Python and `identify`, never the linter; `lint-code-markdownlint`
has its own npm steps, gated the same way, so it does not install npm either. `lint-code-shellcheck` gates its lint
step on the `count` of the joined list of both its hooks' files (see below).

<!-- Sort order: alphabetical by job name, ascending, case-insensitive -->

The `lint-code-actionlint`, `lint-code-cfn-lint`, `lint-code-check-compose-volumes`, `lint-code-check-end-of-file`,
`lint-code-check-executables-have-shebangs`, `lint-code-check-json`,
`lint-code-check-mixed-line-ending`, `lint-code-check-msbuild-path-separator`,
`lint-code-check-shebang-scripts-are-executable`, `lint-code-check-toml`,
`lint-code-check-trailing-whitespace`, `lint-code-check-xml`, `lint-code-check-yaml`,
`lint-code-check-zone-files`, `lint-code-composite-action-lint`,
`lint-code-detect-private-key`, `lint-code-dotenv-linter`, `lint-code-eslint`, `lint-code-flake8`,
`lint-code-github-script`, `lint-code-hadolint`, `lint-code-markdownlint`, `lint-code-package-lock`, `lint-code-pylint`,
`lint-code-shellcheck`, `lint-code-shellcheck-actions`, `lint-code-sqlfluff`, `lint-code-stylelint`, `lint-code-trivy`, `lint-code-xmllint` and `lint-code-yamllint` jobs use
it, each with the files in the table above:

<!-- Sort order: alphabetical by job name, ascending, case-insensitive -->

- `lint-code-cfn-lint` keeps regular files whose content contains `AWSTemplateFormatVersion` (`content-patterns`).
- `lint-code-check-compose-volumes` keeps regular files matching the hook's `files` regular expression,
  `(^|/)(docker-)?compose(\.[^/]+)?\.ya?ml$` (`path-patterns`), with pathspecs naming only the plain `compose` and
  `docker-compose` names, because a glob such as `compose.*.yml` would also take `compose..yml`, which that regular
  expression does not.
- `lint-code-check-end-of-file` keeps regular files and leaves out the hook's `exclude`, `^CHANGELOG\.md$`, with a
  `:(exclude,glob)` pathspec that matches only the root file, then passes the list to `filter-file-types` with
  `types: text`.
- `lint-code-check-executables-have-shebangs` keeps regular files, with no `exclude`, as its hook has none, then
  passes the list to `filter-file-types` with `types: text executable`.
- `lint-code-check-json` keeps regular files, then passes the list to `filter-file-types` with `types: json`.
- `lint-code-check-mixed-line-ending` keeps regular files, with no `exclude`, as its hook has none, then passes the
  list to `filter-file-types` with `types: text`.
- `lint-code-check-msbuild-path-separator` keeps regular files matching the hook's `files` regular expression,
  `\.(props|targets|csproj|slnx)$` (`path-patterns`), with case-sensitive `:(glob)` pathspecs for the same four
  extensions. `.sln` is left out, as the hook leaves it out.
- `lint-code-check-shebang-scripts-are-executable` keeps regular files, with no `exclude`, as its hook has none, then
  passes the list to `filter-file-types` with `types: text`.
- `lint-code-check-toml` keeps regular files, then passes the list to `filter-file-types` with `types: toml`.
- `lint-code-check-trailing-whitespace` keeps regular files, with no `exclude`, as its hook has none, then passes the
  list to `filter-file-types` with `types: text`.
- `lint-code-check-xml` and `lint-code-xmllint` keep regular files, then pass the list to `filter-file-types` with
  `types: xml`.
- `lint-code-check-yaml` and `lint-code-yamllint` keep regular files, then pass the list to `filter-file-types` with
  `types: yaml`.
- `lint-code-check-zone-files` keeps regular files matching the hook's `files` regular expression, `\.db$`
  (`path-patterns`), with a case-sensitive `:(glob)` pathspec for the same extension. Which of them are zone files is
  decided inside the action, from each file's content, as the hook decides it (see `lint-check-zone-files` below).
- `lint-code-detect-private-key` keeps regular files and leaves out the hook's `exclude`,
  `^certs/([^/]*\.local|localhost)\.(pem|key)$`, with `:(exclude,glob)` pathspecs, then passes the list to
  `filter-file-types` with `types: text`.
- `lint-code-eslint` keeps regular files only. Its lint action then skips when neither the root nor `src` has an
  ESLint flat config, and keeps only the files under `src` when the root has none, because that depends on the
  repository rather than on the selected files.
- `lint-code-flake8` and `lint-code-pylint` keep regular files, then pass the list to `filter-file-types` with
  `types: python`, which takes a Python file by its name or, for an executable file, its shebang, as `identify` does.
- `lint-code-github-script` keeps regular files whose content contains `actions/github-script@`
  (`content-patterns`). Its lint action then lints only the `script:` bodies of the steps that use that action.
- `lint-code-markdownlint` keeps regular files and leaves out the hook's `exclude`, `^CHANGELOG\.md$`, as
  `lint-code-check-end-of-file` does, then passes the list to `filter-file-types` with `types: markdown`.
- `lint-code-shellcheck` keeps regular files and passes the list to `filter-file-types` with `types: shell`, as the
  `shellcheck` hook selects them. It adds the `shellcheck-libraries` hook's files from a second `select-files` step:
  regular files whose name has no dot (an `:(exclude,glob)**/*.*` pathspec) and whose first line is a
  `# shellcheck shell=...` directive (a `content-patterns` entry anchored to the start of the file). It lints the two
  lists joined, each file once.
- `lint-code-shellcheck-actions` keeps regular files with a line that sets `shell:` to `bash` or `sh`, as a
  step's key or as a list item's first key, quoted or not (`content-patterns`). Its lint action then lints only the
  `run:` bodies of the steps whose `shell` has `bash` or `sh` as its first word.
- `lint-code-trivy` keeps regular files matching the hook's `files` regular expression (`path-patterns`, with
  pathspecs naming the same files) and uses only `count`: like the hook, which has `pass_filenames: false`, it runs
  once when any file matches and then scans the whole working folder, so it passes no `files` to its lint action.
  Trivy's vulnerability database cache is kept under the action's folder in the runner's temporary folder, so it is
  removed with the install and a self-hosted runner keeps nothing. The action also passes `--format table` and
  `--output ""`, which take precedence over the `format: json` and `output: result.json` that the shared `trivy.yaml`
  sets for local use, so any findings are printed in the job log rather than written to a file nothing uploads. These
  are the only differences from the hook's command.

### filter-file-types

`.github/actions/filter-file-types` narrows a `select-files` list to the files whose `identify` tags match a hook's
`types`, so a job selects files by type exactly as pre-commit does, without copying `identify`'s tables of
extensions, file names and shebangs, and for a type `select-files` cannot decide from the path alone, such as
`types: [text]`, where `identify` reads a file's first 1024 bytes when its name gives no text or binary tag. It installs
`identify` (its pinned `version` input, kept up to date like the other linter versions) into a virtual environment
under the runner's temporary folder, and runs a Python script embedded in `action.yml`, which calls `identify`'s
`tags_from_path` for each file as pre-commit does. The script is written out beside the virtual environment, because
only `action.yml` is carried to other repositories, and both are removed when the action ends. It needs Python, so the
job runs `python-install` before it.

<!-- Sort order: input order in the action -->

- `files`: the path of a NUL-separated list, as `select-files` writes it.
- `types`: tags, separated by spaces, that a file must all have (`file` by default, as in pre-commit).

A tag `identify` does not know fails the step, as pre-commit refuses it in a hook. A listed path that no longer exists
is left out, as pre-commit does. The outputs have the same shape as `select-files`: `count`, the number of files kept,
and `files`, the path of a new NUL-separated scratch file. A job runs it only when `select-files` found a file, and
gates its lint step on this action's `count`, which is empty when the step was skipped.

<!-- Sort order: by type, text first, then the other types as the jobs appear in pr-lint.yml; jobs alphabetical within a type -->

The `lint-code-check-end-of-file`, `lint-code-check-mixed-line-ending`,
`lint-code-check-shebang-scripts-are-executable`, `lint-code-check-trailing-whitespace` and
`lint-code-detect-private-key` jobs use it with `types: text`, the `lint-code-check-executables-have-shebangs` job
with `types: text executable`, the `lint-code-check-json` job with `types: json`, the `lint-code-check-toml` job with
`types: toml`, the `lint-code-check-xml` and `lint-code-xmllint` jobs with `types: xml`, the `lint-code-check-yaml`
and `lint-code-yamllint` jobs with `types: yaml`, the `lint-code-flake8` and `lint-code-pylint` jobs with
`types: python`, the `lint-code-markdownlint` job with `types: markdown` and the `lint-code-shellcheck` job with
`types: shell`.

### cfn-lint-install

`.github/actions/cfn-lint-install` holds the repository's only pin of the `cfn-lint` PyPI package, in its `version`
input default, which the linter version updates (see below) bump like every other pin. It installs that version into
a virtual environment at the path under the runner's temporary folder named by `venv`, which must be relative: one or
more names of lower-case letters, digits and hyphens, separated by single slashes, none starting with a hyphen, so it
cannot leave the temporary folder. Its `path` output is the installed `cfn-lint`'s absolute path.

<!-- Sort order: alphabetical by action name, ascending, case-insensitive -->

- The deployment's `cfn-lint` action, which `deploy.yml` runs before the AWS deployment, installs into
  `cfn-lint/<commit>-<run id>-<run number>-<attempt>`, a folder of its own under a shared `cfn-lint` folder because
  concurrent deployments can share a runner. Its cleanup removes that folder, and the shared folder only once it is
  empty.
- `lint-cfn-lint` installs into `lint-cfn-lint/venv` and removes `lint-cfn-lint` when it ends.

### extract-embedded-scripts

`.github/actions/extract-embedded-scripts` finds the scripts written inside workflows and composite actions and writes
each one to a file of its own, so a linter can check it. It holds the repository's only pin of the `yaml` npm package,
in its `version` input default, which the linter version updates (see below) bump like every other pin. Callers pass no
version. Its inputs are:

<!-- Sort order: input order in the action -->

- `files`: the path of a file listing the workflow and composite action files to scan, each followed by a NUL, as
  `select-files` writes it.
- `kind`: `shell` takes the `run:` body of each step whose `shell` has `bash` or `sh` as its first word; any other
  shell is skipped with an `ℹ️` line. A workflow step without a `shell` takes its job's `defaults.run.shell`, then the
  workflow's, and is skipped when neither is set. `github-script` takes the `with.script` body of each step whose
  `uses` starts with `actions/github-script@`.
- `folder`: the folder under the runner's temporary folder to write to and install `yaml` in. It fails unless this is
  a bare name of lower-case letters and hyphens, so it cannot leave the temporary folder.

It parses each file with `yaml` and walks `runs.steps` (composite actions) and `jobs.<id>.steps` (workflows). It follows
YAML aliases back to the anchored node at every level, so a body used through aliases is written once, under the label
of the step that holds the anchor. A file that cannot be parsed is reported as an error annotation and fails the
action. `${{ }}` expressions are left as they are, because the `check-no-expressions-in-scripts` action already forbids
them in these bodies.

Each body goes to `scripts/<n>.sh` or `scripts/<n>.js` in the folder, numbered in the order found, and is padded with
blank lines so its first line sits on its line number in the YAML file. A linter's line numbers are then the YAML line
numbers, and adding the body's indent to a column gives the YAML column. That holds for a literal block (`|`) and a
one-line plain scalar, and is checked line by line against the source. Any other body (a folded block, a quoted
string, a plain scalar over several lines, or one whose text does not match its source) starts on the line where its
value starts, and its manifest entry says its lines are not exact.

`manifest.json` in the folder lists the bodies as a JSON array. Each entry has:

<!-- Sort order: field order in the manifest -->

- `file`: the source file, as listed in `files`.
- `step`: the step's `name`, else its `id`, else `steps[<n>]`; a workflow step is prefixed with its job id, as
  `<job> / <step>`.
- `startLine`: the YAML line of the body's first line.
- `indent`: the columns removed from the start of each line.
- `shell`: `bash` or `sh`, or `null` for a github-script body.
- `path`: the absolute path of the extracted file.
- `exact`: whether the body's lines and columns are the YAML ones.
- `note`: why they are not, or `null` when they are.

Its outputs are `count`, the number of bodies, `manifest`, the manifest's absolute path, and `directory`, the folder's
absolute path. When no listed file can hold a body of the kind (none has `actions/github-script@`, or the word `bash`
or `sh`, in it), it installs nothing, writes an empty manifest and outputs a `count` of 0. Otherwise it installs `yaml`
with `npm install --ignore-scripts` into `yaml` in the folder, using the npm configuration the `npm-install` action
sets, and the `count` can still be 0. That subfolder is its own, because `npm install --no-save` removes from its
folder every package it was not given, and a caller can install other npm packages into the same folder. The caller removes the folder when it ends.

### install-release-binary

`.github/actions/install-release-binary` downloads one asset of a pinned GitHub release for the runner's architecture
(`X64` or `ARM64`; any other architecture fails the step), fails the step unless the asset matches the pinned SHA-256,
and installs the binary it holds as `bin/<binary>` in a folder under the runner's temporary folder. The download uses
`curl --fail --retry 3` from `https://github.com/<repository>/releases/download/v<version>/<asset>`, and the check uses
`sha256sum --check --strict`. It holds no pins itself: each calling action keeps its own annotated `version`,
`sha256-aarch64` and `sha256-x86_64` inputs, which `linter-versions.yml` bumps (see Linter version updates below), and
removes the folder when it has finished.

<!-- Sort order: input order in the action -->

- `repository`: the repository that publishes the release, as `owner/repo`.
- `version`: the release version, without the leading `v`; two to four dot-separated numbers.
- `asset-aarch64` and `asset-x86_64`: the asset file names, where `{version}` is replaced by `version`, written exactly
  as the caller's `# version-checksum:` annotations name them, so the two can be compared by eye.
- `sha256-aarch64` and `sha256-x86_64`: the lower-case hex SHA-256 of each asset.
- `archive`: `tar.gz` when the asset is an archive holding the binary at its root, which is extracted with
  `--no-same-owner`; `none` when the asset is the binary itself, which is installed with mode `0755`.
- `binary`: the binary's name, both the archive member and the installed name.
- `folder`: the name of the folder under the runner's temporary folder, lower-case letters and hyphens only.

Each name is checked before anything is downloaded: the repository must be `owner/repo`, and the asset (after
`{version}` is replaced) and binary must be bare file names with no `/` or `..`, so no input can write outside the
folder. It has no outputs.

The `lint-actionlint`, `lint-dotenv-linter`, `lint-hadolint` and `lint-trivy` actions use it, each into its own
`lint-<tool>` folder, so their later steps find the binary where they did before.

### lint-pre-commit-hook

`.github/actions/lint-pre-commit-hook` runs one read-only check from the `pre-commit-hooks` PyPI package, installed
through `lint-pre-commit-hooks-install` (see below), on the files in `files`, a NUL-separated list as `select-files`
or `filter-file-types` writes it, from the workspace root. `hook` names the check (the global pre-commit hook's
`entry`), and must be one of `check-executables-have-shebangs`, `check-json`, `check-shebang-scripts-are-executable`,
`check-toml`, `check-xml`, `check-yaml` or `detect-private-key`; any other name fails the step before anything is
installed, so a fixer, which would change the checkout, or any other program cannot be run through it. `args` holds
extra arguments, separated by spaces and never expanded by a shell, given before the files. The virtual environment
lives in a folder named after the hook under the runner's temporary folder, and is removed when the action ends.

<!-- Sort order: alphabetical by job name, ascending, case-insensitive -->

- `lint-code-check-executables-have-shebangs` runs `check-executables-have-shebangs`.
- `lint-code-check-json` runs `check-json`.
- `lint-code-check-shebang-scripts-are-executable` runs `check-shebang-scripts-are-executable`.
- `lint-code-check-toml` runs `check-toml`.
- `lint-code-check-xml` runs `check-xml`.
- `lint-code-check-yaml` runs `check-yaml` with `args: --unsafe`.
- `lint-code-detect-private-key` runs `detect-private-key`.

### lint-pre-commit-hooks-fixer

`.github/actions/lint-pre-commit-hooks-fixer` runs one fixer from the `pre-commit-hooks` PyPI package, installed
through `lint-pre-commit-hooks-install` (see below), without changing the checkout. It copies the files in `files`,
a NUL-separated list as `filter-file-types` writes it, to a scratch folder under the runner's temporary folder, runs
the fixer named in `fixer` (the global pre-commit hook's `entry`) on the copies with no arguments, as the hook gives it
none, and fails, listing each file the fixer changed with the `problem` text, when it changed any. The scratch folder
and the fixer are removed when the action ends.

<!-- Sort order: alphabetical by job name, ascending, case-insensitive -->

- `lint-code-check-end-of-file` runs `end-of-file-fixer`.
- `lint-code-check-mixed-line-ending` runs `mixed-line-ending`.
- `lint-code-check-trailing-whitespace` runs `trailing-whitespace-fixer`.

### lint-pre-commit-hooks-install

`.github/actions/lint-pre-commit-hooks-install` holds the repository's only pin of the `pre-commit-hooks` PyPI package,
in its `version` input default, which the linter version updates (see below) bump like every other pin. It installs
that version into a virtual environment in the folder under the runner's temporary folder named by `folder`, fails
unless `folder` and `hook` are bare names of lower-case letters and hyphens and the package installed `hook`, and
returns the virtual environment's `bin` folder in its `bin` output. `lint-pre-commit-hook` and
`lint-pre-commit-hooks-fixer` install the package through it and remove the folder themselves.

### lint-check-compose-volumes

`.github/actions/lint-check-compose-volumes` fails when a short-syntax volume entry (`SOURCE:TARGET:MODE`) in a
compose file has a `MODE` that Docker does not recognise, most commonly `:r` typed in place of `:ro`. Neither YAML
syntax checking nor the compose-spec JSON schema catches this, because the schema treats the whole entry as a
free-form string. The `lint-code-check-compose-volumes` job passes it the `files` list from `select-files`. It ports
the global pre-commit hook's `check-compose-volumes` script, which reads each file line by line rather than parsing
it as YAML, so it checks the same lines the script does:

- a line is checked when it is a list item (`- ...`), optionally in double quotes, of the form `SOURCE:/TARGET:MODE`,
  where `SOURCE` and `TARGET` hold no double quote, colon or space and `MODE` is letters and commas starting with a
  letter, with nothing but spaces after it. A single-quoted entry, one with a trailing comment, a relative target and
  the long syntax are not checked, as in the script.
- `MODE` is split on commas, and every part must be one of `cached`, `consistent`, `delegated`, `nocopy`, `private`,
  `relabel`, `ro`, `rprivate`, `rshared`, `rslave`, `rw`, `shared`, `slave`, `z` or `Z`. As in the script's shell
  field splitting, one trailing comma is ignored, so `ro,` passes, but an empty part between commas fails.
- each bad entry is reported as an error annotation on its line, with the script's message,
  `<file>:<line>: invalid volume mount mode "<mode>"; did you mean "ro" or "rw"?`, and the step fails when there is
  any. A file that cannot be read is skipped with a warning, as the script's `grep` skips it.

The script's `[[:space:]]` is matched as the ASCII space characters only, so in the UTF-8 locale the hooks run in, a
line where the script would take another Unicode space as a space can be judged differently, and a file the script's
`grep` takes for binary is read as text. The check runs in `actions/github-script`, so it installs no tool and needs
no Node setup.

### lint-check-msbuild-path-separator

`.github/actions/lint-check-msbuild-path-separator` fails when an MSBuild file uses a literal backslash as a path
separator, as in `$(MSBuildThisFileDirectory)..\LICENSE`. A backslash is a legal file name character on Linux rather
than a separator, so such a path looks right on Windows but never resolves on a Linux runner; a forward slash works on
every OS. The `lint-code-check-msbuild-path-separator` job passes it the `files` list from `select-files`. It ports
the global pre-commit hook's `check-msbuild-path-separator` script, which reads each file line by line rather than
parsing it as XML, so it reports the same lines the script does:

- XML comments (`<!-- ... -->`) are removed first, including one that spans several lines, and the text either side
  of a comment is joined with nothing between, so a real path on the same line as a comment is still checked.
- a line is reported when what is left has a backslash with a letter, digit, `.`, `_` or `-` on either side, a `)`
  before it or a `$` after it, so `packages\Foo`, `..\`, `$(A)\$(B)` and `\$(SolutionDir)` are caught, while a
  backslash between quotes, such as the NuGet `PackagePath="\"` root marker, is not.
- each reported line is an error annotation, once however many backslashes it has, with the script's message,
  `<file>:<line>: literal backslash used as a path separator; use / instead`, and the step fails when there is any. A
  file that cannot be read is skipped with a warning.

As in the script, a `<!--` inside a `CDATA` section is taken as the start of a comment, an unclosed `<!--` turns the
check off for the rest of that file, and a backslash next to a path character in a value that is not a path, such as a
regular expression, is reported. The check runs in `actions/github-script`, so it installs no tool and needs no Node
setup.

### lint-check-zone-files

`.github/actions/lint-check-zone-files` checks the BIND zone files among the `*.db` files the
`lint-code-check-zone-files` job passes it from `select-files`. Rather than rewrite the global pre-commit hook's
scripts, it carries them unchanged: `check-zone-files`, and `check-zone-names` and `zone_files.py`, which that hook
vendors from `credfeto/credfeto-dns`. They are written out under the runner's temporary folder from quoted heredocs in
`action.yml`, because only `action.yml` is carried to other repositories, and removed when the action ends. They run
as the hook runs them, so the files they take and their messages are the hook's own:

- a `*.db` file is a zone file when its first line that is not blank or only a `;` comment starts with a `$ORIGIN` or
  `$TTL` directive (in any case, after a trailing CR is dropped); any other `*.db` file, such as a SQLite database, is
  left alone.
- the zone name is the file's `$ORIGIN`, if one comes before the first record, or else the file name minus `.db`, with
  one trailing dot dropped and in lower case. A name with any character other than `a-z`, `0-9`, `.`, `_` or `-`
  fails the file and skips its other checks.
- each zone file is checked with `named-checkzone <zone> <file>`, and its output is shown when it rejects the file.
- two zone files in the same folder that define the same zone fail, naming both; the second is still checked with
  `named-checkzone`, but only the first goes on to `check-zone-names`.
- the zone files in each folder are then checked together with `check-zone-names`, which fails a forward-zone name
  more than one label below its zone, a name outside its zone, a parent-zone name for a sub-zone host that is not
  exactly one CNAME to that host, a CNAME name that holds any other record, and any record in the `internal.` sink
  zone other than its apex SOA and NS.

The step fails when any check fails. The differences from the hook:

- the hook skips the `named-checkzone` syntax check with a notice when `named-checkzone` is not installed; the action
  installs it first (the runner's own, or the `bind9-utils` apt package, whose version is the runner distribution's
  and is not pinned) and fails if it cannot, so the check is never weaker than on a machine that has it. It installs
  it only when at least one selected `*.db` file is a zone file: a first step applies the zone-file rule above, with a
  copy of the hook's own `zone_origin` function kept in step with it, and when no file is a zone file the install and
  the check are both skipped and the action passes.
- the hook checks the staged files; the job checks every tracked `*.db` file, as `pre-commit run --all-files` does.
- `check-zone-names` runs on the Python that `python-install` sets up (3.13) rather than the host's `python3`.
- failures are printed in the step log with the hook's `✗` lines rather than as error annotations; the lines from
  `check-zone-files` are coloured, but `check-zone-names` colours only on a terminal, so its lines are plain.
- the script exits 1 on a failure, but `xargs`, which runs it, exits 123, which fails the step.

### lint-eslint-install

`.github/actions/lint-eslint-install` holds the repository's only pins of the `eslint`, `@typescript-eslint/parser`,
`typescript` and `jiti` npm packages, in its `version`, `parser-version`, `typescript-version` and `jiti-version` input
defaults, which the linter version updates (see below) bump like every other pin. All four stay in the one action
because the `version` and `typescript-version` pins must fit `parser-version`'s peer ranges, and an `npm-peer` source
can only name an input of its own action. It installs them with `npm install --ignore-scripts` into `npm` in the
folder under the runner's temporary folder named by `folder`, and fails unless `folder` is a bare name of lower-case
letters and hyphens, so it cannot leave the temporary folder. It uses the npm configuration that the `npm-install`
action sets. Its `directory` output is that folder's absolute path, its `eslint` output the installed ESLint's
absolute path and its `node-modules` output the absolute path of the `node_modules` folder holding the packages.
Callers pass no version.

<!-- Sort order: alphabetical by action name, ascending, case-insensitive -->

- `lint-eslint` installs into `lint-eslint`, beside its list of files to lint.
- `lint-github-script` installs into `lint-github-script`, beside the scripts it extracts.

Each removes its own folder when it ends.

### lint-github-script

`.github/actions/lint-github-script` runs ESLint on the `actions/github-script` `script:` bodies of workflows and
composite actions, which nothing else parses. Its `files` input is the path of a file listing the workflow and
composite action files, each followed by a NUL, as `select-files` writes it. It extracts each body through
`extract-embedded-scripts` (see above), into `lint-github-script` under the runner's temporary folder. When there is
none it installs nothing else and passes. Otherwise it installs ESLint through `lint-eslint-install` (see above), and
the `@eslint/js` and `globals` npm packages, each with `npm install --ignore-scripts` into a folder of its own beside
ESLint's, because `npm install --no-save` removes from its folder every package it was not given. It holds the
repository's only pins of `@eslint/js` and `globals`, in its `eslint-js-version` and `globals-version` input defaults,
which the linter version updates (see below) bump like every other pin. Callers pass no version. It needs Node and npm
from the `npm-install` action, and uses the npm configuration that action sets.

Each body is checked with ESLint's `Linter` class, in-process in an `actions/github-script` step, with a configuration
written in the action, not the repository's ESLint configuration, which is for the repository's own JavaScript files:

<!-- Sort order: as the configuration sets them -->

- `ecmaVersion: 'latest'` and `sourceType: 'script'`.
- As globals, Node's built-in ones (`globals`'s `nodeBuiltin` set, without the CommonJS module names such as `module`
  and `__dirname`, which a github-script body cannot see). `fetch` is one of Node's globals.
- As rules, `@eslint/js`'s `recommended` set.
- `no-unused-vars` with an `argsIgnorePattern` that matches only the github-script arguments listed below, and its
  other defaults, so an argument a body does not use is not a finding, but an unused parameter of a function in the body
  is.

github-script runs a body as the body of an async function whose parameters are the arguments `actions/github-script`
v9.0.0 passes to a script: `require`, `__original_require__`, `github`, `octokit`, `getOctokit`, `context`, `core`,
`exec`, `glob` and `io`. So `await` and `return` are allowed at its top level, and a body that redeclares one of those
names with `let` or `const` cannot run. Each body is wrapped as `(async function (require, ..., io) {` ... `})();` to
match, with the same parameters in the same order, so that redeclaration is a parse error here too. The opening goes on
the padding line above the body, so the line numbers do not move. Every message, a parse error included, is reported as
an error annotation on the source file, with the step's label as its title, in the same form as
`lint-shellcheck-actions` (see below): the message starts with `<file>:<line>[:<column>]: <step>: <rule>`, or
`<file>:<line>[:<column>]: <step>: Parsing error` for a body ESLint cannot parse. When the manifest says the body's
lines are exact, the annotation is placed on the YAML line and column where the finding starts. Otherwise it goes on the
line where the value starts, with the script's own line number and the manifest's note. The step then fails, giving the
number of problems. The action removes
`lint-github-script` when it ends.

Its `findings` output is a JSON array with an entry for every error annotation it made, in the order made, filled from
the same values the annotation was given, so the two cannot differ. Each entry has `file`, `line`, `column` (`null`
when the annotation has no column), `title` and `message`. It is set before the step fails, so a caller that continues
on error can read it, and is `[]` when there was nothing to lint or ESLint found no problems.

`@eslint/js` names the rules of its own ESLint major version, so its pin must stay on the major version of
`lint-eslint-install`'s ESLint pin. The linter version updates cannot check that across two actions, so a bump of
`@eslint/js` to a new major version needs ESLint moved with it.

### lint-package-lock

`.github/actions/lint-package-lock` fails when a `package-lock.json` resolves any package from a host other
than the public npm registry. The `lint-code-package-lock` job passes it the `files` list from `select-files`, and it
checks every `resolved` value in each file: the `packages` entries for `lockfileVersion` 2 and 3, or the nested
`dependencies` entries for a version 1 file, which has no `packages`. Each value must start with
`https://registry.npmjs.org/`; any other value is reported as an error annotation on the lock file, naming the package
and the URL. Entries with no `resolved` value and workspace links (`"link": true`, whose `resolved` is a local path)
are not fetched from any host, so they pass. A file that is not valid JSON fails too.

npm rewrites `registry.npmjs.org` URLs in a lock file to whatever registry is configured (its `replace-registry-host`
setting defaults to `npmjs`), so a lock file that uses only the public registry works both with and without an npm
build cache. One generated against a private registry or cache fails wherever that host cannot be reached, so the fix
is to regenerate it against `https://registry.npmjs.org/`. The check runs in `actions/github-script`, so it installs
no tool and needs no Node or npm setup. It mirrors the matching pre-commit check proposed in
`credfeto-global-pre-commit` issue 402.

### lint-shellcheck-actions

`.github/actions/lint-shellcheck-actions` runs ShellCheck on the `run:` scripts of composite actions, which actionlint
does not read. Its `files` input is the path of a file listing the composite action files, each followed by a NUL, as
`select-files` writes it. It extracts each `bash` or `sh` body through `extract-embedded-scripts` (see above), into
`lint-shellcheck-actions` under the runner's temporary folder. When there is none it installs nothing else and passes.
Otherwise it installs ShellCheck through `lint-shellcheck-install` and checks each body with its own process of the
`run-shellcheck-wrapper` wrapper (see below), one at a time, under the global `run-shellcheck` script's memory and time
caps. It needs Node and npm from the `npm-install` action, and Python from the `python-install` action.

Each body is checked as the pinned actionlint checks a workflow `run:` script, so a composite action's script is judged
as a workflow's is:

<!-- Sort order: as actionlint passes them -->

- `--norc`, so no `.shellcheckrc` or `.editorconfig` is read.
- `-x`, so a sourced file is followed.
- `--shell=bash` or `--shell=sh`, from the step's `shell`.
- `--exclude=SC1091,SC2043,SC2050,SC2153,SC2154,SC2157,SC2194`: a sourced file that exists only in CI (SC1091),
  variables set in the step's `env:` (SC2153, SC2154), and the constants actionlint leaves when it replaces `${{ }}`
  (the others).
- A first line of `set -eo pipefail` for bash or `set -e` for sh, written on the padding line above the body, so the
  line numbers do not move.

It does not replace `${{ }}` as actionlint does, because `check-no-expressions-in-scripts` already forbids expressions
in these bodies. ShellCheck's output is read as `json1`, which counts a tab as one column. Every comment, whatever its
level, is reported as an error annotation on the `action.yml` file, with the step's label as its title. The message
starts with `<file>:<line>[:<column>]: <step>: SC<code> (<level>)`, so the step log shows where every finding is even
past the few annotations a step displays. When the manifest says the body's lines are exact, the annotation is placed
on the YAML line and column where the finding starts. Otherwise it goes on the line where the value starts, with the
script's own line number and the manifest's note. A body that ShellCheck could not check (the wrapper exits 2, or exits 1 without any findings, or
the output is not ShellCheck's JSON) is an error too, with the wrapper's message. The step then fails, giving the
number of problems and the number of scripts that were not checked. The action removes `lint-shellcheck-actions` when
it ends.

Its `findings` output is a JSON array with an entry for every error annotation it made, in the order made, a script
ShellCheck could not check included, filled from the same values the annotation was given, so the two cannot differ.
Each entry has `file`, `line`, `column` (`null` when the annotation has no column), `title` and `message`. It is set
before the step fails, so a caller that continues on error can read it, and is `[]` when there was nothing to lint or
ShellCheck found no problems.

### lint-shellcheck-install

`.github/actions/lint-shellcheck-install` holds the repository's only pin of the `shellcheck-py` PyPI package, in its
`version` input default, which the linter version updates (see below) bump like every other pin. It installs that
version into a virtual environment at `venv` in the folder under the runner's temporary folder named by `folder`, and
fails unless `folder` is a bare name of lower-case letters and hyphens, so it cannot leave the temporary folder. Its
`directory` output is that folder's absolute path and its `shellcheck` output the installed ShellCheck's absolute
path, both as the shell sees the temporary folder, so they can be passed to the shared `run-shellcheck-wrapper` action
(see below). Callers pass no version.

<!-- Sort order: alphabetical by action name, ascending, case-insensitive -->

- `lint-actionlint` installs into `lint-actionlint`, beside actionlint, and writes the wrapper to
  `lint-actionlint/run-shellcheck`.
- `lint-shellcheck` installs into `lint-shellcheck` and writes the wrapper to `lint-shellcheck/bin`.
- `lint-shellcheck-actions` installs into `lint-shellcheck-actions`, beside the scripts it extracts, and writes the
  wrapper to `lint-shellcheck-actions/bin`.

Each removes its own folder when it ends.

### npm-install

`.github/actions/npm-install` installs Node (its `node-version` input, `24` by default) and then configures npm for
the rest of the job through npm's `NPM_CONFIG_*` environment variables, as `.github/actions/dotnet-install` configures
NuGet. A job calls it as a step before the action that runs npm, passing `npm-registry` and `npm-cache-cert`:

- On a self-hosted runner with an `npm-registry`, it sets that registry and npm's fetch retry settings, after checking
  that the registry is an http(s) URL without whitespace, double quotes or backslashes.
- When `npm-cache-cert` is set as well, it writes the certificate to a file under the runner's temporary folder and
  sets `NPM_CONFIG_CAFILE` to it. That file replaces npm's whole trust store, so it is set only with the registry.
  `NODE_EXTRA_CA_CERTS` is not used, because npm ignored it on the self-hosted runners.
- Otherwise (no `npm-registry`, or not a self-hosted runner) the npm cache is off: it sets `NPM_CONFIG_REGISTRY` to
  `https://registry.npmjs.org/`, so a registry in the runner's own npm configuration is not used.
- Whenever the certificate is not used (the cache is off, or `npm-registry` is set without `npm-cache-cert`), it removes
  any certificate left from earlier, so npm keeps its default trust store: it sets `NPM_CONFIG_CAFILE` and
  `NPM_CONFIG_CA` (and their lower-case spellings) to empty values, which npm ignores, in place of any an earlier step
  in the job exported; deletes the certificate file it writes; and deletes any `cafile` or `ca` setting from the
  runner's user npmrc with `npm config delete --location=user`, which an older version of the npm build action wrote
  there. That last step is best-effort: if `npm config delete` fails it logs a warning and the build carries on. The
  global npmrc, the repository's `.npmrc` and the rest of the runner's npm configuration (authentication, proxy and
  scoped registries) are left alone.

The `lint-code-eslint`, `lint-code-github-script`, `lint-code-markdownlint`, `lint-code-shellcheck-actions` and
`lint-code-stylelint` jobs use it; the `lint-eslint`, `lint-github-script`, `lint-markdownlint`,
`lint-shellcheck-actions` and `lint-stylelint` actions do not set up Node or npm themselves. In `lint-code-eslint`,
`lint-code-github-script`, `lint-code-shellcheck-actions` and `lint-code-stylelint` the step runs only when `select-files` found a matching file, and in `lint-code-markdownlint`
only when `filter-file-types` kept a Markdown file. When the repository has a lock file, `lint-eslint` runs `npm ci`
with it as committed; npm redirects its registry.npmjs.org URLs to the configured
registry by default.

### python-install

`.github/actions/python-install` installs Python (its `python-version` input, `3.13` by default) for the rest of the
job. There is no pip registry or cache to configure. A job calls it as a step before the action that runs Python.

The `lint-code-actionlint`, `lint-code-ansible-lint`, `lint-code-cfn-lint`, `lint-code-check-end-of-file`,
`lint-code-check-executables-have-shebangs`, `lint-code-check-json`, `lint-code-check-mixed-line-ending`,
`lint-code-check-shebang-scripts-are-executable`, `lint-code-check-toml`, `lint-code-check-trailing-whitespace`,
`lint-code-check-xml`, `lint-code-check-yaml`, `lint-code-detect-private-key`, `lint-code-flake8`,
`lint-code-markdownlint`, `lint-code-pylint`, `lint-code-shellcheck`, `lint-code-shellcheck-actions`,
`lint-code-sqlfluff`, `lint-code-xmllint` and `lint-code-yamllint` jobs use it; their `lint-*` actions no longer set up Python themselves.
In `lint-code-markdownlint` and `lint-code-xmllint` it is there only for `filter-file-types`, which runs `identify`.
In the jobs that use `select-files` the step runs only when it found a matching file. In `lint-code-ansible-lint` it
always runs.

The deployment's `cfn-lint` action no longer sets up Python either: `deploy.yml` calls `python-install` before it. The
`sql` action, which runs `lint-sqlfluff` in SQL builds, calls `python-install` itself before that step.

### run-shellcheck-wrapper

`.github/actions/run-shellcheck-wrapper` writes an executable `run-shellcheck` wrapper, a port of the global pre-commit
hook's `src/scripts/run-shellcheck`, so an action that runs ShellCheck applies the same per-process memory and time
caps as the global hook from one copy of the logic. The script is embedded in `action.yml` and written out with a quoted heredoc, because
only `action.yml` is carried to other repositories.

<!-- Sort order: input order in the action -->

- `directory`: the folder to write the wrapper into; the calling action removes it when it has finished.
- `shellcheck`: the absolute path of the pinned ShellCheck the wrapper runs. It is written into the wrapper, where the
  global script looks `shellcheck` up on `PATH`, so the wrapper never runs the runner's own unpinned ShellCheck, even
  when another tool starts it with a different `PATH`.

Its `path` output is the wrapper's absolute path. The wrapper takes the global script's arguments: shellcheck options,
then `--` (or the first argument that does not start with `-`) and the files, each checked by its own shellcheck process;
when any argument is `-` (shellcheck reading stdin, as actionlint calls it) the whole command line runs unchanged as one
process. Each process runs under a memory cap (`SHELLCHECK_MEMORY_LIMIT_BYTES`, default 6 GiB, set with `prlimit --as`,
or `ulimit -v` when `prlimit` is not installed) and a time cap (`SHELLCHECK_TIMEOUT_SECONDS`, default 120 seconds,
killed 10 seconds later), where 0 disables a cap. It exits 0 when every file is clean, 1 for findings and 2 when a file
could not be checked, naming each such file on stderr.

The `lint-actionlint` action (as its `-shellcheck` executable) and the `lint-shellcheck` and `lint-shellcheck-actions`
actions use it.

### Linter version updates

`.github/workflows/linter-versions.yml` runs nightly in the template repository (and on demand). It reads every
composite action input annotated with a comment on the line directly above it, in the form
`# version-source: <kind>:<identifier>`, looks up the latest stable release from that source, and, when any is newer
than the input's `default`, commits the new defaults to a `depends/linters/<hash>` branch. The supported kinds are:

<!-- Sort order: alphabetical by kind, ascending, case-insensitive -->

- `github-release:<owner>/<repo>`: the latest GitHub release tag, without a leading `v`.
- `github-tag:<owner>/<repo>[:<tag-prefix>]`: the highest stable `X.Y.Z` tag once the prefix is removed (for
  example `github-tag:golang/go:go`).
- `go-module:<module path>`: the Go module proxy's `@latest` version, without the leading `v`.
- `npm:<package>`: the package's `latest` dist-tag.
- `pypi:<package>`: the highest PyPI release made only of numbers, with at least one file not yanked.

Adding a tool or a version input needs only the comment; inputs without one are never changed.

A release binary is verified against SHA-256 values pinned in its action, not against a checksum file downloaded from
the same release, so replacing a release's assets cannot also replace what they are checked against. Each asset's
SHA-256 is pinned as an input and linked to the version input with a comment directly above it, in the form `# version-checksum: <version input> asset=<asset name>`, where
`{version}` in the asset name is replaced by the new version. The default must be the quoted lower-case hex SHA-256.
When that version is bumped, the workflow takes each linked asset's SHA-256 from the `digest` GitHub records for it in
the new `github-release` release, downloading and hashing the asset only when that digest is missing or invalid, and
writes it in the same commit; if an asset is missing or a download or hash fails, the version is not bumped and the
failure is reported. `lint-actionlint`, `lint-dotenv-linter`, `lint-hadolint` and `lint-trivy` use this for their
`sha256-x86_64` and `sha256-aarch64` inputs, which they pass to the shared `install-release-binary` action; that action
carries no annotations of its own, so the pins and their links stay in each tool's action.
This covers every action under `.github/actions`, not only the `lint-*` ones: cfn-lint is pinned once, in
`cfn-lint-install`, which both the deployment's `cfn-lint` action and `lint-cfn-lint` install it through, and
`shellcheck-py` once, in `lint-shellcheck-install`, which `lint-actionlint`, `lint-shellcheck` and
`lint-shellcheck-actions` install it through, the ESLint packages once, in `lint-eslint-install`, which `lint-eslint`
and `lint-github-script` install them through, `@eslint/js` and `globals` once, in `lint-github-script`, and `yaml`
once, in `extract-embedded-scripts`.
An npm package that must fit another input of the same action uses `npm-peer:<package>:fits:<input>`: the newest
stable `<package>` inside the peer range that the npm package pinned by `<input>` declares for it. It is resolved after
that action's other inputs, against the version `<input>` was just bumped to, so the pair is bumped together:

- The `lint-eslint-install` action's `version` uses `npm-peer:eslint:fits:parser-version`, because ESLint must stay inside
  `@typescript-eslint/parser`'s peer range, which the newest ESLint release can be outside.
- The `lint-eslint-install` action's `typescript-version` uses `npm-peer:typescript:fits:parser-version`, because TypeScript must stay
  inside `@typescript-eslint/parser`'s peer range, which the newest TypeScript release can be outside.
- The Stylelint action's `version` uses `npm-peer:stylelint:fits:config-standard-version`, because Stylelint must stay
  inside `stylelint-config-standard`'s peer range, which the newest Stylelint release can be outside.

Peer ranges may use `^`, `~`, `>=`, `>`, `<=`, `<`, `=` or bare versions, `x` and `*` wildcards, spaces (and) and `||`
(or). A range that cannot be parsed (other syntax or an empty `||` branch), or whose newest release is lower than the
pinned version, fails that input: it is reported as a failure and the input is not bumped, and never downgraded. When an `npm-peer` input fails, its `<input>` and every other `npm-peer` input on
that `<input>` are held back at their current versions and reported too, so a constrained group is never written out
of step.

## SQLFluff

The `lint-sqlfluff` action lints the files listed in its `files` input. PR lint passes every tracked `*.sql` file
(case-sensitive, symlinks included, as the global pre-commit hook's SQL check finds them), from `select-files`; SQL builds (`.github/actions/sql`) list every non-ignored `*.sql` file outside generated `bin` and
`obj` folders, tracked or not, with `git ls-files` and pass that list. Both use the version pinned in the action and
the repository's `.sqlfluff` configuration. Run the same check locally with that SQLFluff version:

```bash
sqlfluff lint .
```

## Linter configuration

Each linter's canonical configuration file is kept in `.github/linters`. Where a tool reads its configuration from the
repository root, the root has a symlink of the same name to the canonical file (for example `.markdownlint.yml` and
`.pylintrc`); configs used by explicit path, such as `syft.yml`, have no root link. The root `actionlint.yaml` and
`zizmor.yml` links are kept for consistency with that rule, but the actionlint and zizmor jobs do not read them: they
pass `.github/linters/actionlint.yaml` and `.github/linters/zizmor.yml` explicitly. Ignore files such as
`.markdownlintignore` are real files at the repository root, not links. The legacy
`.gitleaks` and current `.gitleaks.toml` configs are distinct. ESLint uses the flat config
`.github/linters/eslint.config.cjs` (root `eslint.config.cjs` symlink), which loads `@typescript-eslint/parser` with
`require`. It is `.cjs` so that it loads as CommonJS even in a repository whose `package.json` sets `"type": "module"`.

## Dotnet tool versions

The actions and workflows install each dotnet tool at the version set in a repository (or organisation) variable.
A missing or empty variable, or the value `latest`, installs the latest stable release of the tool; set a version
(for example `1.2.3`) to pin it.

<!-- Sort order: alphabetical by variable name, ascending, case-insensitive -->

- `DOTNET_TOOL_CREDFETO_CHANGELOG_CMD_VERSION`: `Credfeto.ChangeLog.Cmd`.
- `DOTNET_TOOL_CREDFETO_DOTNET_CODE_ANALYSIS_OVERRIDES_CMD_VERSION`: `Credfeto.DotNet.Code.Analysis.Overrides.Cmd`.
- `DOTNET_TOOL_FUNFAIR_BUILDCHECK_VERSION`: `FunFair.BuildCheck`.
- `DOTNET_TOOL_FUNFAIR_BUILDVERSION_VERSION`: `FunFair.BuildVersion`.
- `DOTNET_TOOL_FUNFAIR_CONTENT_PACKAGER_CMD_VERSION`: `FunFair.Content.Packager.Cmd`.
- `DOTNET_TOOL_FUNFAIR_CONTENT_PACKAGESIGNER_CMD_VERSION`: `FunFair.Content.PackageSigner.Cmd`.
- `DOTNET_TOOL_MICROSOFT_SQLPACKAGE_VERSION`: `microsoft.sqlpackage`.
- `DOTNET_TOOL_SLEET_VERSION`: `sleet`.
- `DOTNET_TOOL_TSQLLINT_VERSION`: `TSQLLint`.

`PRODUCTION_PACKAGER_VERSION` is no longer read. It is replaced by `DOTNET_TOOL_FUNFAIR_CONTENT_PACKAGER_CMD_VERSION`
and `DOTNET_TOOL_FUNFAIR_CONTENT_PACKAGESIGNER_CMD_VERSION`; move any value it holds to those two variables, then
delete it.

## Build number allocation

The `define-build-version` job in `build-and-publish-pre-release.yml` and `build-and-publish-release.yml` defines the one
build version that every later job uses. It takes the next build number by creating a tag, except for a pull request from
a fork, a Dependabot build or a pull request run that does not build, which use a local version instead. When several
builds start at once (for example when a burst of Dependabot pull requests merges), only one of them can create each
tag. The `buildversion` tool (FunFair.BuildVersion) retries a lost race itself, with backoff, until it gets a number or
its `--BuildNumberTimeout` passes, and fails at once on an error that retrying cannot fix; the `build-version` action
runs it once and passes the time limit below. There is no concurrency group, because it would cancel builds when more
of them start together. This needs a FunFair.BuildVersion version that supports `--BuildNumberTimeout`
(`DOTNET_TOOL_FUNFAIR_BUILDVERSION_VERSION`); an older version does not accept the option, so the job fails.

- `BUILD_NUMBER_ALLOCATION_TIMEOUT_SECONDS`: how many seconds a build keeps retrying before it fails. A positive whole
  number, rounded up to whole minutes because the tool takes its timeout in minutes; the workflows pass `900`
  (15 minutes) when it is unset, because the `build-version` action takes the limit as a required input with no
  default. Any other value fails the job: one that is not valid JSON (for example `abc`) before it starts, because the
  job time limit reads it with `fromJSON`, and any other value that is not a positive whole number (zero, a negative or
  fractional number, or JSON such as `true` or `null`) at the allocation step.
- The job's own time limit is 60 minutes when the value is 2700 (45 minutes) or less, and otherwise 360 minutes (the
  most a GitHub-hosted runner allows), so values above 20700 (345 minutes) are cut short by the job time limit.

## Changelog

View [changelog][changelog]

[changelog]: CHANGELOG.md
[credfeto-global-pre-commit-issue-398]: https://github.com/credfeto/credfeto-global-pre-commit/issues/398
[nuget-trusted-publishing]: NUGET-TRUSTED-PUBLISHING.md
[pre-release-img]: https://github.com/funfair-tech/funfair-server-template/actions/workflows/build-and-publish-pre-release.yml/badge.svg
[pre-release-link]: https://github.com/funfair-tech/funfair-server-template/actions/workflows/build-and-publish-pre-release.yml
[release-img]: https://github.com/funfair-tech/funfair-server-template/actions/workflows/build-and-publish-release.yml/badge.svg
[release-link]: https://github.com/funfair-tech/funfair-server-template/actions/workflows/build-and-publish-release.yml
