
"""Persistent SQLite metadata for successfully generated product videos."""

import json
import sqlite3
import uuid

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
HISTORY_DB = BASE_DIR / "history.db"
OUTPUT_DIR = BASE_DIR / "outputs"


def _connect():
    connection = sqlite3.connect(HISTORY_DB, timeout=30)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_history():
    """Create required tables and indexes without deleting existing history."""

    with closing(_connect()) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS video_history (
                id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                product_name TEXT NOT NULL,
                video_filename TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                duration_seconds REAL NOT NULL,
                aspect_ratio TEXT NOT NULL,
                input_json TEXT NOT NULL,
                storyboard_json TEXT,
                token_usage_json TEXT NOT NULL DEFAULT '{}'
            )
            """
        )

        # Add token usage to existing databases without discarding history.
        columns = {row[1] for row in connection.execute("PRAGMA table_info(video_history)")}
        if "token_usage_json" not in columns:
            connection.execute("ALTER TABLE video_history ADD COLUMN token_usage_json TEXT NOT NULL DEFAULT '{}' ")

        # Tracks one-time maintenance tasks, including legacy video import.
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS history_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_video_history_created_at
            ON video_history(created_at DESC)
            """
        )

        connection.commit()


def save_history_entry(
    product_data: dict,
    video_filename: str,
    storyboard: dict,
    display_name: str | None = None,
    token_usage: dict | None = None,
) -> dict:
    """Save a successfully generated video and its original inputs."""

    entry_id = uuid.uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()

    product_name = str(
        product_data.get("product_name") or "Untitled product"
    )

    duration = float(
        product_data.get("video_duration_seconds") or 0
    )

    aspect_ratio = str(
        product_data.get("aspect_ratio") or "16:9"
    )

    with closing(_connect()) as connection:
        connection.execute(
            """
            INSERT INTO video_history (
                id,
                display_name,
                product_name,
                video_filename,
                created_at,
                duration_seconds,
                aspect_ratio,
                input_json,
                storyboard_json,
                token_usage_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_id,
                display_name or product_name,
                product_name,
                video_filename,
                created_at,
                duration,
                aspect_ratio,
                json.dumps(product_data, ensure_ascii=False),
                json.dumps(storyboard, ensure_ascii=False),
                json.dumps(token_usage or {}, ensure_ascii=False),
            ),
        )

        connection.commit()

    return get_history_entry(entry_id)


def _row_to_dict(row):
    """Convert a database row into the existing frontend response format."""

    return {
        "id": row["id"],
        "display_name": row["display_name"],
        "product_name": row["product_name"],
        "video_filename": row["video_filename"],
        "video_url": f"/videos/{row['video_filename']}",
        "created_at": row["created_at"],
        "duration_seconds": row["duration_seconds"],
        "aspect_ratio": row["aspect_ratio"],
        "input_data": json.loads(row["input_json"]),
        "token_usage": json.loads(row["token_usage_json"] or "{}"),
        "storyboard": (
            json.loads(row["storyboard_json"])
            if row["storyboard_json"]
            else None
        ),
    }


def _import_existing_mp4_files():
    """
    Import MP4 files created before history tracking existed.

    This scan runs only once. A SQLite metadata marker prevents repeated
    directory scans every time the history endpoint is requested.
    """

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with closing(_connect()) as connection:

        # Acquire a write lock so simultaneous requests cannot perform
        # the initial import more than once.
        connection.execute("BEGIN IMMEDIATE")

        completed = connection.execute(
            """
            SELECT value
            FROM history_metadata
            WHERE key = ?
            """,
            ("legacy_mp4_import_completed",),
        ).fetchone()

        if completed:
            connection.commit()
            return

        known_files = {
            row["video_filename"]
            for row in connection.execute(
                "SELECT video_filename FROM video_history"
            ).fetchall()
        }

        for video_path in OUTPUT_DIR.glob("*.mp4"):

            if video_path.name in known_files:
                continue

            try:
                created_at = datetime.fromtimestamp(
                    video_path.stat().st_mtime,
                    tz=timezone.utc
                ).isoformat()
            except OSError:
                continue

            connection.execute(
                """
                INSERT OR IGNORE INTO video_history (
                    id,
                    display_name,
                    product_name,
                    video_filename,
                    created_at,
                    duration_seconds,
                    aspect_ratio,
                    input_json,
                    storyboard_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "legacy-" + uuid.uuid4().hex,
                    video_path.stem,
                    "Previous generation",
                    video_path.name,
                    created_at,
                    0,
                    "Unknown",
                    json.dumps({"legacy": True}),
                    None,
                ),
            )

        connection.execute(
            """
            INSERT OR REPLACE INTO history_metadata (key, value)
            VALUES (?, ?)
            """,
            (
                "legacy_mp4_import_completed",
                datetime.now(timezone.utc).isoformat(),
            ),
        )

        connection.commit()


def get_history():
    """Return saved video history, importing older MP4 files if necessary."""

    _import_existing_mp4_files()

    with closing(_connect()) as connection:
        rows = connection.execute(
            """
            SELECT *
            FROM video_history
            ORDER BY created_at DESC
            """
        ).fetchall()

    return [_row_to_dict(row) for row in rows]


def get_history_entry(entry_id: str):
    """Retrieve one history entry by ID."""

    with closing(_connect()) as connection:
        row = connection.execute(
            """
            SELECT *
            FROM video_history
            WHERE id = ?
            """,
            (entry_id,),
        ).fetchone()

    return _row_to_dict(row) if row else None


def rename_history_entry(entry_id: str, display_name: str):
    """Rename a history entry without changing its actual MP4 filename."""

    cleaned = display_name.strip()

    if not cleaned:
        raise ValueError("Video name cannot be empty.")

    if len(cleaned) > 120:
        raise ValueError("Video name must be 120 characters or fewer.")

    with closing(_connect()) as connection:
        cursor = connection.execute(
            """
            UPDATE video_history
            SET display_name = ?
            WHERE id = ?
            """,
            (cleaned, entry_id),
        )

        connection.commit()

        if cursor.rowcount == 0:
            return None

    return get_history_entry(entry_id)


# Initialize tables when this module is imported.
initialize_history()
