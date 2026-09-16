# Release Process

## 1. Prepare the release

- Make the intended code changes on a branch.
- Add/update tests.
- Run `run_tests.bat`.
- Smoke-test the affected behavior on Windows 11.
- Update `CHANGELOG.md` and relevant documentation.

## 2. Update the version

Keep these values synchronized:

- `pyproject.toml` -> `[project].version`
- `src/timecapture/__init__.py` -> `__version__`

## 3. Commit and merge

Use a concise commit message, for example:

```text
Add bulk pending interval skip
```

Merge to `main` after testing.

## 4. Tag the release

```bat
git tag -a v1.3.2 -m "Time Capture v1.3.2"
git push origin v1.3.2
```

## 5. Optional GitHub Release

Create a GitHub Release from the version tag and summarize the corresponding `CHANGELOG.md` section. If distributing a tested installer or portable build, attach that binary artifact to the release rather than committing generated `dist/` output to source control.

## 6. Protect runtime data

Before every push:

```bat
git status
```

Confirm no project list, database, settings, exports, logs, or backup files are staged.
