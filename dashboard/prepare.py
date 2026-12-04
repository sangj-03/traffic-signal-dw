"""읽어 온 자료를 화면에 보이기 좋게 다듬는다: 한국 시간, 사람이 읽는 이름."""

from __future__ import annotations

import pandas as pd

from .labels import BOUNDARY_SOURCE_LABEL, ORIGIN_LABEL

KST = "Asia/Seoul"


def to_kst(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """시각 열을 한국 시간으로 바꾸고 시간대 표시를 뗀다(그림과 표가 보는 곳의 시간대와 상관없이 같게 보이도록)."""
    out = frame.copy()
    for column in columns:
        values = pd.to_datetime(out[column], utc=True)
        out[column] = values.dt.tz_convert(KST).dt.tz_localize(None)
    return out


def sessions(frame: pd.DataFrame) -> pd.DataFrame:
    """기록 구간: 한국 시간, 받은 경로 이름, 고르기 상자에 쓸 이름."""
    out = to_kst(frame, ["started_at", "ended_at"])
    out["origin_label"] = out["origin"].map(ORIGIN_LABEL).fillna(out["origin"])
    out["session_label"] = (
        out["started_at"].dt.strftime("%m-%d %H:%M")
        + " · "
        + out["session_minutes"].map(lambda minutes: f"{minutes:.0f}분")
        + " · "
        + out["origin_label"]
    )
    return out


def intervals(frame: pd.DataFrame) -> pd.DataFrame:
    """신호 구간: 한국 시간과, 경계 시각을 어떻게 정했는지의 설명."""
    out = to_kst(frame, ["shown_start_at", "shown_end_at"])
    start = out["start_source"].map(BOUNDARY_SOURCE_LABEL)
    out["boundary_note"] = start.where(out["is_complete"], "기록의 처음이나 끝에 걸려 일부만 봄").fillna("관측한 범위만")
    return out


def first_minutes(frame: pd.DataFrame, minutes: float) -> pd.DataFrame:
    """신호 구간 가운데 기록의 첫 몇 분에 걸친 것만. 창 밖으로 나가는 구간은 창 끝에서 자른다."""
    start = frame["shown_start_at"].min()
    end = start + pd.Timedelta(minutes=minutes)
    out = frame[frame["shown_start_at"] < end].copy()
    out["shown_end_at"] = out["shown_end_at"].clip(upper=end)
    return out
