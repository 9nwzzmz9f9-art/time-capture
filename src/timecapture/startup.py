from __future__ import annotations

import os
import sys
from pathlib import Path


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "TimeCapture"


def set_start_with_windows(enabled: bool, app_home: Path) -> None:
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

        if getattr(sys, "frozen", False):
            command = f'"{Path(sys.executable).resolve()}" --minimized'
        else:
            launcher = (app_home / "run_timecapture.bat").resolve()
            command = f'cmd.exe /c "{launcher}"'
        winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)
