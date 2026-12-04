""".env에 비어 있는 비밀 값을 만들어 채운다. 이미 있는 값은 건드리지 않는다.

비밀 값은 화면에 찍지 않는다. 무엇을 만들었는지만 이름으로 알려 준다.
"""
from __future__ import annotations

import base64
import os
import secrets
from pathlib import Path

from .settings import PROJECT_ROOT, read_env_file

PLACEHOLDERS = {"", "change-me"}


def _token() -> str:
    return secrets.token_hex(24)            # 영문 소문자와 숫자뿐이라 접속 주소(URL)에 그대로 넣을 수 있다


def _fernet_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


GENERATORS = {
    "POSTGRES_PASSWORD": _token,            # 웨어하우스 계정
    "READER_PASSWORD": _token,              # 읽기 전용 계정(대시보드)
    "AIRFLOW_DB_PASSWORD": _token,          # Airflow 메타데이터 계정
    "AIRFLOW_FERNET_KEY": _fernet_key,      # Airflow가 저장하는 접속 정보 암호화
    "AIRFLOW_JWT_SECRET": _token,           # Airflow 구성 요소 사이 인증
}


def fill_missing_secrets(env_file: Path | None = None) -> list[str]:
    """없는 값(또는 예시 값 그대로인 것)만 만들어 넣고, 만든 항목의 이름을 돌려준다."""
    path = env_file or PROJECT_ROOT / ".env"
    if not path.exists():
        raise SystemExit(f"{path.name} 파일이 없습니다. 먼저 .env.example을 복사하세요.")
    current = read_env_file(path)
    lines = path.read_text(encoding="utf-8").splitlines()
    created = []
    for name, make in GENERATORS.items():
        if current.get(name, "") not in PLACEHOLDERS:
            continue
        value = make()
        for index, line in enumerate(lines):
            if line.split("=", 1)[0].strip() == name:
                lines[index] = f"{name}={value}"
                break
        else:
            lines.append(f"{name}={value}")
        created.append(name)
    if created:
        temp = path.with_name(path.name + ".tmp")
        temp.touch(mode=0o600)
        temp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(temp, path)
    os.chmod(path, 0o600)
    return created
