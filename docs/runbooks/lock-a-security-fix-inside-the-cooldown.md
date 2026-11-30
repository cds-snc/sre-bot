---
title: Lock a security fix inside the dependency cooldown
owner: SRE team (sre-bot maintainers)
last_reviewed: 2026-11-30
decisions:
  - decisions/toolchain.md
  - decisions/dependency-scanning.md
---

# Lock a security fix inside the dependency cooldown

Decision and rationale: [decisions/toolchain.md](../../decisions/toolchain.md).

## When to use

A security advisory is fixed by a Python release less than 7 days old. uv refuses to lock it and prints a hint such as `boto3 was filtered by exclude-newer`. A Renovate security PR for such a release arrives with a failed `uv.lock` update.

For anything other than a security fix, wait for the release to reach 7 days.

## Permissions and tools

Write access to the repository, and uv at or above `required-version` in `app/pyproject.toml`.

## Steps

### Add the exemption

1. Choose the lowest version that fixes the advisory. Check the project's own release notes or repository, so the release is known to be the maintainers'.
2. Find its upload time (replace the package and version):

   ```bash
   curl -s https://pypi.org/pypi/<package>/<version>/json \
     | python3 -c 'import json, sys; print(max(u["upload_time_iso_8601"] for u in json.load(sys.stdin)["urls"]))'
   ```

3. In `app/pyproject.toml`, under `[tool.uv]`, add an entry dated one minute after that time, with the advisory, the reason and the removal date (the upload date plus 8 days):

   ```toml
   # GHSA-xxxx-xxxx-xxxx: <reason>. Remove after 2026-12-08.
   exclude-newer-package = { somepackage = "2026-11-30T07:29:00Z" }
   ```

   Never use `false`. Packages pinned to each other, such as boto3 and botocore, may each need an entry; the uv hint names the one it filtered.
4. Lock the fix, then check the diff moves only the packages you meant:

   ```bash
   cd app && uv lock --upgrade-package <package>==<version>
   git diff uv.lock
   uv lock --check
   ```

5. Put the advisory, the reason and the removal date in the PR. For a Renovate PR, push the change to its branch.

### Remove the exemption

From the removal date, delete the entry and its comment, then run `uv lock`. Earlier removal downgrades the package, or fails to lock if `pyproject.toml` requires the fixed version. A late removal holds back the package's later releases.

## Verify

`cd app && uv lock --check && uv sync --locked` passes, and `uv.lock` shows the fixed version. After the removal, `uv.lock` has no `[options.exclude-newer-package]` section and the version has not moved back.
