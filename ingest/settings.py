"""설정 읽기. 값은 환경 변수가 먼저이고, 없으면 프로젝트의 .env 파일에서 읽는다."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def read_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE 줄만 읽는다. 주석(#)과 빈 줄은 건너뛴다."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


@dataclass(frozen=True)
class Settings:
    pg_host: str
    pg_port: int
    pg_user: str
    pg_password: str
    pg_db: str
    source_root: Path
    lake_root: Path = PROJECT_ROOT / "lake"

    @property
    def roots(self) -> dict[str, Path]:
        """적재기가 읽는 폴더. source = 실험 원본(읽기만), lake = 수집기가 쓰는 폴더."""
        return {"source": self.source_root, "lake": self.lake_root}

    def conn_kwargs(self) -> dict[str, object]:
        return {
            "host": self.pg_host,
            "port": self.pg_port,
            "user": self.pg_user,
            "password": self.pg_password,
            "dbname": self.pg_db,
        }


def load_settings(env_file: Path | None = None) -> Settings:
    values = read_env_file(env_file or PROJECT_ROOT / ".env")
    values.update({k: v for k, v in os.environ.items() if k.startswith("POSTGRES_") or k in ("SOURCE_ROOT", "LAKE_ROOT")})
    missing = [k for k in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB", "SOURCE_ROOT") if not values.get(k)]
    if missing:
        raise SystemExit(f"설정이 없습니다: {', '.join(missing)} (.env.example 참고)")
    return Settings(
        pg_host=values.get("POSTGRES_HOST", "127.0.0.1"),
        pg_port=int(values.get("POSTGRES_PORT", "5432")),
        pg_user=values["POSTGRES_USER"],
        pg_password=values["POSTGRES_PASSWORD"],
        pg_db=values["POSTGRES_DB"],
        source_root=Path(values["SOURCE_ROOT"]).resolve(),
        lake_root=Path(values.get("LAKE_ROOT") or PROJECT_ROOT / "lake").resolve(),
    )


def load_role_settings(env_file: Path | None = None):
    """계정을 맞출 때 쓰는 설정. 비밀번호가 없는 계정은 만들지 않는다."""
    from .admin import RoleSettings

    names = ("POSTGRES_USER", "POSTGRES_DB", "READER_USER", "READER_PASSWORD",
             "AIRFLOW_DB_USER", "AIRFLOW_DB_PASSWORD", "AIRFLOW_DB_NAME")
    values = read_env_file(env_file or PROJECT_ROOT / ".env")
    values.update({k: v for k, v in os.environ.items() if k in names})
    return RoleSettings(
        owner=values["POSTGRES_USER"],
        warehouse_db=values["POSTGRES_DB"],
        reader_user=values.get("READER_USER") or "dw_reader",
        reader_password=values.get("READER_PASSWORD") or None,
        airflow_user=values.get("AIRFLOW_DB_USER") or "airflow",
        airflow_password=values.get("AIRFLOW_DB_PASSWORD") or None,
        airflow_db=values.get("AIRFLOW_DB_NAME") or "airflow",
    )


@dataclass(frozen=True)
class CollectSettings:
    """수집기 설정. DB 설정이 없어도 읽힌다(수집은 DB에 붙지 않는다)."""
    lake_root: Path
    key_file: Path
    max_calls_per_day: int


def load_collect_settings(env_file: Path | None = None) -> CollectSettings:
    values = read_env_file(env_file or PROJECT_ROOT / ".env")
    values.update({k: v for k, v in os.environ.items() if k in ("LAKE_ROOT", "TDATA_KEY_FILE", "TDATA_MAX_CALLS_PER_DAY")})
    return CollectSettings(
        lake_root=Path(values.get("LAKE_ROOT") or PROJECT_ROOT / "lake").resolve(),
        key_file=Path(values.get("TDATA_KEY_FILE") or "~/.tdata_key").expanduser(),
        max_calls_per_day=int(values.get("TDATA_MAX_CALLS_PER_DAY") or 950),
    )
