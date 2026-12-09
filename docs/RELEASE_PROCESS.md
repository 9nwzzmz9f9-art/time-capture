# Release Process

## 1. Prepare the release

- Make the intended code changes on a branch.
- Add/update tests.
- Run `run_tests.bat`.
- Smoke-test the affected behavior on Windows 11.
- Update `CHANGELOG.md` and relevant documentation.

## 2. Update the version

Bump both, to the same `MAJOR.MINOR.PATCH`:

- `pyproject.toml` -> `[project].version`
- `src/timecapture/__init__.py` -> `__version__`

`tests/test_updater.py` (`VersionSyncTests`) fails if they differ, so the CI test workflow catches a missed bump. The in-app update notice reads `__version__`.

## 3. Commit and merge

Use a concise commit message, for example:

```text
Add bulk pending interval skip
```

Merge to `main` after testing.

## 4. Tag the release — required

**Every release must be tagged and the tag pushed.** The in-app update notice compares the user's `__version__` with the highest `vMAJOR.MINOR.PATCH` tag on GitHub; an untagged release is invisible to users.

```bat
git tag -a v1.9.0 -m "Time Capture v1.9.0"
git push origin v1.9.0
```

`git push` alone does not push tags. Tag names must be `vX.Y.Z` (or `X.Y.Z`); anything else is ignored by the check.

## 5. Optional GitHub Release

Create a GitHub Release from the version tag and summarize the corresponding `CHANGELOG.md` section. Users update from source with `update_timecapture.bat`; do not attach binaries.

## 6. Protect runtime data

Before every push:

```bat
git status
```

Confirm no project list, database, settings, exports, logs, or backup files are staged.
