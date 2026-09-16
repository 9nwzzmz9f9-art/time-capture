from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from timecapture.paths import AppPaths


DEFAULT_SETTINGS: dict[str, Any] = {
    "reminder_interval_minutes": 30,
    "cancel_snooze_minutes": 5,
    "start_with_windows": False,
    "launch_minimized": True,
    "theme": "system",
    "database_location": "Database/timecapture.db",
    "project_list_location": "ProjectList.xlsx",
    "export_location": "Exports",
    "auto_export": True,
    "auto_export_weekly_on_friday": True,
    "pending_weekly_export_week_start": "",
}


class ConfigManager:
    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths
        self._settings: dict[str, Any] = {}
        self.load()

    def load(self) -> dict[str, Any]:
        self.paths.ensure_runtime_folders()
        settings = deepcopy(DEFAULT_SETTINGS)
        if self.paths.config_file.exists():
            with self.paths.config_file.open("r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            if not isinstance(loaded, dict):
                raise ValueError("Config/settings.json must contain a JSON object.")
            settings.update(loaded)
        self._validate(settings)
        self._settings = settings
        self.save()
        return deepcopy(self._settings)

    def save(self) -> None:
        self.paths.config_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.paths.config_file.with_suffix(".json.tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(self._settings, handle, indent=2, sort_keys=True)
            handle.write("\n")
        temporary.replace(self.paths.config_file)

    def update(self, changes: dict[str, Any]) -> None:
        updated = deepcopy(self._settings)
        updated.update(changes)
        self._validate(updated)
        self._settings = updated
        self.save()

    def get(self, key: str, default: Any = None) -> Any:
        return self._settings.get(key, default)

    def as_dict(self) -> dict[str, Any]:
        return deepcopy(self._settings)

    @property
    def database_path(self) -> Path:
        return self.paths.resolve_user_path(str(self.get("database_location")))

    @property
    def project_list_path(self) -> Path:
        return self.paths.resolve_user_path(str(self.get("project_list_location")))

    @property
    def export_directory(self) -> Path:
        return self.paths.resolve_user_path(str(self.get("export_location")))

    @property
    def export_path(self) -> Path:
        return self.export_directory / "TimeCaptureLog.xlsx"

    @staticmethod
    def _validate(settings: dict[str, Any]) -> None:
        interval = int(settings["reminder_interval_minutes"])
        if interval < 5 or interval > 240:
            raise ValueError("Reminder interval must be between 5 and 240 minutes.")
        snooze = int(settings["cancel_snooze_minutes"])
        if snooze < 1 or snooze > 60:
            raise ValueError("Cancel snooze must be between 1 and 60 minutes.")
        if settings["theme"] not in {"system", "light", "dark"}:
            raise ValueError("Theme must be system, light, or dark.")
        for key in ("database_location", "project_list_location", "export_location"):
            if not str(settings[key]).strip():
                raise ValueError(f"{key} cannot be blank.")
