# Deployment

## Development / source run

1. Put the repository in a short local path such as `C:\TC\TimeCapture`.
2. Run `setup_windows.bat` once.
3. Run `run_timecapture.bat` for normal minimized startup.
4. Use `diagnose_startup.bat` when troubleshooting.

The short path is recommended because PySide6 includes deeply nested files that can exceed Windows path limits under long OneDrive directory structures.

## PyInstaller portable build

1. Complete development setup.
2. Run `build_exe.bat`.
3. The one-folder build is produced under `dist\TimeCapture`.
4. Test the complete folder on Windows 11, preferably on a machine without Python installed.
5. Distribute the whole folder, not just `TimeCapture.exe`.

On first launch the packaged app creates runtime folders/settings/project workbook beside the executable as needed.

## Why one-folder mode

PyInstaller one-folder mode is currently favored because it has faster startup and is easier to inspect/troubleshoot than one-file extraction. A conventional installer can wrap this folder later.

## Start with Windows

When enabled in Settings, the app registers itself for the current user under the Windows `Run` registry key. Administrator rights are not intended to be required.

## Future organizational distribution

A polished organizational release should eventually provide a signed installer that:

- installs per-user without Python;
- separates installed application files from mutable user data;
- preserves the database/settings during upgrades;
- registers an uninstaller;
- uses approved code signing to reduce SmartScreen / endpoint-security friction.

Until organizational distribution is approved, source and builds should be treated as private/internal work products.
