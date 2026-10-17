import os
import shutil
from datetime import datetime
from pathlib import Path
from django.conf import settings


def get_backups_dir() -> Path:
    backups_dir = settings.BASE_DIR / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    return backups_dir


def get_db_file_path() -> Path:
    db_name = settings.DATABASES["default"]["NAME"]
    # If in test mode with in-memory database, fall back to base db.sqlite3
    if str(db_name).startswith("file:memory") or str(db_name) == ":memory:":
        return settings.BASE_DIR / "db.sqlite3"
    return Path(db_name)


def create_backup(prefix="manual_backup") -> dict:
    """
    Creates a timestamped snapshot of db.sqlite3 in the backups folder.
    """
    db_path = get_db_file_path()
    if not db_path.exists():
        raise FileNotFoundError(f"Database file not found at {db_path}")

    backups_dir = get_backups_dir()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_filename = f"{prefix}_{timestamp}.sqlite3"
    backup_path = backups_dir / backup_filename

    # Perform file copy
    shutil.copy2(db_path, backup_path)

    stat = backup_path.stat()
    return {
        "filename": backup_filename,
        "path": str(backup_path),
        "size_bytes": stat.st_size,
        "size_kb": round(stat.st_size / 1024, 2),
        "created_at": datetime.fromtimestamp(stat.st_mtime),
    }


def list_backups() -> list:
    """
    Lists all SQLite backup files found in the backups/ directory.
    """
    backups_dir = get_backups_dir()
    backup_files = []
    
    for item in sorted(backups_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if item.is_file() and (item.name.endswith(".sqlite3") or item.name.endswith(".bak")):
            stat = item.stat()
            backup_files.append({
                "filename": item.name,
                "size_kb": round(stat.st_size / 1024, 2),
                "modified_at": datetime.fromtimestamp(stat.st_mtime),
                "is_safety": item.name.startswith("pre_restore_safety") or item.name.startswith("pre_migration"),
            })
    return backup_files


def restore_backup(filename: str) -> dict:
    """
    Safely restores a backup file.
    Always takes a safety pre-restore backup first!
    """
    # Prevent path traversal
    safe_filename = os.path.basename(filename)
    backups_dir = get_backups_dir()
    source_path = backups_dir / safe_filename

    if not source_path.exists():
        raise FileNotFoundError(f"Backup file '{safe_filename}' not found.")

    db_path = get_db_file_path()

    # 1. Create safety backup first
    safety_backup = None
    if db_path.exists():
        safety_backup = create_backup(prefix="pre_restore_safety")

    # 2. Overwrite current DB with the backup copy
    shutil.copy2(source_path, db_path)

    return {
        "restored_file": safe_filename,
        "safety_backup": safety_backup["filename"] if safety_backup else None,
        "success": True,
    }
