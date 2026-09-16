# Contributing / Development Notes

Time Capture is intentionally kept small. Changes should reduce friction or improve reliability without turning the application into a full project-management or timesheet platform.

## Before changing code

1. Confirm the problem occurs in normal use.
2. Prefer the smallest behavior change that solves it.
3. Keep SQLite as the source of truth.
4. Do not make Excel availability a requirement for preserving activity data.
5. Do not silently infer or discard user time.

## Development workflow

1. Create a branch from `main`.
2. Make the change.
3. Add or update an automated test where the behavior can be tested without the GUI.
4. Run `run_tests.bat`.
5. Smoke-test the changed UI behavior on Windows 11.
6. Update `CHANGELOG.md` and any relevant docs.
7. Update the version in both `pyproject.toml` and `src/timecapture/__init__.py` for a release.

## Runtime data

Never commit live runtime data. In particular, do not commit:

- `ProjectList.xlsx`
- `Config/settings.json`
- SQLite database files
- Excel exports
- log files
- backup folders

The `.gitignore` is designed to prevent these files from being committed accidentally.
