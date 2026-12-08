from __future__ import annotations

import os
import sys
from pathlib import Path


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "TimeCapture"
LAUNCHER_NAME = "start_timecapture.vbs"
BATCH_NAME = "run_timecapture.bat"


def hidden_launcher_script(batch: Path) -> str:
    """VBScript that runs the batch launcher with no console window (style 0)."""
    return (
        'Set shell = CreateObject("WScript.Shell")\r\n'
        f'shell.Run Chr(34) & "{batch}" & Chr(34), 0, False\r\n'
    )


def write_hidden_launcher(app_home: Path) -> Path:
    """Create or refresh <home>/start_timecapture.vbs; unchanged files are left alone."""
    launcher = (app_home / LAUNCHER_NAME).resolve()
    script = hidden_launcher_script((app_home / BATCH_NAME).resolve())
    try:
        # Decode bytes directly: read_text would translate the \r\n endings.
        current = launcher.read_bytes().decode("utf-16")
    except (OSError, UnicodeError):
        current = None
    if current != script:
        # UTF-16 with BOM so Windows Script Host reads non-ASCII paths correctly.
        launcher.write_text(script, encoding="utf-16", newline="")
    return launcher


def startup_command(app_home: Path) -> str:
    """Command stored in the Run key; writes the hidden launcher when not frozen."""
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" --minimized'
    return f'wscript.exe "{write_hidden_launcher(app_home)}"'


def set_start_with_windows(enabled: bool, app_home: Path) -> None:
    """Add or remove the per-user Run entry. Raises OSError if Windows refuses."""
    if os.name != "nt":
        return
    import winreg

    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
    ) as key:
        if not enabled:
            try:
                winreg.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError:
                pass
            return

        winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, startup_command(app_home))
