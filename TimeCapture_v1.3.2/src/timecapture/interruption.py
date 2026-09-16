from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass


@dataclass(frozen=True)
class InterruptionDecision:
    defer: bool
    reason: str = ""


class InterruptionGuard:
    """Extension point for presentation, meeting, and screen-sharing detection."""

    def check(self) -> InterruptionDecision:
        if os.name != "nt":
            return InterruptionDecision(False)
        try:
            if self._foreground_window_is_fullscreen():
                return InterruptionDecision(True, "foreground window is full-screen")
        except Exception:
            return InterruptionDecision(False)
        return InterruptionDecision(False)

    @staticmethod
    def _foreground_window_is_fullscreen() -> bool:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False

        class_name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_name, len(class_name))
        if class_name.value in {"Progman", "WorkerW", "Shell_TrayWnd"}:
            return False

        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return False

        monitor = user32.MonitorFromWindow(hwnd, 2)

        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return False

        window_width = rect.right - rect.left
        window_height = rect.bottom - rect.top
        monitor_width = info.rcMonitor.right - info.rcMonitor.left
        monitor_height = info.rcMonitor.bottom - info.rcMonitor.top

        return (
            window_width >= monitor_width * 0.98
            and window_height >= monitor_height * 0.98
            and rect.left <= info.rcMonitor.left + 3
            and rect.top <= info.rcMonitor.top + 3
        )
