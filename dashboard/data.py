"""자료 읽기. DB(읽기 전용 계정)에서 바로 읽거나, 내보낸 파일(parquet)에서 읽는다.

    DASHBOARD_SOURCE=db       DB에서 읽는다(.env의 READER_USER / READER_PASSWORD)
    DASHBOARD_SOURCE=export   dashboard/data/*.parquet에서 읽는다(DB 없이 띄울 때)
    정하지 않으면 DB 설정이 있을 때 DB, 없으면 내보낸 파일.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd

from .queries import DATASETS

DASHBOARD_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = DASHBOARD_DIR.parent
EXPORT_DIR = DASHBOARD_DIR / "data"


def _env() -> dict[str, str]:
    """환경 변수가 먼저이고, 없으면 프로젝트의 .env에서 읽는다."""
    values: dict[str, str] = {}
    env_file = PROJECT_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    values.update({k: v for k, v in os.environ.items() if k.startswith(("POSTGRES_", "READER_", "DASHBOARD_"))})
    return values


def source_kind() -> str:
    values = _env()
    chosen = values.get("DASHBOARD_SOURCE", "").lower()
    if chosen in ("db", "export"):
        return chosen
    return "db" if values.get("READER_PASSWORD") and values.get("POSTGRES_DB") else "export"


def read_from_db(name: str) -> pd.DataFrame:
    """읽기 전용 계정으로 조회 하나를 돌린다. 숫자(numeric)는 실수로 받는다."""
    import psycopg
    from psycopg.types.numeric import FloatLoader

    values = _env()
    with psycopg.connect(
        host=values.get("POSTGRES_HOST", "127.0.0.1"),
        port=int(values.get("POSTGRES_PORT", "5432")),
        user=values.get("READER_USER", "dw_reader"),
        password=values["READER_PASSWORD"],
        dbname=values["POSTGRES_DB"],
        connect_timeout=5,
    ) as conn:
        conn.adapters.register_loader("numeric", FloatLoader)
        with conn.cursor() as cur:
            cur.execute(DATASETS[name])
            columns = [column.name for column in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=columns)


def read_from_export(name: str) -> pd.DataFrame:
    path = EXPORT_DIR / f"{name}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"내보낸 파일이 없습니다: dashboard/data/{name}.parquet (make export로 만듭니다)")
    return pd.read_parquet(path)


def _manifest() -> dict:
    manifest = EXPORT_DIR / "manifest.json"
    return json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}


def exported_at() -> str | None:
    """내보낸 파일을 만든 때(한국 시간). 내보낸 적이 없으면 None."""
    stamp = _manifest().get("exported_at")
    return pd.Timestamp(stamp).tz_convert("Asia/Seoul").strftime("%Y-%m-%d %H:%M") if stamp else None


def db_is_demo() -> bool:
    """접속 설정의 DB가 예시 자료용인가. 예시 자료는 이름이 `_demo`로 끝나는 DB에 넣는다(make demo)."""
    return _env().get("POSTGRES_DB", "").endswith("_demo")


def is_sample() -> bool:
    """지금 읽는 자료가 예시 자료(지어낸 값)인가."""
    if source_kind() == "db":
        return db_is_demo()
    return bool(_manifest().get("sample", False))


def read(name: str) -> pd.DataFrame:
    if name not in DATASETS:
        raise KeyError(f"모르는 자료 이름: {name}")
    return read_from_db(name) if source_kind() == "db" else read_from_export(name)
