import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _database_path() -> Path:
    return Path(os.getenv("ASSISTANT_DB_PATH", str(BASE_DIR / "assistant.sqlite3")))


@contextmanager
def _connect():
    database = _database_path()
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_storage() -> None:
    with _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_messages_conversation
                ON messages(conversation_id, id);
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY,
                email_id TEXT,
                title TEXT NOT NULL,
                due_date TEXT,
                priority TEXT NOT NULL CHECK (priority IN ('low', 'medium', 'high')),
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'done')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(email_id, title)
            );
            CREATE TABLE IF NOT EXISTS email_summaries (
                id INTEGER PRIMARY KEY,
                summary TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            """
        )


def add_message(conversation_id: str, role: str, content: str) -> None:
    with _connect() as connection:
        connection.execute(
            "INSERT INTO messages (conversation_id, role, content) VALUES (?, ?, ?)",
            (conversation_id, role, content),
        )


def get_messages(conversation_id: str, limit: int = 40) -> list[dict]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT role, content FROM messages
            WHERE conversation_id = ?
            ORDER BY id DESC LIMIT ?
            """,
            (conversation_id, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def save_analysis(summary: str, tasks: list[dict]) -> None:
    with _connect() as connection:
        connection.execute(
            "INSERT INTO email_summaries (summary) VALUES (?)", (summary,)
        )
        for task in tasks:
            connection.execute(
                """
                INSERT INTO tasks (email_id, title, due_date, priority)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(email_id, title) DO UPDATE SET
                    due_date = excluded.due_date,
                    priority = excluded.priority
                """,
                (
                    task.get("email_id"),
                    task["title"],
                    task.get("due_date"),
                    task["priority"],
                ),
            )


def get_tasks() -> list[dict]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT id, email_id, title, due_date, priority, status, created_at
            FROM tasks
            ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END,
                     due_date IS NULL, due_date ASC, id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def update_task_status(task_id: int, status: str) -> bool:
    with _connect() as connection:
        cursor = connection.execute(
            "UPDATE tasks SET status = ? WHERE id = ?", (status, task_id)
        )
    return cursor.rowcount > 0


def get_latest_summary() -> str | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT summary FROM email_summaries ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return row["summary"] if row else None
