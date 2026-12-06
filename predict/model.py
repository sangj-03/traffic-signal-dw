"""신호 예측 모델과 채점 — 순수 함수만(DB를 모른다).

네 모델을 같은 방법으로 채점한다.

  tod_plan   시간대 계획표. 차량 동작(교차로 · 진입 방향 · 직진/좌회전)마다, 요일 종류(평일 · 주말)와 시(0~23시)마다
             그 시간대를 본 가장 최근 날의 주기 · 녹색 시작 위상 · 녹색 시간 · 황색 시간을 기억해 두고,
             같은 시간대의 신호를 그것으로 맞힌다. 같은 요일 종류의 그 시간대를 본 적이 없으면 다른 요일 종류의 것을 쓰고,
             그것도 없으면 맞히지 않는다(범위 밖).
  last_plan  비교 기준. 시간대를 가리지 않고, 그 동작을 본 가장 최근 기록 구간의 계획을 그대로 쓴다.
             "신호는 하루 종일 같은 계획으로 돈다"고 보는 셈이다.
  pooled_plan  두 번째 비교 모델. tod_plan과 같은 시간대 칸을 쓰되, 가장 최근 날 하나가 아니라 그 시간대를 본 여러 날을 모은다
             (주기가 가장 최근 날과 같은 날만. 위상은 날마다의 위상을 원 위에서 평균, 녹색 · 황색 시간은 중앙값).
             계획이 날마다 같다면 날이 쌓일수록 추정의 흔들림이 줄어 tod_plan보다 낫고, 계획이 바뀌면 옛 위상이 섞여 나빠진다.
             tod_plan이 "가장 최근 날만" 쓰는 선택이 맞는지 확인하려고 함께 채점한다. 날이 하나뿐인 칸에서는 tod_plan과 같다.
  dow_plan   세 번째 비교 모델(2026-12-06에 더함). tod_plan과 같되 요일 종류를 평일 · 토요일 · 일요일(공휴일 포함) 세 갈래로 나눈다.
             12/6 08시 채점에서 교차로 16곳 모두 토요일과 일요일의 08시 주기가 달랐다(토 131~166초, 일 126~140초).
             같은 갈래의 그 시간대를 본 적이 없으면 tod_plan과 똑같이 맞힌다. 그래서 예측하는 녹색 시작은 tod_plan과 같고,
             두 모델이 갈리는 것은 같은 갈래를 본 칸뿐이다. 공휴일을 일요일과 묶은 것은 가정이다(처음 확인할 날: 12/25).
             12/6 08시의 결과를 보고 정한 모델이라 그 뒤에 시작한 기록 구간만 채점한다(FIRST_TEST_FROM).

위상은 한국 시간 자정부터 센 초를 주기로 나눈 나머지다. 시간대마다 정해진 계획으로 도는 신호라면 같은 시각의 위상이
날마다 같다(2026-12-04 확인: 11/26과 12/4의 13시, 주기가 그대로였던 12곳의 녹색 시작이 중앙값 0.7초 차이).
주기는 정수 초로 둔다(제어기의 주기가 정수 초다).
주기는 교차로 단위로 잡는다. 한 교차로의 동작들은 같은 주기로 돌고, 녹색 시작 시각은 몇 초 간격의 관측으로 추정한 값이라
간격 하나하나에 ±2~3초의 흔들림이 있다. 동작 하나의 간격 몇 개로는 160초가 159초로 잡히기도 해서(12/4 실제 자료) 모아서 센다.

채점은 두 가지다.
  녹색 시작 오차  실제 녹색이 켜진 시각 − 예측한 녹색 시작 시각(초). 가장 가까운 예측과 비교하므로 −주기/2 ~ +주기/2.
                 아무렇게나 찍으면 절댓값의 평균이 주기의 1/4(160초 주기면 40초)이다.
  신호 색 맞힘   관측된 순간마다 예측한 색(녹색 · 황색 · 적색)이 관측과 같았는가.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from itertools import pairwise

import numpy as np

MovementKey = tuple[int, str, str]  # (교차로 번호, 진입 방향 코드, 동작 코드 St · Lt)

WEEKDAY, WEEKEND = "weekday", "weekend"
DAY_TYPES = (WEEKDAY, WEEKEND)
SATURDAY, SUNDAY_HOLIDAY = "saturday", "sunday_holiday"
DAY_GROUPS = (WEEKDAY, SATURDAY, SUNDAY_HOLIDAY)  # dow_plan의 요일 갈래
MODEL_NAMES = ("tod_plan", "last_plan", "pooled_plan", "dow_plan")

KST = timezone(timedelta(hours=9))
# 모델을 정한 뒤에 시작한 기록 구간만 채점하는 모델. 정하기 전에 본 구간으로 채점하면 그 구간에 맞춰 정한 셈이기 때문이다.
# dbt_project.yml의 vars.forecast_dow_plan_first_test_from과 같아야 한다(tests/test_predict.py가 확인한다).
FIRST_TEST_FROM: dict[str, datetime] = {"dow_plan": datetime(2026, 12, 6, 15, 0, tzinfo=KST)}
STATES = ("green", "yellow", "red")

MIN_GREENS = 3  # 한 시간대의 계획을 잡는 데 필요한 녹색 시작 수(그날 그 시간대에서)
CYCLE_RANGE = (40.0, 300.0)  # 이어진 녹색 시작 간격 가운데 주기로 믿는 범위(녹색을 하나 놓친 간격 등을 거른다)
YELLOW_RANGE = (0.5, 10.0)
DEFAULT_YELLOW_S = 3.0

PARAMS = {
    "bucket": "hour_of_day",
    "day_types": list(DAY_TYPES),
    "phase_reference": "local_midnight",
    "recency": "latest_day_in_bucket",
    "min_greens": MIN_GREENS,
    "cycle_range_s": list(CYCLE_RANGE),
    "cycle_rounding": "integer_seconds",
    "default_yellow_s": DEFAULT_YELLOW_S,
}
MODEL_PARAMS = {
    "dow_plan": {
        "day_types": list(DAY_GROUPS),
        "fallback": "tod_plan",
        "first_test_from": FIRST_TEST_FROM["dow_plan"].isoformat(),
    },
}


def model_params(model_name: str) -> dict:
    """채점 기록(ml.forecast_run.params)에 남기는 매개변수. 모델마다 다른 것만 PARAMS 위에 덮는다."""
    return {**PARAMS, **MODEL_PARAMS.get(model_name, {})}


# ───────── 자료 ─────────


@dataclass(frozen=True)
class GreenStart:
    """녹색 한 번의 시작. duration_s는 끝까지 본 녹색에만 있다."""

    key: MovementKey
    session_start: datetime
    at: float  # 유닉스 초
    sod: float  # 한국 시간 자정부터 초
    day: date  # 한국 날짜
    duration_s: float | None = None
    start_source: str | None = None  # announced(남은 시간으로 계산) · midpoint(두 관측의 가운데)


@dataclass(frozen=True)
class Yellow:
    """끝까지 본 황색 한 번."""

    key: MovementKey
    sod: float
    day: date
    duration_s: float


@dataclass(frozen=True)
class StateObservation:
    """관측 한 번: 그 순간의 신호 색."""

    key: MovementKey
    sod: float
    day: date
    state: str


@dataclass(frozen=True)
class Plan:
    cycle_s: float
    phase_s: float  # [0, cycle_s)
    green_s: float | None
    yellow_s: float
    n_greens: int
    spread: float  # 0이면 녹색 시작이 매번 같은 위상, 1에 가까울수록 흩어짐
    source_day: date
    source_session_start: datetime


@dataclass(frozen=True)
class GreenScore:
    green: GreenStart
    basis: str  # same_day_type · other_day_type · latest_session · none
    plan: Plan | None
    error_s: float | None


@dataclass(frozen=True)
class StateScore:
    key: MovementKey
    basis: str
    n_obs: int
    n_correct: int


# ───────── 기본 계산 ─────────


def day_type(day: date, holidays: Collection[date] = frozenset()) -> str:
    """토 · 일 · 공휴일은 주말, 나머지는 평일."""
    return WEEKEND if day.weekday() >= 5 or day in holidays else WEEKDAY


def day_group(day: date, holidays: Collection[date] = frozenset()) -> str:
    """dow_plan의 요일 갈래: 일요일 · 공휴일, 토요일, 나머지(평일). 토요일인 공휴일은 공휴일로 센다."""
    if day.weekday() == 6 or day in holidays:
        return SUNDAY_HOLIDAY
    return SATURDAY if day.weekday() == 5 else WEEKDAY


def hour_of(sod: float) -> int:
    return int(sod // 3600) % 24


def circular_phase(sods: Iterable[float], cycle_s: float) -> tuple[float, float]:
    """녹색 시작 시각들의 위상(원형 평균)과 흩어짐(1 − 평균 벡터 길이)."""
    values = np.asarray(list(sods), dtype=float)
    angles = 2.0 * np.pi * np.mod(values, cycle_s) / cycle_s
    mean_cos, mean_sin = float(np.cos(angles).mean()), float(np.sin(angles).mean())
    phase = (math.atan2(mean_sin, mean_cos) / (2.0 * math.pi) * cycle_s) % cycle_s
    return wrap_phase(phase, cycle_s), max(0.0, 1.0 - math.hypot(mean_cos, mean_sin))


def wrap_phase(phase_s: float, cycle_s: float, digits: int | None = None) -> float:
    """위상을 [0, 주기)에 넣는다. 반올림하면 주기와 같아질 수 있어(159.9996 → 160.0) 그때는 0으로 둔다."""
    value = phase_s % cycle_s
    if digits is not None:
        value = round(value, digits)
    return 0.0 if value >= cycle_s else value


def cycle_gaps(greens: Iterable[GreenStart]) -> list[tuple[GreenStart, float]]:
    """같은 기록 구간에서 이어진 녹색 시작의 간격(= 주기 한 번). 간격은 뒤쪽 녹색에 붙인다."""
    by_run: dict[tuple[MovementKey, datetime], list[GreenStart]] = defaultdict(list)
    for green in greens:
        by_run[(green.key, green.session_start)].append(green)
    gaps: list[tuple[GreenStart, float]] = []
    for items in by_run.values():
        items.sort(key=lambda g: g.at)
        for previous, current in pairwise(items):
            gap = current.at - previous.at
            if CYCLE_RANGE[0] <= gap <= CYCLE_RANGE[1]:
                gaps.append((current, gap))
    return gaps


def estimate_plan(greens: list[GreenStart], gaps: list[float], yellows: list[float], fallback_yellow_s: float | None = None) -> Plan | None:
    """동작 하나의 녹색 시작 몇 개와, 그 교차로의 녹색 시작 간격들로 계획 하나를 잡는다. 자료가 모자라면 None."""
    if len(greens) < MIN_GREENS or not gaps:
        return None
    cycle = float(round(float(np.median(gaps))))
    if cycle <= 0:
        return None
    phase, spread = circular_phase((g.sod for g in greens), cycle)
    durations = [g.duration_s for g in greens if g.duration_s is not None and 0 < g.duration_s < cycle]
    usable_yellows = [y for y in yellows if YELLOW_RANGE[0] <= y <= YELLOW_RANGE[1]]
    if usable_yellows:
        yellow = float(np.median(usable_yellows))
    else:
        yellow = fallback_yellow_s if fallback_yellow_s is not None else DEFAULT_YELLOW_S
    latest = max(greens, key=lambda g: g.at)
    return Plan(
        cycle_s=cycle,
        phase_s=phase,
        green_s=float(np.median(durations)) if durations else None,
        yellow_s=yellow,
        n_greens=len(greens),
        spread=spread,
        source_day=latest.day,
        source_session_start=latest.session_start,
    )


def _yellow_fallbacks(yellows: Iterable[Yellow]) -> dict[MovementKey, float]:
    by_key: dict[MovementKey, list[float]] = defaultdict(list)
    for yellow in yellows:
        if YELLOW_RANGE[0] <= yellow.duration_s <= YELLOW_RANGE[1]:
            by_key[yellow.key].append(yellow.duration_s)
    return {key: float(np.median(values)) for key, values in by_key.items()}


# ───────── 모델 맞추기 ─────────

TodKey = tuple[MovementKey, str, int]  # (동작, 요일 종류, 시)
DayKind = Callable[[date, Collection[date]], str]  # 날 → 요일 종류(day_type) 또는 요일 갈래(day_group)


def _daily_plans(
    greens: list[GreenStart], yellows: list[Yellow], holidays: Iterable[date] = (), kind_of: DayKind = day_type
) -> dict[TodKey, dict[date, Plan]]:
    """시간대(동작 × 요일 종류 × 시)마다, 그 시간대를 본 날마다 따로 잡은 계획. 자료가 모자란 날은 빠진다."""
    holidays = frozenset(holidays)

    def bucket(key: MovementKey, sod: float, day: date) -> tuple[MovementKey, str, int, date]:
        return key, kind_of(day, holidays), hour_of(sod), day

    greens_by: dict[tuple, list[GreenStart]] = defaultdict(list)
    for green in greens:
        greens_by[bucket(green.key, green.sod, green.day)].append(green)
    gaps_by: dict[tuple, list[float]] = defaultdict(list)  # 교차로 단위: (교차로, 요일 종류, 시, 날)
    for green, gap in cycle_gaps(greens):
        key, kind, hour, day = bucket(green.key, green.sod, green.day)
        gaps_by[(key[0], kind, hour, day)].append(gap)
    yellows_by: dict[tuple, list[float]] = defaultdict(list)
    for yellow in yellows:
        yellows_by[bucket(yellow.key, yellow.sod, yellow.day)].append(yellow.duration_s)
    fallback = _yellow_fallbacks(yellows)

    plans: dict[TodKey, dict[date, Plan]] = defaultdict(dict)
    for (key, kind, hour, day), day_greens in greens_by.items():
        plan = estimate_plan(
            day_greens, gaps_by.get((key[0], kind, hour, day), []), yellows_by.get((key, kind, hour, day), []), fallback.get(key)
        )
        if plan is not None:
            plans[(key, kind, hour)][day] = plan
    return dict(plans)


def fit_tod_plans(
    greens: list[GreenStart], yellows: list[Yellow], holidays: Iterable[date] = (), kind_of: DayKind = day_type
) -> dict[TodKey, Plan]:
    """시간대 계획표. 시간대마다 그 시간대를 본 가장 최근 날의 자료만 쓴다(계획이 바뀌면 바로 따라간다).

    kind_of를 day_group으로 주면 dow_plan의 칸(평일 · 토요일 · 일요일 · 공휴일)으로 나눈다.
    """
    return {slot: by_day[max(by_day)] for slot, by_day in _daily_plans(greens, yellows, holidays, kind_of).items()}


def fit_pooled_plans(greens: list[GreenStart], yellows: list[Yellow], holidays: Iterable[date] = ()) -> dict[TodKey, Plan]:
    """비교 모델: 시간대마다 그 시간대를 본 여러 날의 계획을 모은다.

    위상은 자정부터 센 초를 주기로 나눈 나머지라 주기가 다른 날끼리는 섞을 수 없다(주기가 바뀌었다면 계획이 바뀐 것이기도 하다).
    그래서 가장 최근 날과 주기가 같은 날만 모은다. 날마다 같은 무게로 센다(녹색이 많이 잡힌 날이 이기지 않게).
    """
    plans: dict[TodKey, Plan] = {}
    for slot, by_day in _daily_plans(greens, yellows, holidays).items():
        latest = by_day[max(by_day)]
        same = [plan for plan in by_day.values() if plan.cycle_s == latest.cycle_s]
        if len(same) == 1:
            plans[slot] = latest
            continue
        phase, spread = circular_phase((plan.phase_s for plan in same), latest.cycle_s)
        green_values = [plan.green_s for plan in same if plan.green_s is not None]
        plans[slot] = Plan(
            cycle_s=latest.cycle_s,
            phase_s=phase,
            green_s=float(np.median(green_values)) if green_values else None,
            yellow_s=float(np.median([plan.yellow_s for plan in same])),
            n_greens=sum(plan.n_greens for plan in same),
            spread=spread,
            source_day=latest.source_day,
            source_session_start=latest.source_session_start,
        )
    return plans


def fit_last_plans(greens: list[GreenStart], yellows: list[Yellow]) -> dict[MovementKey, Plan]:
    """비교 기준: 동작마다 그 동작을 본 가장 최근 기록 구간 하나로 잡은 계획."""
    by_run: dict[tuple[MovementKey, datetime], list[GreenStart]] = defaultdict(list)
    for green in greens:
        by_run[(green.key, green.session_start)].append(green)
    gaps_by: dict[tuple[int, datetime], list[float]] = defaultdict(list)  # 교차로 단위
    for green, gap in cycle_gaps(greens):
        gaps_by[(green.key[0], green.session_start)].append(gap)
    fallback = _yellow_fallbacks(yellows)
    sessions_by_key: dict[MovementKey, list[datetime]] = defaultdict(list)
    for key, session_start in by_run:
        sessions_by_key[key].append(session_start)
    plans: dict[MovementKey, Plan] = {}
    for key, starts in sessions_by_key.items():
        for session_start in sorted(starts, reverse=True):
            run = by_run[(key, session_start)]
            # 그 기록 구간의 황색만 쓰려면 구간 경계를 알아야 하므로, 황색은 동작 전체의 중앙값을 쓴다
            plan = estimate_plan(run, gaps_by.get((key[0], session_start), []), [], fallback.get(key))
            if plan is not None:
                plans[key] = plan
                break
    return plans


# ───────── 예측 · 채점 ─────────

Lookup = Callable[[MovementKey, date, float], tuple[Plan | None, str]]


def tod_lookup(plans: dict[TodKey, Plan], holidays: Iterable[date] = ()) -> Lookup:
    holidays = frozenset(holidays)

    def lookup(key: MovementKey, day: date, sod: float) -> tuple[Plan | None, str]:
        kind, hour = day_type(day, holidays), hour_of(sod)
        plan = plans.get((key, kind, hour))
        if plan is not None:
            return plan, "same_day_type"
        other = WEEKEND if kind == WEEKDAY else WEEKDAY
        plan = plans.get((key, other, hour))
        if plan is not None:
            return plan, "other_day_type"
        return None, "none"

    return lookup


def dow_lookup(dow_plans: dict[TodKey, Plan], tod_plans: dict[TodKey, Plan], holidays: Iterable[date] = ()) -> Lookup:
    """dow_plan: 같은 요일 갈래(평일 · 토 · 일 · 공휴일)의 그 시간대를 먼저 쓰고, 없으면 tod_plan과 똑같이 맞힌다.

    tod_plan 쪽에서 찾은 칸은 다른 갈래의 날에서 배운 것이라 basis는 other_day_type이다. 평일 칸은 두 모델이 같으므로,
    평일 칸이 없을 때 tod_plan이 쓰는 것은 주말 칸이다.
    """
    holidays = frozenset(holidays)
    fallback = tod_lookup(tod_plans, holidays)

    def lookup(key: MovementKey, day: date, sod: float) -> tuple[Plan | None, str]:
        plan = dow_plans.get((key, day_group(day, holidays), hour_of(sod)))
        if plan is not None:
            return plan, "same_day_type"
        plan, _ = fallback(key, day, sod)
        return (plan, "other_day_type") if plan is not None else (None, "none")

    return lookup


def last_lookup(plans: dict[MovementKey, Plan]) -> Lookup:
    def lookup(key: MovementKey, day: date, sod: float) -> tuple[Plan | None, str]:
        plan = plans.get(key)
        return (plan, "latest_session") if plan is not None else (None, "none")

    return lookup


def phase_error(sod: float, plan: Plan) -> float:
    """실제 녹색 시작이 가장 가까운 예측보다 몇 초 늦었나(−주기/2 ~ +주기/2)."""
    cycle = plan.cycle_s
    return ((sod - plan.phase_s + cycle / 2.0) % cycle) - cycle / 2.0


def predicted_state(sod: float, plan: Plan) -> str | None:
    """그 순간의 색. 녹색 시간을 모르는 계획이면 None."""
    if plan.green_s is None:
        return None
    position = (sod - plan.phase_s) % plan.cycle_s
    if position < plan.green_s:
        return "green"
    if position < plan.green_s + plan.yellow_s:
        return "yellow"
    return "red"


def score(lookup: Lookup, greens: list[GreenStart], observations: list[StateObservation]) -> tuple[list[GreenScore], list[StateScore]]:
    """기록 구간 하나를 채점한다. 예측할 수 없는 것은 basis = none으로 센다(범위 밖)."""
    green_scores = []
    for green in greens:
        plan, basis = lookup(green.key, green.day, green.sod)
        error = phase_error(green.sod, plan) if plan is not None else None
        green_scores.append(GreenScore(green=green, basis=basis, plan=plan, error_s=error))
    counts: dict[tuple[MovementKey, str], list[int]] = defaultdict(lambda: [0, 0])
    for observation in observations:
        plan, basis = lookup(observation.key, observation.day, observation.sod)
        state = predicted_state(observation.sod, plan) if plan is not None else None
        if state is None:
            basis = "none"
        entry = counts[(observation.key, basis)]
        entry[0] += 1
        entry[1] += int(state == observation.state)
    state_scores = [StateScore(key=key, basis=basis, n_obs=n, n_correct=ok) for (key, basis), (n, ok) in sorted(counts.items())]
    return green_scores, state_scores
