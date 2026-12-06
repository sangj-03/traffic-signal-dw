"""마트에서 신호 자료를 읽고, 채점 결과와 계획표를 ml 스키마에 쓴다.

채점은 기록 구간마다 한 번이다(모델 · 판 · 기록 구간의 시작 시각이 같으면 다시 하지 않는다).
그 구간을 채점할 때는 그 구간이 시작되기 **전에 끝난** 기록 구간만 보고 모델을 맞춘다. 그래서 언제 다시 돌려도
"그때 예측했다면"의 결과와 같고, 나중 자료가 섞이지 않는다(ml.forecast_run의 CHECK가 한 번 더 막는다).
기록 구간은 번호가 아니라 시작 시각으로 가린다. 번호는 전체 호출을 시간순으로 세어 붙이는 값이라 바뀔 수 있다.
나중에 더한 모델(dow_plan)은 그 모델을 정한 뒤에 시작한 구간만 채점한다(model.FIRST_TEST_FROM).
"""

from __future__ import annotations

import hashlib
import json
import statistics
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import psycopg

from . import MODEL_VERSION
from .model import (
    FIRST_TEST_FROM,
    MODEL_NAMES,
    GreenStart,
    StateObservation,
    Yellow,
    day_group,
    dow_lookup,
    fit_last_plans,
    fit_pooled_plans,
    fit_tod_plans,
    last_lookup,
    model_params,
    score,
    tod_lookup,
    wrap_phase,
)

CODE_SHA = hashlib.sha256((Path(__file__).parent / "model.py").read_bytes()).hexdigest()[:12]

_LOCAL = "at time zone 'Asia/Seoul'"


@dataclass(frozen=True)
class Session:
    session_no: int
    start: datetime
    end: datetime
    origin: str


@dataclass(frozen=True)
class RunResult:
    model_name: str
    session: Session
    n_greens: int
    n_scored: int
    median_abs_error_s: float | None


# ───────── 읽기 ─────────


def load_sessions(conn: psycopg.Connection) -> list[Session]:
    rows = conn.execute("SELECT session_no, started_at, ended_at, origin FROM marts.dim_signal_session ORDER BY started_at").fetchall()
    return [Session(int(no), start, end, origin) for no, start, end, origin in rows]


def load_greens(conn: psycopg.Connection) -> list[GreenStart]:
    rows = conn.execute(
        f"""
        SELECT s.started_at, i.itst_id, i.direction_code, i.movement_code,
               extract(epoch FROM i.start_at)::float8,
               extract(epoch FROM (i.start_at {_LOCAL})::time)::float8,
               (i.start_at {_LOCAL})::date,
               CASE WHEN i.is_complete THEN i.duration_s::float8 END,
               i.start_source
          FROM marts.fct_signal_interval AS i
          JOIN marts.dim_signal_session AS s USING (session_no)
         WHERE i.signal_state = 'green' AND i.movement_code IN ('St', 'Lt') AND i.start_at IS NOT NULL
        """
    ).fetchall()
    return [
        GreenStart(
            key=(int(itst), direction, movement),
            session_start=session_start,
            at=at,
            sod=sod,
            day=day,
            duration_s=duration,
            start_source=source,
        )
        for session_start, itst, direction, movement, at, sod, day, duration, source in rows
    ]


def load_yellows(conn: psycopg.Connection) -> list[tuple[datetime, Yellow]]:
    rows = conn.execute(
        f"""
        SELECT s.started_at, i.itst_id, i.direction_code, i.movement_code,
               extract(epoch FROM (i.start_at {_LOCAL})::time)::float8,
               (i.start_at {_LOCAL})::date,
               i.duration_s::float8
          FROM marts.fct_signal_interval AS i
          JOIN marts.dim_signal_session AS s USING (session_no)
         WHERE i.signal_state = 'yellow' AND i.movement_code IN ('St', 'Lt') AND i.is_complete
        """
    ).fetchall()
    return [
        (session_start, Yellow(key=(int(itst), direction, movement), sod=sod, day=day, duration_s=duration))
        for session_start, itst, direction, movement, sod, day, duration in rows
    ]


def load_observations(conn: psycopg.Connection, session_no: int) -> list[StateObservation]:
    rows = conn.execute(
        f"""
        SELECT o.itst_id, o.direction_code, o.movement_code,
               extract(epoch FROM (o.transmitted_at {_LOCAL})::time)::float8,
               (o.transmitted_at {_LOCAL})::date,
               o.signal_state
          FROM marts.fct_signal_state_obs AS o
          JOIN marts.fct_signal_fetch AS f USING (fetch_id)
         WHERE f.session_no = %s AND o.movement_code IN ('St', 'Lt') AND o.signal_state IN ('green', 'yellow', 'red')
        """,
        (session_no,),
    ).fetchall()
    return [
        StateObservation(key=(int(itst), direction, movement), sod=sod, day=day, state=state)
        for itst, direction, movement, sod, day, state in rows
    ]


def load_holidays(conn: psycopg.Connection) -> frozenset[date]:
    """dbt 참조 표(reference.public_holidays). 아직 없으면(dbt build 전) 공휴일 없이 센다."""
    exists = conn.execute("SELECT to_regclass('reference.public_holidays') IS NOT NULL").fetchone()[0]
    if not exists:
        return frozenset()
    return frozenset(row[0] for row in conn.execute("SELECT holiday_date FROM reference.public_holidays"))


def scored_runs(conn: psycopg.Connection, version: str = MODEL_VERSION) -> set[tuple[str, datetime]]:
    rows = conn.execute("SELECT model_name, test_session_start FROM ml.forecast_run WHERE model_version = %s", (version,)).fetchall()
    return {(name, start) for name, start in rows}


# ───────── 쓰기 ─────────


def _save_run(
    conn: psycopg.Connection, model_name: str, test: Session, train: list[Session], n_plans: int, green_scores, state_scores
) -> int:
    train_until = max((s.end for s in train), default=None)
    with conn.transaction():
        conn.execute(
            "DELETE FROM ml.forecast_run WHERE model_name = %s AND model_version = %s AND test_session_start = %s",
            (model_name, MODEL_VERSION, test.start),
        )
        run_id = conn.execute(
            """
            INSERT INTO ml.forecast_run (model_name, model_version, code_sha, test_session_start, test_session_end,
                                         test_session_no, train_until, n_train_sessions, n_plan_entries, params)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING run_id
            """,
            (
                model_name,
                MODEL_VERSION,
                CODE_SHA,
                test.start,
                test.end,
                test.session_no,
                train_until,
                len(train),
                n_plans,
                json.dumps(model_params(model_name)),
            ),
        ).fetchone()[0]
        with conn.cursor().copy(
            "COPY ml.forecast_green_error (run_id, itst_id, direction_code, movement_code, green_start_at, start_source,"
            " basis, plan_cycle_s, plan_phase_s, plan_source_date, error_s) FROM STDIN"
        ) as copy:
            for item in green_scores:
                green, plan = item.green, item.plan
                copy.write_row(
                    (
                        run_id,
                        green.key[0],
                        green.key[1],
                        green.key[2],
                        datetime.fromtimestamp(green.at, tz=UTC),
                        green.start_source,
                        item.basis,
                        None if plan is None else plan.cycle_s,
                        None if plan is None else wrap_phase(plan.phase_s, plan.cycle_s, 3),
                        None if plan is None else plan.source_day,
                        None if item.error_s is None else round(item.error_s, 3),
                    )
                )
        with conn.cursor().copy(
            "COPY ml.forecast_state_score (run_id, itst_id, direction_code, movement_code, basis, n_obs, n_correct) FROM STDIN"
        ) as copy:
            for item in state_scores:
                copy.write_row((run_id, item.key[0], item.key[1], item.key[2], item.basis, item.n_obs, item.n_correct))
    return run_id


def save_plan_table(conn: psycopg.Connection, plans, train_until: datetime | None) -> int:
    """지금까지의 자료로 맞춘 시간대 계획표(예측에 쓰는 표)를 판마다 하나만 남긴다."""
    with conn.transaction():
        conn.execute("DELETE FROM ml.signal_plan WHERE model_version = %s", (MODEL_VERSION,))
        if train_until is None or not plans:
            return 0
        with conn.cursor().copy(
            "COPY ml.signal_plan (model_version, train_until, day_type, hour, itst_id, direction_code, movement_code,"
            " cycle_s, phase_s, green_s, yellow_s, n_greens, spread, source_date, source_session_start) FROM STDIN"
        ) as copy:
            for (key, kind, hour), plan in sorted(plans.items()):
                copy.write_row(
                    (
                        MODEL_VERSION,
                        train_until,
                        kind,
                        hour,
                        key[0],
                        key[1],
                        key[2],
                        plan.cycle_s,
                        wrap_phase(plan.phase_s, plan.cycle_s, 3),
                        None if plan.green_s is None else round(plan.green_s, 2),
                        round(plan.yellow_s, 2),
                        plan.n_greens,
                        round(plan.spread, 5),
                        plan.source_day,
                        plan.source_session_start,
                    )
                )
    return len(plans)


# ───────── 채점 ─────────


def run_scoring(
    conn: psycopg.Connection, rescore: bool = False, first_test_from: Mapping[str, datetime] = FIRST_TEST_FROM
) -> tuple[list[RunResult], int]:
    """아직 채점하지 않은 기록 구간을 채점하고(rescore면 전부 다시), 계획표를 지금까지의 자료로 다시 만든다.

    first_test_from에 있는 모델은 그 시각 뒤에 시작한 구간만 채점한다.
    """
    sessions = load_sessions(conn)
    greens = load_greens(conn)
    yellows = load_yellows(conn)
    holidays = load_holidays(conn)
    done = set() if rescore else scored_runs(conn)

    results: list[RunResult] = []
    for test in sessions:
        todo = [name for name in MODEL_NAMES if (name, test.start) not in done and test.start >= first_test_from.get(name, test.start)]
        if not todo:
            continue
        train = [s for s in sessions if s.end < test.start]
        train_starts = {s.start for s in train}
        train_greens = [g for g in greens if g.session_start in train_starts]
        train_yellows = [y for start, y in yellows if start in train_starts]
        test_greens = [g for g in greens if g.session_start == test.start]
        observations = load_observations(conn, test.session_no)
        for name in todo:
            if name == "tod_plan":
                plans = fit_tod_plans(train_greens, train_yellows, holidays)
                lookup = tod_lookup(plans, holidays)
            elif name == "pooled_plan":
                plans = fit_pooled_plans(train_greens, train_yellows, holidays)
                lookup = tod_lookup(plans, holidays)
            elif name == "dow_plan":
                plans = fit_tod_plans(train_greens, train_yellows, holidays, kind_of=day_group)
                lookup = dow_lookup(plans, fit_tod_plans(train_greens, train_yellows, holidays), holidays)
            else:
                plans = fit_last_plans(train_greens, train_yellows)
                lookup = last_lookup(plans)
            green_scores, state_scores = score(lookup, test_greens, observations)
            _save_run(conn, name, test, train, len(plans), green_scores, state_scores)
            errors = [abs(item.error_s) for item in green_scores if item.error_s is not None]
            results.append(
                RunResult(
                    model_name=name,
                    session=test,
                    n_greens=len(green_scores),
                    n_scored=len(errors),
                    median_abs_error_s=statistics.median(errors) if errors else None,
                )
            )

    all_yellows = [y for _, y in yellows]
    n_plans = save_plan_table(conn, fit_tod_plans(greens, all_yellows, holidays), max((s.end for s in sessions), default=None))
    return results, n_plans
