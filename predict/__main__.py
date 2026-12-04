"""명령줄: python -m predict {score,status}"""

from __future__ import annotations

import argparse

from ingest.db import connect
from ingest.settings import load_settings

from . import MODEL_VERSION
from .store import run_scoring

BASIS_KO = {"same_day_type": "같은 요일 종류", "other_day_type": "다른 요일 종류", "latest_session": "직전 구간", "none": "범위 밖"}


def cmd_score(args: argparse.Namespace) -> int:
    with connect(load_settings()) as conn:
        results, n_plans = run_scoring(conn, rescore=args.rescore)
    if not results:
        print(f"새로 채점할 기록 구간 없음(판 {MODEL_VERSION})")
    for item in results:
        error = "예측 없음" if item.median_abs_error_s is None else f"녹색 시작 오차 중앙값 {item.median_abs_error_s:.1f}초"
        print(
            f"{item.model_name:9s} 구간 {item.session.session_no:3d} ({item.session.start:%m-%d %H:%M}): "
            f"녹색 {item.n_greens}번 중 {item.n_scored}번 예측 · {error}"
        )
    print(f"계획표: 시간대 계획 {n_plans}개(판 {MODEL_VERSION})")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    with connect(load_settings()) as conn:
        rows = conn.execute(
            """
            SELECT r.model_name, count(DISTINCT r.run_id), count(e.*), count(e.error_s),
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(e.error_s)),
                   percentile_cont(0.9) WITHIN GROUP (ORDER BY abs(e.error_s)),
                   max(r.scored_at)
              FROM ml.forecast_run AS r
              LEFT JOIN ml.forecast_green_error AS e USING (run_id)
             WHERE r.model_version = %s
             GROUP BY r.model_name ORDER BY r.model_name
            """,
            (MODEL_VERSION,),
        ).fetchall()
    if not rows:
        print(f"채점한 것 없음(판 {MODEL_VERSION}). python -m predict score")
    for name, runs, greens, scored, median, p90, last in rows:
        tail = "" if median is None else f" · 오차 중앙값 {median:.1f}초 · 열에 아홉은 {p90:.1f}초 안"
        print(f"{name:9s} 채점 {runs}회 · 녹색 {greens}번 중 {scored}번 예측{tail} · 마지막 채점 {last:%m-%d %H:%M}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m predict", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    score = sub.add_parser("score", help="아직 채점하지 않은 기록 구간을 채점하고 계획표를 다시 만든다")
    score.add_argument("--rescore", action="store_true", help="이 판으로 모든 기록 구간을 다시 채점")
    score.set_defaults(func=cmd_score)
    sub.add_parser("status", help="채점 현황").set_defaults(func=cmd_status)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
