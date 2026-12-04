"""DB 연결."""

from __future__ import annotations

import psycopg

from .settings import Settings


def connect(settings: Settings) -> psycopg.Connection:
    """자동 커밋 연결을 돌려준다. 묶어서 처리할 구간은 `with conn.transaction():`으로 감싼다."""
    return psycopg.connect(autocommit=True, **settings.conn_kwargs())
