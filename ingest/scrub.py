"""적재 전에 값 다듬기: 로컬 절대 경로를 지우고, JSON에 넣을 수 없는 수(NaN·무한대)를 빈 값으로 바꾼다."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

# /home/<계정>/ 또는 /data/home/<계정>/ 로 시작하는 경로. 계정 이름이 DB에 남지 않게 한다.
_HOME_PREFIX = re.compile(r"(?:/[A-Za-z0-9_.-]+)?/home/[^/\s\"']+/")
# 윈도우 사용자 폴더(C:/Users/<계정>/ 꼴). 다른 사람 컴퓨터에서 만든 파일에 남아 있을 수 있다.
_WINDOWS_USER_PREFIX = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s\"']+[\\/]+")


def make_scrubber(source_root: Path):
    """원본 폴더 경로는 상대 경로로, 그 밖의 홈 폴더 경로는 `~/`로 바꾸는 함수를 만든다."""
    root_prefix = source_root.as_posix().rstrip("/") + "/"

    def scrub_text(text: str) -> str:
        if "/" not in text and "\\" not in text:
            return text
        text = _HOME_PREFIX.sub("~/", text.replace(root_prefix, ""))
        return _WINDOWS_USER_PREFIX.sub("~/", text)

    def scrub(value: Any) -> Any:
        if isinstance(value, str):
            return scrub_text(value)
        if isinstance(value, float):
            return value if math.isfinite(value) else None
        if isinstance(value, dict):
            return {key: scrub(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [scrub(item) for item in value]
        return value

    return scrub
