"""README의 숫자 칸(<!-- stats:start --> ~ <!-- stats:end -->)을 창고와 코드에서 다시 세어 채운다.

    make readme-stats            README.md의 그 칸을 고친다
    make readme-stats CHECK=1    고치지 않고, 지금 README와 다르면 실패한다

손으로 적은 숫자는 수집이 하루 세 번 돌 때마다 낡는다. 그래서 숫자는 여기서만 만든다.
읽는 곳: 창고(ops · marts), dbt 매니페스트(dbt/target/manifest.json — dbt를 한 번 돌린 뒤), 검사 파일(pytest 수집).
기준 시각은 지금이 아니라 마지막으로 적재한 시각이다. 그래야 자료가 그대로면 몇 번을 돌려도 README가 바뀌지 않는다.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from zoneinfo import ZoneInfo

from ingest.db import connect
from ingest.settings import PROJECT_ROOT, load_settings

README = PROJECT_ROOT / "README.md"
MANIFEST = PROJECT_ROOT / "dbt" / "target" / "manifest.json"
START, END = "<!-- stats:start -->", "<!-- stats:end -->"
KST = ZoneInfo("Asia/Seoul")

COUNTS = {
    "files": "select count(*), coalesce(sum(n_rows), 0) from ops.load_file",
    "loaded_at": "select max(loaded_at) from ops.load_file",
    "eval_runs": "select count(*) from marts.fct_eval_run",
    "diag_runs": "select count(distinct eval_run_id) from marts.fct_gangnam_signal_halts",
    "waits": "select count(*) from marts.fct_vehicle_wait",
    "rounds": "select count(*) from marts.fct_train_round",
    "fetches": "select count(*) from marts.fct_signal_fetch",
    "observations": "select count(*) from marts.fct_signal_state_obs",
    "sessions": """
        select count(*) filter (where origin = 'collector'), count(*),
               min(started_at at time zone 'Asia/Seoul')::date, max(started_at at time zone 'Asia/Seoul')::date
        from marts.dim_signal_session
    """,
    # 시간대 계획표가 예측한 녹색 시작에서, 직전 계획 그대로(비교 기준)와 같은 녹색끼리 견준다(대시보드의 "지금까지의 결과"와 같다)
    "forecast": """
        with tod as (
            select session_no, session_date, itst_id, direction_code, movement_code, green_start_at, abs_error_s
            from marts.fct_forecast_green where model_name = 'tod_plan' and is_predicted
        ),
        last as (
            select session_no, itst_id, direction_code, movement_code, green_start_at, abs_error_s
            from marts.fct_forecast_green where model_name = 'last_plan' and is_predicted
        )
        select count(*), count(distinct tod.session_no), count(distinct tod.session_date),
               percentile_cont(0.5) within group (order by tod.abs_error_s),
               percentile_cont(0.5) within group (order by last.abs_error_s),
               avg((tod.abs_error_s <= 2)::int)
        from tod inner join last using (session_no, itst_id, direction_code, movement_code, green_start_at)
    """,
    # 같은 견주기를 평일과 주말 · 공휴일로 나눠서(12/6: 평일은 맞고 주말은 빗나가, 둘을 합친 중앙값 하나로는 어느 쪽도 안 보인다)
    "forecast_split": """
        with tod as (
            select session_no, itst_id, direction_code, movement_code, green_start_at, day_type, abs_error_s
            from marts.fct_forecast_green where model_name = 'tod_plan' and is_predicted
        ),
        last as (
            select session_no, itst_id, direction_code, movement_code, green_start_at, abs_error_s
            from marts.fct_forecast_green where model_name = 'last_plan' and is_predicted
        )
        select count(*) filter (where tod.day_type = 'weekday'),
               percentile_cont(0.5) within group (order by tod.abs_error_s) filter (where tod.day_type = 'weekday'),
               percentile_cont(0.5) within group (order by last.abs_error_s) filter (where tod.day_type = 'weekday'),
               count(*) filter (where tod.day_type = 'weekend'),
               percentile_cont(0.5) within group (order by tod.abs_error_s) filter (where tod.day_type = 'weekend'),
               percentile_cont(0.5) within group (order by last.abs_error_s) filter (where tod.day_type = 'weekend')
        from tod inner join last using (session_no, itst_id, direction_code, movement_code, green_start_at)
    """,
    # 오차 중앙값이 5초를 넘은 교차로가 있었던 채점(시간대 계획표)
    "forecast_off": """
        select coalesce(max(n_itst_off), 0), coalesce(max(n_itst_predicted), 0)
        from marts.mart_forecast_session where model_name = 'tod_plan' and n_greens_predicted > 0
    """,
}


def _count_pytest(python: str, folder: str) -> int:
    """pytest가 모으는 검사 수(매개변수로 늘어난 것까지)."""
    out = subprocess.run(
        [str(PROJECT_ROOT / python), "-m", "pytest", "--collect-only", "-q", folder],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    found = re.search(r"(\d+) tests? collected", out)
    return int(found.group(1)) if found else sum(1 for line in out.splitlines() if "::" in line)


def _dbt_counts() -> dict[str, int]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    nodes = [n for n in manifest["nodes"].values() if n.get("package_name") == manifest["metadata"].get("project_name", "signal_dw")]
    kinds = Counter(n["resource_type"] for n in nodes)
    materialized = Counter(n["config"]["materialized"] for n in nodes if n["resource_type"] == "model")
    return {
        "models": kinds["model"],
        "views": materialized["view"],
        "tables": materialized["table"],
        "incremental": materialized["incremental"],
        "snapshots": kinds["snapshot"],
        "seeds": kinds["seed"],
        "data_tests": kinds["test"],
        "unit_tests": len(manifest.get("unit_tests", {})),
        "exposures": len(manifest.get("exposures", {})),
    }


def gather() -> dict:
    with connect(load_settings()) as conn:
        found = {name: conn.execute(sql).fetchone() for name, sql in COUNTS.items()}
    return {
        "db": found,
        "dbt": _dbt_counts(),
        "pytest_ingest": _count_pytest(".venv/bin/python", "tests"),
        "pytest_dashboard": _count_pytest(".venv-dash/bin/python", "dashboard/tests"),
    }


def render(stats: dict) -> str:
    db, dbt = stats["db"], stats["dbt"]
    n_files, n_rows = db["files"]
    loaded_at = db["loaded_at"][0].astimezone(KST).strftime("%Y-%m-%d %H:%M")
    n_collected, n_sessions, first_day, last_day = db["sessions"]
    n_paired, n_fc_sessions, n_fc_days, tod_median, last_median, within = db["forecast"]
    worst_off, n_itst = db["forecast_off"]
    n_weekday, tod_weekday, last_weekday, n_weekend, tod_weekend, last_weekend = db["forecast_split"]
    eval_runs, diag_runs = db["eval_runs"][0], db["diag_runs"][0]
    if n_paired:
        forecast = (
            f"시간대 계획표가 예측한 녹색 시작 {n_paired:,}번(기록 구간 {n_fc_sessions}개 · {n_fc_days}일): "
            f"오차 중앙값 {tod_median:.2f}초 · 2초 안 {100 * within:.0f}% (같은 녹색에서 직전 계획 그대로는 {last_median:.2f}초). "
        )
        parts = [
            f"{label} {n:,}번은 {tod:.2f}초(직전 계획 {last:.2f}초)"
            for label, n, tod, last in (
                ("평일", n_weekday, tod_weekday, last_weekday),
                ("주말 · 공휴일", n_weekend, tod_weekend, last_weekend),
            )
            if n
        ]
        if len(parts) > 1:
            forecast += "나눠 보면 " + ", ".join(parts) + ". "
        forecast += (
            f"채점마다 교차로 {n_itst}곳 중 최대 {worst_off}곳이 5초 넘게 빗나갔고(계획이 바뀌었거나 다른 요일의 계획으로 예측한 곳), "
            f"신뢰구간은 예측한 날이 5일 쌓이면 낸다"
        )
    else:
        forecast = "아직 시간대 계획표가 예측한 기록 구간이 없다(같은 시간대를 두 번째로 받으면 예측한다)"
    rows = [
        ("기준", f"{loaded_at}(마지막 적재) · `make readme-stats`가 창고와 코드에서 다시 세어 적은 칸"),
        ("적재", f"파일 {n_files:,}개 · {n_rows:,}줄. 다시 돌리면 모두 건너뜀"),
        (
            "담긴 것",
            f"평가 실행 {eval_runs - diag_runs:,}회 · 진단 실행 {diag_runs:,}회 · 차량별 대기시간 {db['waits'][0]:,}건 · "
            f"학습 {db['rounds'][0]:,}라운드 · 실시간 신호 호출 {db['fetches'][0]:,}회(상태 관측 {db['observations'][0]:,}건)",
        ),
        (
            "수집",
            f"강남 교차로 16곳, 하루 3번 × 15분 × 3초 간격. 기록 구간 {n_sessions}개"
            f"(수집기 {n_collected} · 그 전 녹화 {n_sessions - n_collected}), {first_day:%Y-%m-%d} ~ {last_day:%Y-%m-%d}",
        ),
        (
            "변환",
            f"dbt 모델 {dbt['models']}개(뷰 {dbt['views']} · 표 {dbt['tables']} · 증분 {dbt['incremental']}) · "
            f"스냅숏 {dbt['snapshots']} · 참조 표 {dbt['seeds']} · 대시보드 노출(exposure) {dbt['exposures']}",
        ),
        ("예측", forecast),
        (
            "검사",
            f"dbt 데이터 검사 {dbt['data_tests']}개 · dbt 단위 검사 {dbt['unit_tests']}개 · "
            f"파이썬 검사 {stats['pytest_ingest'] + stats['pytest_dashboard']}개(적재 · 수집 · 예측 · 운영 {stats['pytest_ingest']}, "
            f"대시보드 {stats['pytest_dashboard']})",
        ),
    ]
    table = "\n".join(["| | |", "|---|---|", *(f"| {name} | {text} |" for name, text in rows)])
    return f"{START}\n{table}\n{END}"


def replace_block(text: str, block: str) -> str:
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    if not pattern.search(text):
        raise SystemExit(f"README에 {START} … {END} 칸이 없다")
    return pattern.sub(lambda _: block, text, count=1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="고치지 않고, 다르면 1로 끝난다")
    args = parser.parse_args(argv)
    current = README.read_text(encoding="utf-8")
    updated = replace_block(current, render(gather()))
    if updated == current:
        print("README 숫자 칸: 그대로")
        return 0
    if args.check:
        print("README 숫자 칸이 창고와 다르다: make readme-stats", file=sys.stderr)
        return 1
    README.write_text(updated, encoding="utf-8")
    print("README 숫자 칸을 고쳤다")
    return 0


if __name__ == "__main__":
    sys.exit(main())
