from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    home: Path
    config_dir: Path
    config_file: Path
    logs_dir: Path

    @classmethod
    def discover(cls) -> "AppPaths":
        override = os.environ.get("TIMECAPTURE_HOME")
        if override:
            home = Path(override).expanduser().resolve()
        elif getattr(sys, "frozen", False):
            home = Path(sys.executable).resolve().parent
        else:
            current = Path(__file__).resolve()
            home = current.parents[2]
        return cls(
            home=home,
            config_dir=home / "Config",
            config_file=home / "Config" / "settings.json",
            logs_dir=home / "Logs",
        )

    @property
    def backups_dir(self) -> Path:
        return self.home / "Backups"

    def ensure_runtime_folders(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        (self.home / "Database").mkdir(parents=True, exist_ok=True)
        (self.home / "Exports").mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)

    def resolve_user_path(self, value: str) -> Path:
        candidate = Path(value).expanduser()
        if candidate.is_absolute():
            return candidate
        return (self.home / candidate).resolve()
