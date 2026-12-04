"""계정 · 권한과 .env 비밀 값 검사."""
from __future__ import annotations

import base64
import dataclasses
import stat
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from ingest.admin import RoleSettings, drop_demo_database, ensure_database, ensure_roles
from ingest.db import connect
from ingest.envfile import GENERATORS, fill_missing_secrets
from ingest.settings import Settings, read_env_file


# ───────── .env 비밀 값 ─────────

def test_fill_creates_only_missing_values_and_keeps_the_rest(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("# 설명\nPOSTGRES_USER=dw\nPOSTGRES_PASSWORD=change-me\nREADER_PASSWORD=already-set\n", encoding="utf-8")

    created = fill_missing_secrets(env)

    values = read_env_file(env)
    assert set(created) == set(GENERATORS) - {"READER_PASSWORD"}
    assert values["READER_PASSWORD"] == "already-set" and values["POSTGRES_USER"] == "dw"
    assert values["POSTGRES_PASSWORD"] not in ("", "change-me")
    assert len(base64.urlsafe_b64decode(values["AIRFLOW_FERNET_KEY"])) == 32      # Fernet 키 규격
    assert env.read_text(encoding="utf-8").startswith("# 설명\n")                # 주석과 순서는 그대로
    assert stat.S_IMODE(env.stat().st_mode) == 0o600                              # 나만 읽는다

    assert fill_missing_secrets(env) == []                                        # 다시 돌려도 바뀌지 않는다
    assert read_env_file(env) == values


def test_generated_values_are_safe_inside_a_connection_url(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("", encoding="utf-8")
    fill_missing_secrets(env)
    for name in ("POSTGRES_PASSWORD", "READER_PASSWORD", "AIRFLOW_DB_PASSWORD"):
        assert read_env_file(env)[name].isalnum()


# ───────── 계정 · 권한 ─────────

@pytest.fixture
def roles(test_database: Settings):
    """이 검사만 쓰는 계정 이름. 끝나면 계정과 Airflow DB를 지운다."""
    tag = uuid.uuid4().hex[:8]
    settings = RoleSettings(
        owner=test_database.pg_user, warehouse_db=test_database.pg_db,
        reader_user=f"test_reader_{tag}", reader_password=f"r{tag}",
        airflow_user=f"test_airflow_{tag}", airflow_password=f"a{tag}", airflow_db=f"test_airflow_db_{tag}",
    )
    with connect(test_database) as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS marts")
        conn.execute("CREATE SCHEMA IF NOT EXISTS reference")
        conn.execute("CREATE TABLE IF NOT EXISTS marts.fct_demo AS SELECT 1 AS n")
        try:
            yield conn, settings
        finally:
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(settings.airflow_db)))
            for role in (settings.reader_user, settings.airflow_user):
                if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
                    conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                    conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
            conn.execute("DROP TABLE IF EXISTS marts.fct_demo, marts.fct_later")


def login(base: Settings, user: str, password: str, dbname: str | None = None) -> psycopg.Connection:
    return connect(dataclasses.replace(base, pg_user=user, pg_password=password, pg_db=dbname or base.pg_db))


@pytest.mark.db
def test_reader_can_read_marts_and_nothing_else(roles, test_database: Settings):
    conn, settings = roles
    ensure_roles(conn, settings)
    ensure_roles(conn, settings)                                                  # 두 번 돌려도 된다

    with login(test_database, settings.reader_user, settings.reader_password) as reader:
        assert reader.execute("SELECT n FROM marts.fct_demo").fetchone() == (1,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            reader.execute("SELECT count(*) FROM raw.team_eval_runs")             # 받은 그대로의 층은 못 본다
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            reader.execute("SELECT count(*) FROM ops.load_file")
        with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction)):
            reader.execute("DELETE FROM marts.fct_demo")
        with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction)):
            reader.execute("CREATE TABLE marts.mine (n int)")

    # dbt가 나중에 새로 만든 표도 읽을 수 있어야 한다
    conn.execute("CREATE TABLE marts.fct_later AS SELECT 2 AS n")
    with login(test_database, settings.reader_user, settings.reader_password) as reader:
        assert reader.execute("SELECT n FROM marts.fct_later").fetchone() == (2,)


@pytest.mark.db
def test_airflow_account_gets_its_own_database_and_cannot_open_the_warehouse(roles, test_database: Settings):
    conn, settings = roles
    done = ensure_roles(conn, settings)
    assert any("만듦" in line for line in done)

    with login(test_database, settings.airflow_user, settings.airflow_password, settings.airflow_db) as airflow:
        airflow.execute("CREATE TABLE meta_check (n int)")                        # 제 DB에서는 표를 만들 수 있다
    with pytest.raises(psycopg.OperationalError):
        login(test_database, settings.airflow_user, settings.airflow_password)    # 웨어하우스 DB에는 못 붙는다

    again = ensure_roles(conn, settings)
    assert any("이미 있음" in line for line in again)


@pytest.mark.db
def test_accounts_without_a_password_are_skipped(roles):
    conn, settings = roles
    done = ensure_roles(conn, dataclasses.replace(settings, reader_password=None, airflow_password=None))
    assert sum("건너뜀" in line for line in done) == 2
    assert conn.execute("SELECT count(*) FROM pg_roles WHERE rolname IN (%s, %s)",
                        (settings.reader_user, settings.airflow_user)).fetchone() == (0,)


# ───────── 예시 자료용 DB ─────────

@pytest.mark.db
def test_database_is_created_once_and_only_demo_names_can_be_dropped(test_database: Settings):
    demo = {**test_database.conn_kwargs(), "dbname": f"signal_dw_test_{uuid.uuid4().hex[:8]}_demo"}
    try:
        assert ensure_database(demo).endswith("만듦")
        assert ensure_database(demo).endswith("이미 있음")                         # 다시 돌려도 된다
        with psycopg.connect(**demo) as inside:
            assert inside.execute("SELECT current_database()").fetchone() == (demo["dbname"],)
        assert drop_demo_database(demo).endswith("지움")
        with connect(test_database) as conn:
            assert conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (demo["dbname"],)).fetchone() is None
        assert drop_demo_database(demo).endswith("지움")                          # 없어도 실패하지 않는다
    finally:
        with connect(test_database) as conn:
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(demo["dbname"])))

    # 이름이 _demo로 끝나지 않는 DB(창고)는 지우지 않는다
    with pytest.raises(ValueError, match="_demo"):
        drop_demo_database(test_database.conn_kwargs())
    with connect(test_database) as conn:
        assert conn.execute("SELECT current_database()").fetchone() == (test_database.pg_db,)
