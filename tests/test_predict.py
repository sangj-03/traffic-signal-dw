"""신호 예측(predict) 검사: 모델 계산은 지어낸 고정 주기 신호로, 채점 저장은 일회용 DB로."""

from __future__ import annotations

import re
import sys
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from ingest.db import connect
from ingest.settings import PROJECT_ROOT
from predict import MODEL_VERSION
from predict.model import (
    FIRST_TEST_FROM,
    MODEL_NAMES,
    SATURDAY,
    SUNDAY_HOLIDAY,
    WEEKDAY,
    WEEKEND,
    GreenStart,
    Plan,
    StateObservation,
    Yellow,
    circular_phase,
    cycle_gaps,
    day_group,
    day_type,
    dow_lookup,
    fit_last_plans,
    fit_pooled_plans,
    fit_tod_plans,
    last_lookup,
    model_params,
    phase_error,
    predicted_state,
    score,
    tod_lookup,
    wrap_phase,
)

KST = ZoneInfo("Asia/Seoul")
KEY = (101, "nt", "St")

# 지어낸 신호: 08시대와 13시대의 계획이 다르다(주기는 같고 위상과 녹색 시간이 다름 — 실제 강남 자료에서 본 모양)
TRUE_PLANS = {8: (160.0, 37.5, 52.0, 3.0), 13: (160.0, 101.0, 40.0, 4.0)}


def _sod(moment: datetime) -> float:
    local = moment.astimezone(KST)
    return local.hour * 3600 + local.minute * 60 + local.second + local.microsecond / 1e6


def synthetic_session(start: datetime, minutes: float = 15, key=KEY, plans=TRUE_PLANS):
    """한 기록 구간의 녹색 시작 · 황색 · 관측(2초마다). 계획은 시작한 시(hour)의 것을 쓴다.

    관측 시각은 0.7초 어긋나게 둔다(색이 바뀌는 바로 그 순간을 피한다).
    """
    cycle, phase, green, yellow = plans[start.astimezone(KST).hour]
    day_start = start.astimezone(KST).replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(minutes=minutes)
    greens, yellows, observations = [], [], []
    k = int((_sod(start) - phase) // cycle) + 1
    while True:
        at = day_start + timedelta(seconds=phase + k * cycle)
        if at >= end:
            break
        complete = at + timedelta(seconds=green + yellow) < end
        greens.append(
            GreenStart(
                key=key,
                session_start=start,
                at=at.timestamp(),
                sod=_sod(at),
                day=at.astimezone(KST).date(),
                duration_s=green if complete else None,
                start_source="announced",
            )
        )
        if complete:
            yellow_at = at + timedelta(seconds=green)
            yellows.append((start, Yellow(key=key, sod=_sod(yellow_at), day=yellow_at.astimezone(KST).date(), duration_s=yellow)))
        k += 1
    moment = start + timedelta(seconds=0.7)
    while moment < end:
        position = (_sod(moment) - phase) % cycle
        state = "green" if position < green else "yellow" if position < green + yellow else "red"
        observations.append(StateObservation(key=key, sod=_sod(moment), day=moment.astimezone(KST).date(), state=state))
        moment += timedelta(seconds=2)
    return greens, yellows, observations


# ───────── 기본 계산 ─────────


def test_day_type_counts_weekends_and_holidays():
    assert day_type(date(2026, 12, 4)) == WEEKDAY  # 금요일
    assert day_type(date(2026, 12, 5)) == WEEKEND  # 토요일
    assert day_type(date(2026, 12, 6)) == WEEKEND  # 일요일
    assert day_type(date(2026, 12, 25), {date(2026, 12, 25)}) == WEEKEND


def test_day_group_splits_saturday_from_sunday_and_holidays():
    assert day_group(date(2026, 12, 4)) == WEEKDAY  # 금요일
    assert day_group(date(2026, 12, 5)) == SATURDAY
    assert day_group(date(2026, 12, 6)) == SUNDAY_HOLIDAY
    assert day_group(date(2026, 12, 25), {date(2026, 12, 25)}) == SUNDAY_HOLIDAY  # 금요일인 공휴일
    assert day_group(date(2027, 1, 2), {date(2027, 1, 2)}) == SUNDAY_HOLIDAY  # 토요일인 공휴일은 공휴일로


def test_circular_phase_averages_across_the_wrap():
    # 159초와 1초의 평균 위상은 80초가 아니라 0초 근처다
    phase, spread = circular_phase([159.0 + 160 * 10, 1.0 + 160 * 20], 160.0)
    assert min(phase, 160.0 - phase) < 0.01
    assert spread < 0.001
    phase, spread = circular_phase([0.0, 80.0], 160.0)  # 정반대 두 위상은 흩어짐이 1
    assert spread == pytest.approx(1.0)


def test_wrap_phase_never_returns_the_cycle_itself():
    assert wrap_phase(159.9996, 160.0, 3) == 0.0
    assert wrap_phase(-0.5, 160.0) == pytest.approx(159.5)


def test_phase_error_is_signed_and_wraps():
    plan = Plan(
        cycle_s=160.0,
        phase_s=10.0,
        green_s=40.0,
        yellow_s=3.0,
        n_greens=5,
        spread=0.0,
        source_day=date(2026, 12, 4),
        source_session_start=datetime(2026, 12, 4, tzinfo=UTC),
    )
    assert phase_error(10.0 + 160 * 300 + 2.0, plan) == pytest.approx(2.0)  # 2초 늦게 켜짐
    assert phase_error(10.0 + 160 * 300 - 1.5, plan) == pytest.approx(-1.5)  # 1.5초 일찍 켜짐
    assert phase_error(5.0, plan) == pytest.approx(-5.0)  # 자정 직후
    assert predicted_state(10.0 + 160 * 7 + 39.9, plan) == "green"
    assert predicted_state(10.0 + 160 * 7 + 41.0, plan) == "yellow"
    assert predicted_state(10.0 + 160 * 7 + 44.0, plan) == "red"


def test_cycle_gaps_stay_inside_a_session_and_drop_missed_greens():
    start = datetime(2026, 12, 3, 8, 0, tzinfo=KST)
    greens, _, _ = synthetic_session(start)
    other = datetime(2026, 12, 3, 8, 15, 30, tzinfo=KST)  # 앞 구간의 마지막 녹색과 160초 떨어진 녹색이 있다
    later, _, _ = synthetic_session(other, minutes=5)
    gaps = [gap for _, gap in cycle_gaps(greens + later)]
    assert gaps and all(gap == pytest.approx(160.0) for gap in gaps)  # 구간 사이 간격은 세지 않는다
    assert len(gaps) == (len(greens) - 1) + (len(later) - 1)
    skipped = [g for i, g in enumerate(greens) if i != 2]  # 녹색 하나를 놓치면 320초 간격 → 버림
    assert all(gap == pytest.approx(160.0) for _, gap in cycle_gaps(skipped))


# ───────── 모델 ─────────


def test_tod_plan_recovers_each_hour_and_predicts_the_next_day():
    day1_8 = synthetic_session(datetime(2026, 12, 3, 8, 0, 2, tzinfo=KST))
    day1_13 = synthetic_session(datetime(2026, 12, 3, 13, 0, 1, tzinfo=KST))
    greens = day1_8[0] + day1_13[0]
    yellows = [y for _, y in day1_8[1] + day1_13[1]]
    plans = fit_tod_plans(greens, yellows)
    for hour, (cycle, phase, green, yellow) in TRUE_PLANS.items():
        plan = plans[(KEY, WEEKDAY, hour)]
        assert plan.cycle_s == cycle and plan.phase_s == pytest.approx(phase, abs=1e-6)
        assert plan.green_s == pytest.approx(green) and plan.yellow_s == pytest.approx(yellow)
        assert plan.spread < 1e-9

    test_greens, _, observations = synthetic_session(datetime(2026, 12, 4, 13, 0, 3, tzinfo=KST))
    green_scores, state_scores = score(tod_lookup(plans), test_greens, observations)
    assert {item.basis for item in green_scores} == {"same_day_type"}
    assert max(abs(item.error_s) for item in green_scores) < 1e-6
    assert sum(s.n_correct for s in state_scores) == sum(s.n_obs for s in state_scores) == len(observations)


def test_last_plan_baseline_misses_when_the_hour_changes():
    day1_8 = synthetic_session(datetime(2026, 12, 3, 8, 0, 2, tzinfo=KST))
    test_greens, _, observations = synthetic_session(datetime(2026, 12, 3, 13, 0, 1, tzinfo=KST))
    yellows = [y for _, y in day1_8[1]]
    green_scores, _ = score(last_lookup(fit_last_plans(day1_8[0], yellows)), test_greens, observations)
    assert {item.basis for item in green_scores} == {"latest_session"}
    errors = [abs(item.error_s) for item in green_scores]
    # 08시대 위상(37.5초)으로 13시대(101초)를 맞히면 63.5초씩 빗나간다
    assert min(errors) == pytest.approx(63.5, abs=1e-6)

    # 시간대 계획표는 13시대를 본 적이 없으므로 맞히지 않는다(범위 밖)
    green_scores, state_scores = score(tod_lookup(fit_tod_plans(day1_8[0], yellows)), test_greens, observations)
    assert {item.basis for item in green_scores} == {"none"} and all(item.error_s is None for item in green_scores)
    assert {s.basis for s in state_scores} == {"none"} and sum(s.n_correct for s in state_scores) == 0


def test_tod_plan_uses_the_latest_day_and_the_other_day_type_as_fallback():
    def shifted(start: datetime, phase: float):
        return synthetic_session(start, plans={8: (160.0, phase, 52.0, 3.0)})

    old = shifted(datetime(2026, 12, 2, 8, 0, tzinfo=KST), 37.5)  # 수요일
    new = shifted(datetime(2026, 12, 3, 8, 0, tzinfo=KST), 47.5)  # 목요일: 계획이 바뀜(위상 +10초)
    plans = fit_tod_plans(old[0] + new[0], [y for _, y in old[1] + new[1]])
    assert plans[(KEY, WEEKDAY, 8)].phase_s == pytest.approx(47.5, abs=1e-6)
    assert plans[(KEY, WEEKDAY, 8)].source_day == date(2026, 12, 3)

    saturday, _, observations = shifted(datetime(2026, 12, 5, 8, 0, tzinfo=KST), 47.5)
    green_scores, _ = score(tod_lookup(plans), saturday, observations)
    assert {item.basis for item in green_scores} == {"other_day_type"}


def test_pooled_plan_averages_the_days_that_share_the_cycle():
    def day(start: datetime, cycle: float, phase: float, green: float):
        return synthetic_session(start, plans={8: (cycle, phase, green, 3.0)})

    days = [
        day(datetime(2026, 12, 1, 8, 0, tzinfo=KST), 150.0, 20.0, 40.0),  # 화요일: 주기가 다른 날(빠진다)
        day(datetime(2026, 12, 2, 8, 0, tzinfo=KST), 160.0, 158.0, 50.0),
        day(datetime(2026, 12, 3, 8, 0, tzinfo=KST), 160.0, 4.0, 54.0),  # 가장 최근 날. 위상이 0을 넘어 돈다
    ]
    greens = [g for d in days for g in d[0]]
    yellows = [y for d in days for _, y in d[1]]
    tod = fit_tod_plans(greens, yellows)[(KEY, WEEKDAY, 8)]
    pooled = fit_pooled_plans(greens, yellows)[(KEY, WEEKDAY, 8)]
    assert tod.phase_s == pytest.approx(4.0, abs=1e-6) and tod.green_s == pytest.approx(54.0)
    # 158초와 4초의 원 위 평균은 1초(81초가 아니다). 150초 주기인 날은 섞지 않는다.
    assert pooled.cycle_s == 160.0 and pooled.phase_s == pytest.approx(1.0, abs=1e-6)
    assert pooled.green_s == pytest.approx(52.0) and pooled.source_day == date(2026, 12, 3)
    assert pooled.n_greens == tod.n_greens + fit_tod_plans(days[1][0], [])[(KEY, WEEKDAY, 8)].n_greens


def test_pooled_plan_equals_tod_plan_with_one_day_or_a_new_cycle():
    one = synthetic_session(datetime(2026, 12, 3, 8, 0, tzinfo=KST))
    yellows = [y for _, y in one[1]]
    assert fit_pooled_plans(one[0], yellows) == fit_tod_plans(one[0], yellows)

    old = synthetic_session(datetime(2026, 12, 2, 8, 0, tzinfo=KST), plans={8: (150.0, 30.0, 45.0, 3.0)})
    greens, yellows = one[0] + old[0], [y for _, y in one[1] + old[1]]
    assert fit_pooled_plans(greens, yellows) == fit_tod_plans(greens, yellows)  # 주기가 바뀌었으면 가장 최근 날 하나


def test_dow_plan_keeps_saturday_and_sunday_apart_and_otherwise_predicts_like_tod_plan():
    def day_at(start: datetime, cycle: float, phase: float):
        return synthetic_session(start, plans={8: (cycle, phase, 50.0, 3.0)})

    saturday = day_at(datetime(2026, 12, 5, 8, 0, tzinfo=KST), 150.0, 30.0)
    sunday = day_at(datetime(2026, 12, 6, 8, 0, tzinfo=KST), 130.0, 70.0)  # 12/6처럼 일요일은 주기가 짧다
    greens = saturday[0] + sunday[0]
    yellows = [y for _, y in saturday[1] + sunday[1]]
    tod = fit_tod_plans(greens, yellows)
    dow = fit_tod_plans(greens, yellows, kind_of=day_group)
    assert tod[(KEY, WEEKEND, 8)].cycle_s == 130.0  # 주말 칸은 가장 최근 날(일요일) 하나
    assert dow[(KEY, SATURDAY, 8)].cycle_s == 150.0 and dow[(KEY, SUNDAY_HOLIDAY, 8)].cycle_s == 130.0

    next_saturday, _, observations = day_at(datetime(2026, 12, 12, 8, 0, tzinfo=KST), 150.0, 30.0)
    dow_scores, dow_states = score(dow_lookup(dow, tod), next_saturday, observations)
    assert {item.basis for item in dow_scores} == {"same_day_type"}
    assert max(abs(item.error_s) for item in dow_scores) < 1e-6
    assert sum(s.n_correct for s in dow_states) == len(observations)
    tod_scores, _ = score(tod_lookup(tod), next_saturday, observations)
    tod_errors = [abs(item.error_s) for item in tod_scores]
    assert sum(tod_errors) / len(tod_errors) > 10  # 일요일 계획(130초 주기)으로는 빗나간다(주기가 달라 가끔 우연히 맞는 녹색은 있다)

    # 같은 갈래를 본 적이 없으면(평일 08시) tod_plan과 똑같이 맞힌다. 다른 갈래에서 배운 칸이라 basis는 other_day_type
    monday, _, monday_obs = day_at(datetime(2026, 12, 7, 8, 0, tzinfo=KST), 150.0, 30.0)
    dow_scores, _ = score(dow_lookup(dow, tod), monday, monday_obs)
    tod_scores, _ = score(tod_lookup(tod), monday, monday_obs)
    assert {item.basis for item in dow_scores} == {"other_day_type"}
    assert [item.error_s for item in dow_scores] == [item.error_s for item in tod_scores]


def test_cycle_is_pooled_across_the_movements_of_an_intersection():
    """간격 하나하나는 몇 초씩 흔들린다. 동작 하나만 보면 159초로 잡힐 것도 교차로 단위로 모으면 160초다."""
    start = datetime(2026, 12, 3, 8, 0, tzinfo=KST)

    def run(key, first_sod, gaps):
        sods = [first_sod]
        for gap in gaps:
            sods.append(sods[-1] + gap)
        day0 = start.replace(hour=0, minute=0, second=0)
        return [
            GreenStart(key=key, session_start=start, at=(day0 + timedelta(seconds=x)).timestamp(), sod=x, day=start.date()) for x in sods
        ]

    a = run((7, "nt", "St"), 28837.5, [159.4, 159.4, 159.3])
    b = run((7, "et", "Lt"), 28900.0, [160.4, 160.6, 160.5, 160.2])
    alone = fit_tod_plans(a, [])
    assert alone[((7, "nt", "St"), WEEKDAY, 8)].cycle_s == 159.0
    pooled = fit_tod_plans(a + b, [])
    assert {plan.cycle_s for plan in pooled.values()} == {160.0}


def test_plan_needs_enough_greens():
    greens, yellows, _ = synthetic_session(datetime(2026, 12, 3, 8, 0, tzinfo=KST), minutes=4)  # 녹색 1~2번
    assert len(greens) < 3
    assert fit_tod_plans(greens, [y for _, y in yellows]) == {}


# ───────── 판 · 시각표 ─────────


def test_model_version_matches_dbt_var():
    text = (PROJECT_ROOT / "dbt/dbt_project.yml").read_text(encoding="utf-8")
    match = re.search(r'forecast_model_version:\s*"?([\w.-]+)"?', text)
    assert match and match.group(1) == MODEL_VERSION


def test_first_test_from_matches_dbt_var():
    import yaml

    config = yaml.safe_load((PROJECT_ROOT / "dbt/dbt_project.yml").read_text(encoding="utf-8"))
    assert set(FIRST_TEST_FROM) == {"dow_plan"}  # 다른 모델을 더하면 dbt 변수와 assert_every_session_is_scored도 함께
    assert datetime.fromisoformat(config["vars"]["forecast_dow_plan_first_test_from"]) == FIRST_TEST_FROM["dow_plan"]
    assert model_params("dow_plan")["first_test_from"] == FIRST_TEST_FROM["dow_plan"].isoformat()
    assert model_params("tod_plan")["day_types"] == [WEEKDAY, WEEKEND]


def _collect_times():
    sys.path.insert(0, str(PROJECT_ROOT / "airflow/dags"))
    try:
        import collect_times
    finally:
        sys.path.pop(0)
    return collect_times


def test_collect_times_cover_every_hour_and_stay_under_the_quota():
    ct = _collect_times()
    first_cycle = [date(2026, 12, d) for d in range(1, 13)]
    covered = {hour for day in first_cycle for hour in ct.hours_on(day)}
    assert covered == set(range(24))  # 12일이면 24시간이 한 번씩은
    for day in (date(2026, 12, 1) + timedelta(days=i) for i in range(62)):
        hours = ct.hours_on(day)
        assert len(hours) == 3 and 8 in hours  # 하루 세 번(900회), 08시는 매일
    # 날짜(일)가 12일 주기를 정한다: 31일 다음 날(1일)은 첫째 날로 돌아간다
    assert ct.cycle_day(date(2026, 12, 31)) == 7 and ct.cycle_day(date(2027, 1, 1)) == 1


def test_cron_expressions_say_the_same_as_hours_on():
    ct = _collect_times()
    crons = ct.cron_expressions()
    for day in (date(2026, 12, 1) + timedelta(days=i) for i in range(62)):
        hours = set()
        for cron in crons:
            minute, hour_field, dom_field, month, weekday = cron.split()
            assert (minute, month, weekday) == ("0", "*", "*")
            if dom_field == "*" or str(day.day) in dom_field.split(","):
                hours |= {int(h) for h in hour_field.split(",")}
        assert tuple(sorted(hours)) == ct.hours_on(day)


# ───────── 채점 저장(DB) ─────────

MARTS_DDL = """
CREATE SCHEMA marts;
CREATE TABLE marts.dim_signal_session (session_no integer, started_at timestamptz, ended_at timestamptz, origin text);
CREATE TABLE marts.fct_signal_interval (
    session_no integer, itst_id integer, direction_code text, movement_code text, signal_state text,
    start_at timestamptz, duration_s numeric, is_complete boolean, start_source text);
CREATE TABLE marts.fct_signal_fetch (fetch_id text, session_no integer);
CREATE TABLE marts.fct_signal_state_obs (
    fetch_id text, itst_id integer, direction_code text, movement_code text, transmitted_at timestamptz, signal_state text);
"""


@pytest.fixture
def forecast_db(test_database):
    """일회용 DB에 채점이 읽는 마트 표만 흉내 내어 만든다."""
    with connect(test_database) as conn:
        conn.execute("DROP SCHEMA IF EXISTS marts CASCADE")
        conn.execute("TRUNCATE ml.forecast_run, ml.signal_plan CASCADE")
        conn.execute(MARTS_DDL)
        yield conn
        conn.execute("DROP SCHEMA IF EXISTS marts CASCADE")
        conn.execute("TRUNCATE ml.forecast_run, ml.signal_plan CASCADE")


def _insert_session(conn, session_no: int, start: datetime, plans=TRUE_PLANS) -> None:
    greens, yellows, observations = synthetic_session(start, plans=plans)
    end = start + timedelta(minutes=15)
    conn.execute("INSERT INTO marts.dim_signal_session VALUES (%s, %s, %s, 'collector')", (session_no, start, end))
    for g in greens:
        conn.execute(
            "INSERT INTO marts.fct_signal_interval VALUES (%s, %s, %s, %s, 'green', %s, %s, %s, %s)",
            (session_no, *g.key, datetime.fromtimestamp(g.at, tz=UTC), g.duration_s, g.duration_s is not None, g.start_source),
        )
    for _, y in yellows:
        at = datetime.combine(y.day, datetime.min.time(), tzinfo=KST) + timedelta(seconds=y.sod)
        conn.execute(
            "INSERT INTO marts.fct_signal_interval VALUES (%s, %s, %s, %s, 'yellow', %s, %s, true, 'announced')",
            (session_no, *y.key, at, y.duration_s),
        )
    fetch_id = f"f{session_no}"
    conn.execute("INSERT INTO marts.fct_signal_fetch VALUES (%s, %s)", (fetch_id, session_no))
    for o in observations:
        at = datetime.combine(o.day, datetime.min.time(), tzinfo=KST) + timedelta(seconds=o.sod)
        conn.execute("INSERT INTO marts.fct_signal_state_obs VALUES (%s, %s, %s, %s, %s, %s)", (fetch_id, *o.key, at, o.state))


@pytest.mark.db
def test_scoring_uses_only_earlier_sessions_and_runs_once(forecast_db):
    from predict.store import run_scoring

    conn = forecast_db
    starts = [
        datetime(2026, 12, 3, 8, 0, 2, tzinfo=KST),
        datetime(2026, 12, 3, 13, 0, 1, tzinfo=KST),
        datetime(2026, 12, 4, 8, 0, 3, tzinfo=KST),
    ]
    for number, start in enumerate(starts, 1):
        _insert_session(conn, number, start)

    results, n_plans = run_scoring(conn)
    # 구간 3개 × 모델 수(dow_plan은 모델을 정하기 전에 시작한 구간이라 빠진다), 계획표 = 08시대 · 13시대
    n_runs = sum(1 for start in starts for name in MODEL_NAMES if start >= FIRST_TEST_FROM.get(name, start))
    assert n_runs == 3 * (len(MODEL_NAMES) - 1)
    assert len(results) == n_runs and n_plans == 2
    rows = conn.execute(
        """
        SELECT r.model_name, r.test_session_no, r.n_train_sessions, r.train_until < r.test_session_start,
               count(e.error_s), count(e.*), max(abs(e.error_s))
          FROM ml.forecast_run r LEFT JOIN ml.forecast_green_error e USING (run_id)
         GROUP BY r.run_id ORDER BY r.test_session_no, r.model_name
        """
    ).fetchall()
    by = {(name, no): rest for name, no, *rest in rows}
    assert by[("tod_plan", 1)][:1] == [0] and by[("tod_plan", 1)][2] == 0  # 첫 구간: 맞출 자료가 없다
    assert by[("tod_plan", 2)][2] == 0  # 13시대는 처음 → 범위 밖
    n_train, earlier, n_scored, n_greens, worst = by[("tod_plan", 3)]
    assert (n_train, earlier) == (2, True) and n_scored == n_greens > 0 and worst < 0.01  # 이튿날 08시는 다 맞힘
    assert by[("last_plan", 3)][4] > 50  # 직전 구간(13시대) 계획으로는 크게 빗나감
    assert by[("pooled_plan", 3)] == by[("tod_plan", 3)]  # 08시대를 본 날이 하루뿐이라 같다

    again, _ = run_scoring(conn)
    assert again == []  # 같은 판으로는 다시 채점하지 않는다
    assert conn.execute("SELECT count(*) FROM ml.forecast_run").fetchone()[0] == n_runs
    redo, _ = run_scoring(conn, rescore=True)
    assert len(redo) == n_runs and conn.execute("SELECT count(*) FROM ml.forecast_run").fetchone()[0] == n_runs


@pytest.mark.db
def test_dow_plan_is_scored_only_after_it_was_defined(forecast_db):
    from predict.store import run_scoring

    conn = forecast_db
    saturday = {8: (150.0, 30.0, 50.0, 3.0)}
    sunday = {8: (130.0, 70.0, 50.0, 3.0)}
    _insert_session(conn, 1, datetime(2026, 12, 5, 8, 0, 2, tzinfo=KST), plans=saturday)
    _insert_session(conn, 2, datetime(2026, 12, 6, 8, 0, 1, tzinfo=KST), plans=sunday)
    _insert_session(conn, 3, datetime(2026, 12, 12, 8, 0, 3, tzinfo=KST), plans=saturday)
    run_scoring(conn)
    rows = conn.execute(
        """
        SELECT r.model_name, r.test_session_no, r.params ->> 'fallback', count(e.error_s), max(abs(e.error_s))
          FROM ml.forecast_run r LEFT JOIN ml.forecast_green_error e USING (run_id)
         GROUP BY r.run_id ORDER BY r.test_session_no, r.model_name
        """
    ).fetchall()
    by = {(name, no): rest for name, no, *rest in rows}
    assert ("dow_plan", 1) not in by and ("dow_plan", 2) not in by  # 모델을 정하기 전(12/6 15시 전)에 시작한 구간
    fallback, n_scored, worst = by[("dow_plan", 3)]
    assert fallback == "tod_plan" and n_scored > 0 and worst < 0.01  # 지난 토요일의 계획으로 다 맞힌다
    assert by[("tod_plan", 3)][2] > 1  # 가장 최근 주말(일요일)의 계획으로는 빗나간다


@pytest.mark.db
def test_database_refuses_a_model_that_saw_the_future(forecast_db):
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation):
        forecast_db.execute(
            """
            INSERT INTO ml.forecast_run (model_name, model_version, code_sha, test_session_start, test_session_end,
                                         test_session_no, train_until, n_train_sessions, n_plan_entries, params)
            VALUES ('tod_plan', 'v-test', 'x', '2026-12-04 08:00+09', '2026-12-04 08:15+09', 1,
                    '2026-12-04 08:10+09', 1, 1, '{}')
            """
        )
