"""화면 공통 부품: 자료 읽기(캐시), 그림과 표의 묶음, 맵 · 교통량 고르기."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import pandas as pd
import streamlit as st
from pandas.io.formats.style import Styler

from . import charts, data
from .labels import UTURN_RULE_LABEL, UTURN_RULE_ORDER

# 맵을 고르는 상자의 순서: 학습한 맵 → 더 큰 격자 → 공개 데이터셋 → 실제 도로망
MAP_ORDER = ["6x6", "12x12", "ny28x7", "ny16x3", "hz4x4", "jinan3x4", "realmap_fix"]


@st.cache_data(ttl=300, show_spinner=False)
def load(name: str) -> pd.DataFrame:
    """자료 하나를 읽는다. 5분 동안은 읽은 것을 다시 쓴다."""
    return data.read(name)


@st.cache_data(ttl=300, show_spinner=False)
def styles() -> pd.DataFrame:
    """제어 방식의 색 · 선 모양 · 마커 표."""
    return charts.controller_styles(data.read("controllers"))


def source_note() -> str:
    """이 화면이 자료를 어디서 읽는가."""
    sample = " · 예시 자료(지어낸 값)" if data.is_sample() else ""
    if data.source_kind() == "db":
        return "자료: 창고(DB)에서 읽기 전용 계정으로 읽음" + sample
    exported_at = data.exported_at()
    return "자료: 내보낸 파일" + (f"({exported_at} 기준)" if exported_at else "") + sample


def formatted(frame: pd.DataFrame, *, digits: dict[str, int] | None = None, default_digits: int = 1) -> Styler:
    """숫자 열의 표시 형식을 정한다: 정수는 천 단위 구분, 실수는 소수 자릿수 고정(기본 1자리), 빈 값은 빈칸."""
    formats = {}
    for column in frame.columns:
        kind = frame[column].dtype.kind
        if kind in "iu":
            formats[column] = "{:,d}"
        elif kind == "f":
            places = (digits or {}).get(column, default_digits)
            formats[column] = f"{{:,.{places}f}}"
    return frame.style.format(formats, na_rep="")


def table(
    frame: pd.DataFrame,
    columns: dict[str, str],
    *,
    digits: dict[str, int] | None = None,
    percent: Iterable[str] = (),
) -> Styler:
    """표에 보일 열만 골라 이름을 바꾼다. digits = {열: 소수 자릿수}, percent의 열은 비율(0~1)을 %로 바꾼다."""
    out = frame[list(columns)].copy()
    for column in percent:
        out[column] = out[column] * 100
    renamed_digits = {columns[column]: n_digits for column, n_digits in (digits or {}).items()}
    return formatted(out.rename(columns=columns), digits=renamed_digits)


def show_table(shown: Styler) -> None:
    """표 하나. 줄이 많지 않으면 스크롤 없이 전부 보이고, 빈 값은 빈칸으로 둔다."""
    st.dataframe(
        shown,
        hide_index=True,
        width="stretch",
        height="content" if len(shown.data) <= 30 else "auto",
        placeholder="",
    )


def figure(chart, shown: Styler, caption: str, *, key: str, stretch: bool = True) -> None:
    """그림 하나. 같은 자료를 표로도 볼 수 있고, 읽는 법은 그림 아래에 쓴다."""
    tab_figure, tab_table = st.tabs(["그림", "표"])
    with tab_figure:
        st.altair_chart(chart, width="stretch" if stretch else "content", theme=None, key=key)
    with tab_table:
        show_table(shown)
    st.caption(caption)


@dataclass(frozen=True)
class Scope:
    """비교의 범위: 맵 하나, 교통량 종류 하나, 유턴 규칙 하나."""

    map_key: str
    map_label: str
    demand_kind: str
    uturn_rule: str

    def of(self, frame: pd.DataFrame) -> pd.DataFrame:
        return frame[
            (frame["map_key"] == self.map_key) & (frame["demand_kind"] == self.demand_kind) & (frame["uturn_rule"] == self.uturn_rule)
        ]

    @property
    def key(self) -> str:
        return f"{self.map_key}_{self.demand_kind}_{self.uturn_rule}"


def pick_scope(summary: pd.DataFrame, *, key: str) -> Scope:
    """맵 → 교통량 종류 → 유턴 규칙을 차례로 고른다. 고를 것이 하나뿐인 상자는 잠가 둔다."""
    maps = summary[["map_key", "map_label", "n_signals"]].drop_duplicates("map_key").set_index("map_key")
    map_keys = [m for m in MAP_ORDER if m in maps.index] + sorted(set(maps.index) - set(MAP_ORDER))
    col_map, col_kind, col_rule = st.columns(3)
    map_key = col_map.selectbox(
        "맵",
        map_keys,
        format_func=lambda m: f"{maps.loc[m, 'map_label']} · 신호 {int(maps.loc[m, 'n_signals'])}곳",
        key=f"{key}_map",
    )
    on_map = summary[summary["map_key"] == map_key]

    kinds = on_map[["demand_kind", "demand_kind_label"]].drop_duplicates("demand_kind").set_index("demand_kind")
    kind_keys = sorted(kinds.index)
    demand_kind = col_kind.selectbox(
        "교통량",
        kind_keys,
        format_func=lambda k: kinds.loc[k, "demand_kind_label"],
        disabled=len(kind_keys) == 1,
        key=f"{key}_kind_{map_key}",
    )
    on_kind = on_map[on_map["demand_kind"] == demand_kind]

    present = set(on_kind["uturn_rule"])
    rule_keys = [r for r in UTURN_RULE_ORDER if r in present] + sorted(present - set(UTURN_RULE_ORDER))
    default = rule_keys.index("always") if "always" in rule_keys else 0
    uturn_rule = col_rule.selectbox(
        "유턴 연결을 다루는 규칙",
        rule_keys,
        index=default,
        format_func=lambda r: UTURN_RULE_LABEL.get(r, r),
        disabled=len(rule_keys) == 1,
        key=f"{key}_rule_{map_key}_{demand_kind}",
    )
    return Scope(map_key, str(maps.loc[map_key, "map_label"]), demand_kind, uturn_rule)


# ───────────────────────── 운영 상태(모든 화면 맨 위) ─────────────────────────
FRESH_WARN_HOURS = 15  # dbt 소스 최신성 경고와 같은 기준(dbt/models/sources.yml)
BACKUP_WARN_HOURS = 36  # tools/backup.py의 STALE_AFTER와 같은 기준


def load_optional(name: str) -> pd.DataFrame | None:
    """없을 수도 있는 자료를 읽는다. 예전에 내보낸 파일이거나 아직 만들지 않은 마트면 None."""
    try:
        return load(name)
    except Exception:
        return None


def _kst(value) -> str:
    return pd.Timestamp(value).tz_convert("Asia/Seoul").strftime("%m-%d %H:%M")


def status_lines() -> tuple[list[str], list[str]]:
    """경고 띠에 쓸 줄: (실패, 경고). 창고(DB)에서 바로 읽을 때만 본다(내보낸 파일의 알림은 그때의 것이라)."""
    errors: list[str] = []
    warnings: list[str] = []
    if data.source_kind() != "db":
        return errors, warnings
    alerts = load_optional("alerts_recent")
    if alerts is not None and not alerts.empty:
        recent = alerts[alerts["is_last_24h"].astype(bool) & alerts["severity"].isin(["error", "warning"])]
        for row in recent.itertuples():
            repeat = f" ({int(row.n_times)}번째)" if row.n_times > 1 else ""
            (errors if row.severity == "error" else warnings).append(f"{_kst(row.last_raised_at)} {row.message}{repeat}")
    if not data.is_sample():
        fresh = load_optional("freshness")
        if fresh is not None and not fresh.empty and pd.notna(fresh.iloc[0]["hours_ago"]):
            if float(fresh.iloc[0]["hours_ago"]) > FRESH_WARN_HOURS:
                warnings.append(
                    f"마지막으로 받은 신호가 {float(fresh.iloc[0]['hours_ago']):.0f}시간 전입니다. 예약 수집이 한 번 넘게 빠졌습니다."
                )
        backup = load_optional("backup_latest")
        if backup is not None:
            if backup.empty:
                warnings.append("백업 기록이 없습니다(make backup).")
            elif float(backup.iloc[0]["hours_ago"]) > BACKUP_WARN_HOURS:
                warnings.append(f"마지막 백업이 {float(backup.iloc[0]['hours_ago']):.0f}시간 전입니다(make backup-status).")
    return errors, warnings


def status_banner() -> None:
    """24시간 안의 실패 · 경고 알림, 오래된 수집, 오래된 백업을 맨 위에 띄운다. 아무 일 없으면 그리지 않는다."""
    errors, warnings = status_lines()
    where = "\n\n자세한 것은 '수집 상태' 화면의 알림 표에 있습니다."
    if errors:
        st.error("최근 24시간의 실패\n\n" + "\n".join(f"- {line}" for line in errors) + where)
    if warnings:
        st.warning("확인할 것\n\n" + "\n".join(f"- {line}" for line in warnings) + (where if not errors else ""))
