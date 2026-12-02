#!/usr/bin/env bash
# Maintain in repo: funfair-server-template
# Reads the changed file names, one per line, from stdin and fails when every one of them is a changelog.
set -euo pipefail

is_changelog() {
  local file="${1,,}"
  [ "${file}" = "changelog.md" ] || [ "${file}" = "src/changelog.md" ]
}

changed=0
non_changelog=0
while IFS= read -r file || [ -n "${file}" ]; do
  file="${file%$'\r'}"
  if [ -z "${file}" ]; then
    continue
  fi

  changed=$((changed + 1))
  if ! is_changelog "${file}"; then
    non_changelog=$((non_changelog + 1))
  fi
done

if [ "${changed}" -gt 0 ] && [ "${non_changelog}" -eq 0 ]; then
  echo "::error::❌ This pull request only changes CHANGELOG.md; a changelog-only change is not accepted. Include the change the changelog entry describes."
  exit 1
fi

echo "✅ Pull request is not a changelog-only change."
