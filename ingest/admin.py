"""DB 계정과 권한을 맞춘다(여러 번 돌려도 같은 결과).

표 정의(sql/migrations)와 따로 두는 까닭: 계정은 서버 전체에 걸친 것이고 비밀번호가 들어가서,
저장소에 올리는 SQL 파일에 적을 수 없다. 비밀번호는 .env에서 읽어 이 코드가 넣는다.

만드는 것
  - 읽기 전용 계정(READER_USER): 대시보드가 쓴다. 마트와 참조 표만 읽을 수 있고, raw · ops는 보지 못한다.
  - Airflow 메타데이터 계정과 DB(AIRFLOW_DB_USER / AIRFLOW_DB_NAME): 같은 서버 안의 다른 DB라서
    웨어하우스 표와 섞이지 않는다.
비밀번호가 .env에 없는 항목은 건너뛴다.
"""
from __future__ import annotations

from dataclasses import dataclass

import psycopg
from psycopg import sql

READER_SCHEMAS = ("marts", "reference")


@dataclass(frozen=True)
class RoleSettings:
    owner: str                      # 표를 만드는 계정(dbt가 쓰는 계정)
    warehouse_db: str
    reader_user: str
    reader_password: str | None
    airflow_user: str
    airflow_password: str | None
    airflow_db: str


def _role_exists(conn: psycopg.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone() is not None


def _ensure_login_role(conn: psycopg.Connection, name: str, password: str) -> str:
    """로그인 계정을 만들거나 비밀번호를 맞춘다. 무엇을 했는지 돌려준다."""
    verb = "ALTER" if _role_exists(conn, name) else "CREATE"
    conn.execute(
        sql.SQL("{} ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(
            sql.SQL(verb), sql.Identifier(name), sql.Literal(password)
        )
    )
    return "있던 계정의 비밀번호를 맞춤" if verb == "ALTER" else "계정을 만듦"


def ensure_reader(conn: psycopg.Connection, settings: RoleSettings) -> list[str]:
    """읽기 전용 계정: 마트 · 참조 표의 SELECT만 준다."""
    if not settings.reader_password:
        return [f"읽기 전용 계정({settings.reader_user}): READER_PASSWORD가 없어 건너뜀"]
    done = [f"읽기 전용 계정({settings.reader_user}): " + _ensure_login_role(conn, settings.reader_user, settings.reader_password)]
    reader = sql.Identifier(settings.reader_user)
    owner = sql.Identifier(settings.owner)
    # PostgreSQL은 새 계정에게 public 스키마와 DB 접속을 기본으로 열어 둔다. 필요한 것만 남긴다.
    conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(settings.warehouse_db), reader))
    for schema_name in READER_SCHEMAS:
        schema = sql.Identifier(schema_name)
        if conn.execute("SELECT 1 FROM pg_namespace WHERE nspname = %s", (schema_name,)).fetchone() is None:
            done.append(f"  스키마 {schema_name}: 아직 없어 건너뜀(dbt build 뒤에 다시 돌린다)")
            continue
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema, reader))
        conn.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}").format(schema, reader))
        # dbt는 표를 새로 만들어 바꿔 끼운다. 앞으로 만들어질 표에도 같은 권한이 붙게 한다.
        conn.execute(
            sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA {} GRANT SELECT ON TABLES TO {}").format(owner, schema, reader)
        )
        done.append(f"  스키마 {schema_name}: 읽기 권한")
    conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(reader))
    conn.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '30s'").format(reader))
    return done


def ensure_airflow(conn: psycopg.Connection, settings: RoleSettings) -> list[str]:
    """Airflow 메타데이터용 계정과 DB."""
    if not settings.airflow_password:
        return [f"Airflow 계정({settings.airflow_user}): AIRFLOW_DB_PASSWORD가 없어 건너뜀"]
    done = [f"Airflow 계정({settings.airflow_user}): " + _ensure_login_role(conn, settings.airflow_user, settings.airflow_password)]
    exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (settings.airflow_db,)).fetchone()
    if exists is None:
        conn.execute(
            sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(settings.airflow_db), sql.Identifier(settings.airflow_user))
        )
        done.append(f"  DB {settings.airflow_db}: 만듦")
    else:
        done.append(f"  DB {settings.airflow_db}: 이미 있음")
    return done


def close_warehouse_to_others(conn: psycopg.Connection, settings: RoleSettings) -> list[str]:
    """PostgreSQL은 어떤 계정이든 모든 DB에 접속할 수 있게 열어 둔다. 웨어하우스 DB는 허락한 계정만 붙게 닫는다.

    이렇게 해야 Airflow 메타데이터 계정이 웨어하우스 표를 볼 수 없다(작업은 웨어하우스 계정으로 따로 접속한다).
    """
    warehouse = sql.Identifier(settings.warehouse_db)
    conn.execute(sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(warehouse))
    conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(warehouse, sql.Identifier(settings.owner)))
    return [f"DB {settings.warehouse_db}: 허락한 계정만 접속"]


DEMO_SUFFIX = "_demo"       # 지울 수 있는 DB 이름의 끝. 창고 DB를 실수로 지우지 않게 하는 안전장치다


def _maintenance_connection(conn_kwargs: dict[str, object]) -> psycopg.Connection:
    """DB를 만들거나 지울 때 붙는 연결. 대상 DB가 아직 없을 수 있어 서버에 늘 있는 postgres DB에 붙는다."""
    return psycopg.connect(autocommit=True, **{**conn_kwargs, "dbname": "postgres"})


def ensure_database(conn_kwargs: dict[str, object]) -> str:
    """설정의 DB가 서버에 없으면 만든다. 무엇을 했는지 돌려준다.

    창고 DB는 PostgreSQL 컨테이너가 처음 뜰 때 만들어 준다. 이 함수는 그 밖의 DB(예시 자료용)를 위한 것이다.
    """
    name = str(conn_kwargs["dbname"])
    with _maintenance_connection(conn_kwargs) as conn:
        if conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone() is not None:
            return f"DB {name}: 이미 있음"
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    return f"DB {name}: 만듦"


def drop_demo_database(conn_kwargs: dict[str, object]) -> str:
    """예시 자료용 DB를 지운다. 이름이 `_demo`로 끝나는 DB만 지운다."""
    name = str(conn_kwargs["dbname"])
    if not name.endswith(DEMO_SUFFIX):
        raise ValueError(f"DB {name}: 이름이 {DEMO_SUFFIX}로 끝나는 DB만 지웁니다")
    with _maintenance_connection(conn_kwargs) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
    return f"DB {name}: 지움"


def ensure_roles(conn: psycopg.Connection, settings: RoleSettings) -> list[str]:
    """autocommit 연결이어야 한다(CREATE DATABASE는 트랜잭션 안에서 못 돈다)."""
    return close_warehouse_to_others(conn, settings) + ensure_airflow(conn, settings) + ensure_reader(conn, settings)
