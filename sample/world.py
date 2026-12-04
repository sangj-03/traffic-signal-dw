"""지어낸 세계: 난수 발생기, 참조 표 읽기, 실제 도로망 자리에 들어가는 교차로 16곳.

여기의 이름 · 번호 · 좌표는 모두 지어낸 것이다. 실제 교차로와 관계가 없다.
"""
from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SEEDS_DIR = PROJECT_ROOT / "dbt" / "seeds"
DEFAULT_SEED = 20260302

REAL_MAP = "realmap_fix"        # 실제 도로망 자리의 맵(참조 표의 map_key)
LEGS = ("N", "E", "S", "W")     # 교차로의 네 진입로(시계 방향)

# 실시간 신호 API의 방향 코드(차가 들어오는 쪽) → 나침반 각도 · 우리말
DIRECTION_DEG = {"nt": 0, "ne": 45, "et": 90, "se": 135, "st": 180, "sw": 225, "wt": 270, "nw": 315}
DIRECTION_KO = {"nt": "북", "ne": "북동", "et": "동", "se": "남동", "st": "남", "sw": "남서", "wt": "서", "nw": "북서"}


def rng_for(seed: int, *key: object) -> np.random.Generator:
    """조각마다 따로 쓰는 난수 발생기. 한 조각을 고쳐도 다른 조각의 값은 그대로다."""
    digest = hashlib.sha256("/".join(str(part) for part in key).encode("utf-8")).digest()
    return np.random.default_rng([seed, int.from_bytes(digest[:8], "big")])


def read_seed(name: str) -> list[dict[str, str]]:
    """dbt 참조 표(dbt/seeds/<name>.csv)를 읽는다. 예시 자료의 구조는 이 표를 따른다."""
    with (SEEDS_DIR / f"{name}.csv").open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def grid_sizes() -> dict[str, tuple[int, int]]:
    """맵 → (행, 열)."""
    return {row["map_key"]: (int(row["grid_rows"]), int(row["grid_cols"])) for row in read_seed("map_catalog")}


@dataclass(frozen=True)
class Signal:
    """실제 도로망 자리의 신호 교차로 1곳."""

    index: int
    tl_id: str                          # 시뮬레이션 맵의 신호 이름
    itst_id: int                        # 실시간 신호 API의 교차로 번호
    name: str                           # API의 교차로 이름
    row: int
    col: int
    leg_codes: tuple[str, str, str, str]    # 북 · 동 · 남 · 서쪽 진입로의 API 방향 코드
    ns_left: str                        # 남북 좌회전: protected(따로 신호) · permissive(비보호) · none(없음)
    has_bicycle: bool                   # 동쪽 진입로에 자전거 신호 칸이 있다
    zero_while_yellow: bool             # 황색 동안 남은 시간을 0으로만 보내는 제어기
    hides_red_walk: bool                # 보행 적색의 남은 시간을 "모름"으로 보내는 제어기

    @property
    def n_phases(self) -> int:
        return 4 if self.ns_left == "protected" else 3

    @property
    def phase_names(self) -> str:
        """진단 코드가 남기는 신호 구성. 번호는 이 순서대로 0부터다."""
        return "WE-through,NS-through,WE-left,NS-left" if self.n_phases == 4 else "WE-through,NS-through,WE-left"

    def code(self, leg: str) -> str:
        return self.leg_codes[LEGS.index(leg)]

    def has_left(self, leg: str) -> bool:
        """이 진입로에 좌회전 신호 칸이 있는가(맵에도 좌회전 연결이 있는가)."""
        return leg in ("E", "W") or self.ns_left != "none"


# 흔한 우리말 낱말에서 고른 이름(로마자, 한글). 4×4로 놓는다.
_NAMES = (
    ("Garam", "가람"), ("Narae", "나래"), ("Dasom", "다솜"), ("Maru", "마루"),
    ("Baram", "바람"), ("Saebyeok", "새벽"), ("Aram", "아람"), ("Jandi", "잔디"),
    ("Chorong", "초롱"), ("Haneul", "하늘"), ("Gaon", "가온"), ("Nuri", "누리"),
    ("Dure", "두레"), ("Miri", "미리"), ("Bora", "보라"), ("Sol", "솔"),
)
_DIAGONAL = {5, 10}             # 도로가 45° 틀어진 교차로: 방향 코드가 ne/se/sw/nw
_NO_NS_LEFT = {3}               # 남북 좌회전이 없는 교차로(신호 3개)
_PERMISSIVE_NS_LEFT = {12}      # 남북 좌회전이 비보호인 교차로(신호 3개)
_BICYCLE = {7}
_ZERO_WHILE_YELLOW = {2, 9}
_HIDES_RED_WALK = {4, 14}


def real_map_signals() -> list[Signal]:
    signals = []
    for index, (roman, korean) in enumerate(_NAMES):
        ns_left = "none" if index in _NO_NS_LEFT else "permissive" if index in _PERMISSIVE_NS_LEFT else "protected"
        signals.append(Signal(
            index=index,
            tl_id=f"{roman}Sageori",
            itst_id=9001 + index,
            name=f"{korean}사거리",
            row=index // 4,
            col=index % 4,
            leg_codes=("ne", "se", "sw", "nw") if index in _DIAGONAL else ("nt", "et", "st", "wt"),
            ns_left=ns_left,
            has_bicycle=index in _BICYCLE,
            zero_while_yellow=index in _ZERO_WHILE_YELLOW,
            hides_red_walk=index in _HIDES_RED_WALK,
        ))
    return signals
