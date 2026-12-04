import os
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

MOSCOW = ZoneInfo("Europe/Moscow")
ROOT = Path(__file__).resolve().parents[1]
POOL = ConnectionPool(
    os.getenv("DATABASE_URL", ""),
    min_size=1,
    max_size=12,
    kwargs={"row_factory": dict_row, "options": "-c timezone=Europe/Moscow"},
    open=False,
)


def connect() -> Iterator[Connection]:
    with POOL.connection() as conn:
        yield conn


DB = Annotated[Connection, Depends(connect, scope="function")]


def initialize(conn):
    conn.execute("SELECT pg_advisory_xact_lock(170018)")
    conn.execute((ROOT / "schema.sql").read_text(encoding="utf-8"))


def lock_schedule(conn):
    # Проверка лимита гостя, пересечений и доступности зала
    # использует одну блокировку с изменениями столиков и зон.
    conn.execute("SELECT pg_advisory_xact_lock(170018)")


def expire_bookings(conn):
    conn.execute("""
        WITH expired AS (
            UPDATE bookings SET status_id = 3, updated_at = clock_timestamp()
            WHERE status_id = 1 AND start_time <= clock_timestamp()
            RETURNING id, updated_at
        )
        INSERT INTO booking_status_history
            (booking_id, old_status_id, new_status_id, changed_at, comment)
        SELECT id, 1, 3, updated_at, 'Время начала наступило без подтверждения'
        FROM expired
    """)
