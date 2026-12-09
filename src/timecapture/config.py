from __future__ import annotations

import json
import logging
from copy import deepcopy
import re
from datetime import datetime, time
from pathlib import Path
from typing import Any

from timecapture.logging_setup import LOGGER_NAME
from timecapture.paths import AppPaths


logger = logging.getLogger(LOGGER_NAME)


DEFAULT_SETTINGS: dict[str, Any] = {
    "reminder_interval_minutes": 30,
    "cancel_snooze_minutes": 5,
    "start_with_windows": False,
    "launch_minimized": True,
    "theme": "light",
    "database_location": "Database/timecapture.db",
    "project_list_location": "ProjectList.xlsx",
    "export_location": "Exports",
    "auto_export": True,
    "auto_export_weekly_on_friday": True,
    "pending_weekly_export_week_start": "",
    "workday_start": "09:00",
    "check_for_updates": True,
    # Version whose notice the user closed; that version is not announced again.
    "update_dismissed_version": "",
    # ISO timestamp of the last successful check; failures leave it unchanged.
    "update_last_checked": "",
    # Highest version found by that check, so the notice survives a restart
    # within the 24-hour window without another network call.
    "update_latest_version": "",
}

DEFAULT_WORKDAY_START = time(9, 0)
_HH_MM = re.compile(r"(\d{1,2}):(\d{2})")


def parse_workday_start(value: Any) -> time:
    """Parse an "HH:MM" 24-hour string; anything unparseable gives 09:00."""
    parsed = _parse_hh_mm(value)
    return DEFAULT_WORKDAY_START if parsed is None else parsed


def _parse_hh_mm(value: Any) -> time | None:
    match = _HH_MM.fullmatch(value.strip()) if isinstance(value, str) else None
    if match is None:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return time(hour, minute)


class ConfigManager:
    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths
        self._settings: dict[str, Any] = {}
        self.load()

    def load(self) -> dict[str, Any]:
        """Load settings; an unreadable file is set aside and defaults are used.

        A settings file that is not valid JSON, is not a JSON object, or holds
        invalid values is renamed to ``settings.json.bad-<timestamp>`` and the
        reason is left in ``load_warning`` so startup can continue.
        """
        self.load_warning: str | None = None
        self.paths.ensure_runtime_folders()
        settings = deepcopy(DEFAULT_SETTINGS)
        persist = True
        if self.paths.config_file.exists():
            try:
                with self.paths.config_file.open("r", encoding="utf-8") as handle:
                    loaded = json.load(handle)
                if not isinstance(loaded, dict):
                    raise ValueError("Config/settings.json must contain a JSON object.")
                candidate = deepcopy(DEFAULT_SETTINGS)
                candidate.update(loaded)
                self._normalize(candidate)
                self._validate(candidate)
                settings = candidate
            except (OSError, ValueError, TypeError) as exc:
                persist = self._set_aside_bad_file(exc)
        self._validate(settings)
        self._settings = settings
        if persist:
            self.save()
        return deepcopy(self._settings)

    def _set_aside_bad_file(self, error: Exception) -> bool:
        """Rename the unreadable settings file; return whether it is safe to save."""
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        bad_path = self.paths.config_file.with_name(
            f"{self.paths.config_file.name}.bad-{stamp}"
        )
        try:
            self.paths.config_file.replace(bad_path)
        except OSError:
            logger.exception("Could not set aside unreadable settings file")
            self.load_warning = (
                f"Settings could not be read ({error}); using defaults for this session."
            )
            # Leave the original file alone rather than overwrite it.
            return False
        logger.warning(
            "Settings file could not be read (%s); moved to %s", error, bad_path
        )
        self.load_warning = (
            f"Settings could not be read, so defaults are in use. "
            f"The old file was kept as {bad_path.name}."
        )
        return True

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
        self._normalize(updated)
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
    def _normalize(settings: dict[str, Any]) -> None:
        """Repair values that have a safe fallback instead of rejecting the file."""
        raw = settings.get("workday_start")
        if _parse_hh_mm(raw) is None:
            logger.warning("Invalid workday_start %r; using 09:00", raw)
        settings["workday_start"] = parse_workday_start(raw).strftime("%H:%M")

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
