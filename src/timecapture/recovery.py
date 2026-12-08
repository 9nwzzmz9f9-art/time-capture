"""Launch-time database integrity check, automatic backup and restore.

Kept free of Qt so the decision logic can be driven directly from tests; the
application supplies ``confirm_restore`` to ask the user before restoring.
"""

from __future__ import annotations

import logging
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Callable

from timecapture.database import (
    DEFAULT_BACKUP_KEEP,
    DatabaseManager,
    backup_database,
    list_backups,
    quick_check_problem,
)
from timecapture.logging_setup import LOGGER_NAME


class StartupOutcome(str, Enum):
    PROCEED = "proceed"
    RESTORED = "restored"
    NO_BACKUP = "no_backup"
    DECLINED = "declined"


@dataclass(frozen=True)
class RecoveryResult:
    outcome: StartupOutcome
    database_path: Path
    backup_dir: Path
    backup_path: Path | None = None
    damaged_path: Path | None = None
    problem: str = ""


def prepare_database(
    db_path: Path,
    backup_dir: Path,
    confirm_restore: Callable[[Path], bool] | None = None,
    keep: int = DEFAULT_BACKUP_KEEP,
    today: date | None = None,
    logger: logging.Logger | None = None,
) -> RecoveryResult:
    """Check the database before normal startup and recover it if damaged.

    * Missing database (first run): PROCEED; DatabaseManager will create it.
    * Healthy: take today's backup if there is none yet (before any migration;
      a backup failure is logged and ignored), open it once, then PROCEED.
    * Damaged with a usable backup: ask ``confirm_restore(backup)`` (restore
      without asking when it is None). On yes, move the damaged file aside and
      copy the backup into place -> RESTORED; on no -> DECLINED.
    * Damaged without a usable backup: nothing is touched -> NO_BACKUP.

    Locked or unreadable files raise sqlite3.OperationalError unchanged:
    restoring a backup would not help, so they are not treated as damage.
    """
    log = logger or logging.getLogger(LOGGER_NAME)
    if not db_path.exists():
        return RecoveryResult(StartupOutcome.PROCEED, db_path, backup_dir)

    problem = quick_check_problem(db_path)
    if problem is None:
        backup_path: Path | None = None
        try:
            backup_path = backup_database(
                db_path, backup_dir, keep=keep, today=today, overwrite=False
            )
        except Exception:
            log.exception("Automatic database backup failed; continuing startup")
        problem = _open_problem(db_path)
        if problem is None:
            return RecoveryResult(
                StartupOutcome.PROCEED, db_path, backup_dir, backup_path=backup_path
            )

    log.error("Database %s appears to be damaged: %s", db_path, problem)
    backup = newest_usable_backup(backup_dir, log)
    if backup is None:
        log.error("No usable backup found in %s; database left untouched", backup_dir)
        return RecoveryResult(
            StartupOutcome.NO_BACKUP, db_path, backup_dir, problem=problem
        )
    if confirm_restore is not None and not confirm_restore(backup):
        log.info("User declined to restore %s", backup)
        return RecoveryResult(
            StartupOutcome.DECLINED, db_path, backup_dir, backup_path=backup,
            problem=problem,
        )
    damaged = restore_backup(db_path, backup)
    log.warning("Restored %s from %s; damaged file kept at %s", db_path, backup, damaged)
    return RecoveryResult(
        StartupOutcome.RESTORED, db_path, backup_dir, backup_path=backup,
        damaged_path=damaged, problem=problem,
    )


def newest_usable_backup(
    backup_dir: Path, logger: logging.Logger | None = None
) -> Path | None:
    """Return the newest dated backup that passes quick_check."""
    for candidate in list_backups(backup_dir):
        try:
            if quick_check_problem(candidate) is None:
                return candidate
        except Exception:
            pass
        if logger is not None:
            logger.warning("Skipping unusable backup %s", candidate)
    return None


def restore_backup(
    db_path: Path, backup_path: Path, now: datetime | None = None
) -> Path:
    """Move the damaged database aside, copy backup_path into place.

    The damaged file (and any -wal/-shm beside it, so a stale WAL can never be
    replayed into the restored copy) is renamed to
    ``<name>.damaged-<timestamp>``; nothing is deleted. Returns that path.
    """
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    damaged = db_path.with_name(f"{db_path.name}.damaged-{stamp}")
    counter = 1
    while damaged.exists():
        counter += 1
        damaged = db_path.with_name(f"{db_path.name}.damaged-{stamp}-{counter}")

    db_path.replace(damaged)
    for suffix in ("-wal", "-shm"):
        sidecar = db_path.with_name(db_path.name + suffix)
        if sidecar.exists():
            sidecar.replace(damaged.with_name(damaged.name + suffix))

    temporary = db_path.with_name(db_path.name + ".restore.tmp")
    try:
        shutil.copyfile(backup_path, temporary)
        temporary.replace(db_path)
    finally:
        temporary.unlink(missing_ok=True)
    return damaged


def _open_problem(db_path: Path) -> str | None:
    """Open the database the way the app does; describe damage, if any."""
    try:
        DatabaseManager(db_path)
    except sqlite3.OperationalError:
        raise
    except sqlite3.DatabaseError as exc:
        return str(exc)
    return None
