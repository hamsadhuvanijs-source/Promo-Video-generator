"""Persistent batch projects and per-product processing state."""

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
BATCH_DB = BASE_DIR / "batches.db"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect():
    connection = sqlite3.connect(BATCH_DB, timeout=30)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_batches():
    with closing(_connect()) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS batches (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                status TEXT NOT NULL,
                settings_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS batch_products (
                id TEXT PRIMARY KEY,
                batch_id TEXT NOT NULL,
                sno TEXT NOT NULL,
                product_name TEXT NOT NULL,
                product_json TEXT NOT NULL,
                image_files_json TEXT NOT NULL,
                status TEXT NOT NULL,
                stage TEXT NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0,
                error TEXT,
                storyboard_json TEXT,
                palette_json TEXT,
                history_id TEXT,
                video_filename TEXT,
                token_usage_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(batch_id, sno),
                FOREIGN KEY(batch_id) REFERENCES batches(id) ON DELETE CASCADE
            )
        """)
        # Safe additive migration for databases created by earlier versions.
        columns = {row[1] for row in connection.execute("PRAGMA table_info(batch_products)")}
        if "token_usage_json" not in columns:
            connection.execute("ALTER TABLE batch_products ADD COLUMN token_usage_json TEXT NOT NULL DEFAULT '{}' ")
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_batch_products_batch ON batch_products(batch_id, sno)"
        )
        connection.commit()


def create_batch(name: str, settings: dict[str, Any], products: list[dict[str, Any]]) -> dict:
    batch_id = uuid.uuid4().hex
    now = _now()
    with closing(_connect()) as connection:
        connection.execute(
            "INSERT INTO batches (id, name, status, settings_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (batch_id, name, "generating_storyboards", json.dumps(settings), now, now),
        )
        for item in products:
            connection.execute("""
                INSERT INTO batch_products (
                    id, batch_id, sno, product_name, product_json, image_files_json,
                    status, stage, progress, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                uuid.uuid4().hex, batch_id, str(item["sno"]), item["product"]["product_name"],
                json.dumps(item["product"], ensure_ascii=False),
                json.dumps(item["image_files"]),
                "queued", "Waiting to generate storyboard", 0, now, now,
            ))
        connection.commit()
    return get_batch(batch_id)


def _product_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "sno": row["sno"],
        "product_name": row["product_name"],
        "product": json.loads(row["product_json"]),
        "image_files": json.loads(row["image_files_json"]),
        "status": row["status"],
        "stage": row["stage"],
        "progress": row["progress"],
        "error": row["error"],
        "storyboard": json.loads(row["storyboard_json"]) if row["storyboard_json"] else None,
        "palette": json.loads(row["palette_json"]) if row["palette_json"] else None,
        "history_id": row["history_id"],
        "video_filename": row["video_filename"],
        "token_usage": json.loads(row["token_usage_json"] or "{}"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def get_batch(batch_id: str) -> dict | None:
    with closing(_connect()) as connection:
        batch = connection.execute("SELECT * FROM batches WHERE id = ?", (batch_id,)).fetchone()
        if batch is None:
            return None
        rows = connection.execute(
            "SELECT * FROM batch_products WHERE batch_id = ? ORDER BY CAST(sno AS INTEGER), sno",
            (batch_id,),
        ).fetchall()
    products = [_product_dict(row) for row in rows]
    statuses = [item["status"] for item in products]
    if products and all(status in {"completed", "failed"} for status in statuses):
        status = "completed" if all(item == "completed" for item in statuses) else "completed_with_errors"
    elif any(status in {"storyboard_ready", "rendering", "completed"} for status in statuses):
        status = "in_progress"
    else:
        status = batch["status"]
    return {
        "id": batch["id"],
        "name": batch["name"],
        "status": status,
        "settings": json.loads(batch["settings_json"]),
        "created_at": batch["created_at"],
        "updated_at": batch["updated_at"],
        "products": products,
        "summary": {
            "total": len(products),
            "queued": statuses.count("queued"),
            "generating_storyboards": statuses.count("generating_storyboard"),
            "ready_for_review": statuses.count("storyboard_ready"),
            "rendering": statuses.count("rendering"),
            "completed": statuses.count("completed"),
            "failed": statuses.count("failed"),
        },
    }


def list_batches() -> list[dict]:
    with closing(_connect()) as connection:
        rows = connection.execute("SELECT id FROM batches ORDER BY created_at DESC").fetchall()
    return [batch for row in rows if (batch := get_batch(row["id"])) is not None]


def get_batch_product(batch_id: str, product_id: str) -> dict | None:
    with closing(_connect()) as connection:
        row = connection.execute(
            "SELECT * FROM batch_products WHERE batch_id = ? AND id = ?",
            (batch_id, product_id),
        ).fetchone()
    return _product_dict(row) if row else None


def update_batch_product(
    batch_id: str,
    product_id: str,
    *,
    status: str | None = None,
    stage: str | None = None,
    progress: int | None = None,
    error: str | None = None,
    storyboard: dict | None = None,
    palette: dict | None = None,
    history_id: str | None = None,
    video_filename: str | None = None,
    token_usage: dict | None = None,
):
    fields = ["updated_at = ?"]
    values: list[Any] = [_now()]
    for column, value in (
        ("status", status),
        ("stage", stage),
        ("progress", max(0, min(100, int(progress))) if progress is not None else None),
        ("error", error),
        ("storyboard_json", json.dumps(storyboard, ensure_ascii=False) if storyboard is not None else None),
        ("palette_json", json.dumps(palette, ensure_ascii=False) if palette is not None else None),
        ("history_id", history_id),
        ("video_filename", video_filename),
        ("token_usage_json", json.dumps(token_usage, ensure_ascii=False) if token_usage is not None else None),
    ):
        if value is not None:
            fields.append(f"{column} = ?")
            values.append(value)
    values.extend([batch_id, product_id])
    with closing(_connect()) as connection:
        connection.execute(
            f"UPDATE batch_products SET {', '.join(fields)} WHERE batch_id = ? AND id = ?",
            values,
        )
        connection.execute("UPDATE batches SET updated_at = ? WHERE id = ?", (_now(), batch_id))
        connection.commit()


initialize_batches()
