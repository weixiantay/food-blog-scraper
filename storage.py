from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


DB_PATH = Path(__file__).with_name("data.sqlite3")


def _table_columns(connection: sqlite3.Connection, table_name: str) -> set[str]:
    rows = connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row[1] for row in rows}


def _add_column_if_missing(connection: sqlite3.Connection, table_name: str, column_name: str, ddl: str) -> None:
    if column_name not in _table_columns(connection, table_name):
        connection.execute(f"ALTER TABLE {table_name} ADD COLUMN {ddl}")


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db() -> None:
    with get_connection() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS crawl_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_url TEXT NOT NULL,
                started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                finished_at TEXT,
                status TEXT NOT NULL DEFAULT 'running',
                total_seeds INTEGER NOT NULL DEFAULT 0,
                attempted_seeds INTEGER NOT NULL DEFAULT 0,
                failed_seeds INTEGER NOT NULL DEFAULT 0,
                discovered_posts INTEGER NOT NULL DEFAULT 0,
                saved_rows INTEGER NOT NULL DEFAULT 0,
                note TEXT
            );

            CREATE TABLE IF NOT EXISTS crawl_run_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER NOT NULL,
                source_url TEXT NOT NULL,
                status TEXT NOT NULL,
                discovered_posts INTEGER NOT NULL DEFAULT 0,
                error TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(run_id) REFERENCES crawl_runs(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS places (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_url TEXT NOT NULL UNIQUE,
                post_title TEXT,
                place_name TEXT,
                location TEXT,
                google_link TEXT,
                rating REAL,
                published_at TEXT,
                excerpt TEXT,
                source_page TEXT,
                raw_json TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_places_rating ON places(rating);
            CREATE INDEX IF NOT EXISTS idx_places_published_at ON places(published_at);
            CREATE INDEX IF NOT EXISTS idx_crawl_run_sources_run_id ON crawl_run_sources(run_id);
            CREATE INDEX IF NOT EXISTS idx_crawl_run_sources_source_url ON crawl_run_sources(source_url);
            """
        )

        _add_column_if_missing(connection, "crawl_runs", "total_seeds", "total_seeds INTEGER NOT NULL DEFAULT 0")
        _add_column_if_missing(connection, "crawl_runs", "attempted_seeds", "attempted_seeds INTEGER NOT NULL DEFAULT 0")
        _add_column_if_missing(connection, "crawl_runs", "failed_seeds", "failed_seeds INTEGER NOT NULL DEFAULT 0")
        _add_column_if_missing(connection, "crawl_runs", "discovered_posts", "discovered_posts INTEGER NOT NULL DEFAULT 0")
        _add_column_if_missing(connection, "crawl_runs", "saved_rows", "saved_rows INTEGER NOT NULL DEFAULT 0")


def start_crawl_run(source_url: str, total_seeds: int) -> int:
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO crawl_runs (source_url, total_seeds)
            VALUES (?, ?)
            """,
            (source_url, total_seeds),
        )
        return int(cursor.lastrowid)


def record_crawl_source(
    run_id: int,
    source_url: str,
    status: str,
    discovered_posts: int = 0,
    error: str | None = None,
) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO crawl_run_sources (run_id, source_url, status, discovered_posts, error)
            VALUES (?, ?, ?, ?, ?)
            """,
            (run_id, source_url, status, discovered_posts, error),
        )


def finish_crawl_run(
    run_id: int,
    attempted_seeds: int,
    failed_seeds: int,
    discovered_posts: int,
    saved_rows: int,
    status: str = "completed",
    note: str | None = None,
) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            UPDATE crawl_runs
            SET finished_at = CURRENT_TIMESTAMP,
                status = ?,
                attempted_seeds = ?,
                failed_seeds = ?,
                discovered_posts = ?,
                saved_rows = ?,
                note = ?
            WHERE id = ?
            """,
            (status, attempted_seeds, failed_seeds, discovered_posts, saved_rows, note, run_id),
        )


def upsert_place(place: dict[str, Any]) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO places (
                source_url, post_title, place_name, location, google_link,
                rating, published_at, excerpt, source_page, raw_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(source_url) DO UPDATE SET
                post_title = excluded.post_title,
                place_name = excluded.place_name,
                location = excluded.location,
                google_link = excluded.google_link,
                rating = excluded.rating,
                published_at = excluded.published_at,
                excerpt = excluded.excerpt,
                source_page = excluded.source_page,
                raw_json = excluded.raw_json,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                place.get("source_url"),
                place.get("post_title"),
                place.get("place_name"),
                place.get("location"),
                place.get("google_link"),
                place.get("rating"),
                place.get("published_at"),
                place.get("excerpt"),
                place.get("source_page"),
                place.get("raw_json"),
            ),
        )


def get_places(rating_filter: int | None = None) -> list[sqlite3.Row]:
    query = """
        SELECT *
        FROM places
    """
    params: list[Any] = []

    if rating_filter is not None:
        query += " WHERE CAST(rating AS INTEGER) = ?"
        params.append(rating_filter)

    query += " ORDER BY published_at DESC, id DESC"

    with get_connection() as connection:
        rows = connection.execute(query, params).fetchall()
    return rows
