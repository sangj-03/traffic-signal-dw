"""표 정의(sql/migrations/*.sql)를 번호 순서대로 한 번씩만 적용한다."""

from __future__ import annotations

from pathlib import Path

import psycopg

from .settings import PROJECT_ROOT

MIGRATIONS_DIR = PROJECT_ROOT / "sql" / "migrations"


def pending_migrations(applied: set[str], directory: Path = MIGRATIONS_DIR) -> list[Path]:
    return [p for p in sorted(directory.glob("*.sql")) if p.stem not in applied]


def migrate(conn: psycopg.Connection, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """아직 적용하지 않은 파일을 적용하고 그 이름을 돌려준다. 파일 하나가 트랜잭션 하나다."""
    conn.execute("CREATE SCHEMA IF NOT EXISTS ops")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ops.schema_migrations (
            version    text PRIMARY KEY,
            applied_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    applied = {row[0] for row in conn.execute("SELECT version FROM ops.schema_migrations")}
    done: list[str] = []
    for path in pending_migrations(applied, directory):
        with conn.transaction():
            conn.execute(path.read_text(encoding="utf-8"))  # type: ignore[arg-type]
            conn.execute("INSERT INTO ops.schema_migrations (version) VALUES (%s)", (path.stem,))
        done.append(path.stem)
    return done
