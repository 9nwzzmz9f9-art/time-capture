"""Check GitHub for a newer tagged release.

Standard library only and importable without Qt. Network and protocol problems
never raise: they are logged and reported as None so the caller can retry later.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable
from urllib.request import Request, urlopen

from timecapture import __version__
from timecapture.logging_setup import LOGGER_NAME


logger = logging.getLogger(LOGGER_NAME)

REPOSITORY = "9nwzzmz9f9-art/time-capture"
UPDATE_COMMAND = "update_timecapture.bat"
UPDATE_HELP_URL = f"https://github.com/{REPOSITORY}#updating"
CHECK_INTERVAL = timedelta(hours=24)

_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")

Opener = Callable[[Request], bytes]


@dataclass(frozen=True)
class UpdateNotice:
    latest: str
    command: str = UPDATE_COMMAND


def parse_version(text: str) -> tuple[int, int, int] | None:
    """Parse "1.9.0" or "v1.9.0" into a comparable tuple; None for anything else."""
    if not isinstance(text, str):
        return None
    match = _VERSION.fullmatch(text.strip())
    if match is None:
        return None
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def is_newer(current: str, candidate: str) -> bool:
    current_version = parse_version(current)
    candidate_version = parse_version(candidate)
    if current_version is None or candidate_version is None:
        return False
    return candidate_version > current_version


def _fetch(request: Request, timeout: float) -> bytes:
    with urlopen(request, timeout=timeout) as response:
        return response.read()


def latest_tag(
    repository: str = REPOSITORY,
    timeout: float = 6.0,
    opener: Opener | None = None,
) -> str | None:
    """Return the highest version tag name in the repository, or None.

    None covers every failure (offline, timeout, HTTP error, rate limit,
    unexpected JSON) as well as a repository with no version tags.
    """
    request = Request(
        f"https://api.github.com/repos/{repository}/tags?per_page=100",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"TimeCapture/{__version__}",
        },
    )
    fetch = opener or (lambda req: _fetch(req, timeout))
    try:
        payload = json.loads(fetch(request))
        if not isinstance(payload, list):
            raise ValueError(f"expected a list of tags, got {type(payload).__name__}")
        names = [
            tag["name"]
            for tag in payload
            if isinstance(tag, dict) and parse_version(tag.get("name")) is not None
        ]
    except Exception as exc:
        logger.warning("Update check failed: %s", exc)
        return None
    if not names:
        logger.info("Update check found no version tags in %s", repository)
        return None
    return max(names, key=parse_version)


def check_for_update(
    current: str,
    repository: str = REPOSITORY,
    opener: Opener | None = None,
) -> str | None:
    """Return the newer version without a leading "v", or None."""
    tag = latest_tag(repository, opener=opener)
    if tag is None or not is_newer(current, tag):
        return None
    return format_version(tag)


def format_version(text: str) -> str:
    """Normalise "v1.9.0" to "1.9.0"; unparseable text is returned unchanged."""
    parsed = parse_version(text)
    return text if parsed is None else ".".join(str(part) for part in parsed)


def check_is_due(last_checked: str, now: datetime) -> bool:
    """True unless a successful check happened within the last 24 hours.

    ``now`` must be timezone-aware; a stamp without a zone is read as local time.
    A stamp in the future (clock changed) does not block checking.
    """
    try:
        previous = datetime.fromisoformat(last_checked)
    except (TypeError, ValueError):
        return True
    if previous.tzinfo is None:
        previous = previous.astimezone()
    elapsed = now - previous
    return elapsed >= CHECK_INTERVAL or elapsed < timedelta(0)


def notice_for(current: str, latest: str, dismissed: str = "") -> UpdateNotice | None:
    """The notice to show, or None when latest is not newer or was dismissed.

    Dismissing a version also covers anything at or below it, so only a
    release newer than the dismissed one is announced again.
    """
    if not is_newer(current, latest):
        return None
    dismissed_version = parse_version(dismissed)
    if dismissed_version is not None and parse_version(latest) <= dismissed_version:
        return None
    return UpdateNotice(latest=format_version(latest))
