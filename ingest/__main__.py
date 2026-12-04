"""명령줄: python -m ingest {init-env,create-db,drop-demo-db,migrate,roles,load,status,collect,alert,alert-dbt}"""

from __future__ import annotations

import argparse
import sys

from .audit import missing_files
from .db import connect
from .load import run_load
from .migrate import migrate
from .settings import load_collect_settings, load_role_settings, load_settings
from .sources import SOURCE_KINDS


def cmd_migrate(args: argparse.Namespace) -> int:
    with connect(load_settings()) as conn:
        done = migrate(conn)
    print("적용:", ", ".join(done) if done else "새로 적용할 것 없음")
    return 0


def cmd_init_env(args: argparse.Namespace) -> int:
    from .envfile import fill_missing_secrets

    created = fill_missing_secrets()
    print("만든 값:", ", ".join(created) if created else "없음(모두 있음)")
    return 0


def cmd_create_db(args: argparse.Namespace) -> int:
    from .admin import ensure_database

    print(ensure_database(load_settings().conn_kwargs()))
    return 0


def cmd_drop_demo_db(args: argparse.Namespace) -> int:
    from .admin import drop_demo_database

    try:
        print(drop_demo_database(load_settings().conn_kwargs()))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def cmd_roles(args: argparse.Namespace) -> int:
    from .admin import close_warehouse_to_others, ensure_reader, ensure_roles

    roles = load_role_settings()
    with connect(load_settings()) as conn:
        if args.reader_only:
            done = close_warehouse_to_others(conn, roles) + ensure_reader(conn, roles)
        else:
            done = ensure_roles(conn, roles)
    for line in done:
        print(line)
    return 0


def cmd_load(args: argparse.Namespace) -> int:
    settings = load_settings()
    only = set(args.only) if args.only else None
    with connect(settings) as conn:
        result = run_load(conn, settings.roots, only)
    print(
        f"적재 {result.batch_id}번: 파일 {result.seen}개 중 "
        f"넣음 {result.loaded} · 건너뜀 {result.skipped} · 실패 {result.failed}, {result.rows:,}줄"
    )
    for kind, entry in result.by_kind.items():
        print(f"  {kind:26s} 넣음 {entry['loaded']:4d}  건너뜀 {entry['skipped']:4d}  실패 {entry['failed']:3d}  {entry['rows']:>10,}줄")
    for error in result.errors:
        print("  실패:", error, file=sys.stderr)
    return 1 if result.failed else 0


def cmd_status(args: argparse.Namespace) -> int:
    settings = load_settings()
    with connect(settings) as conn:
        rows = conn.execute(
            """
            SELECT source_kind, count(*), sum(n_rows), sum(size_bytes), max(loaded_at)
              FROM ops.load_file GROUP BY source_kind ORDER BY source_kind
            """
        ).fetchall()
        last_batch = conn.execute(
            """
            SELECT batch_id, status, started_at, files_loaded, files_skipped, files_failed
              FROM ops.load_batch ORDER BY batch_id DESC LIMIT 1
            """
        ).fetchone()
        missing = missing_files(conn, settings.roots)
    for kind, n_files, n_rows, size, last in rows:
        print(f"{kind:26s} 파일 {n_files:4d}  {int(n_rows or 0):>10,}줄  {int(size) / 1e6:8.1f} MB  마지막 {last:%Y-%m-%d %H:%M}")
    if last_batch:
        batch_id, status, started, loaded, skipped, failed = last_batch
        print(f"마지막 적재 {batch_id}번({started:%Y-%m-%d %H:%M}): {status} · 넣음 {loaded} · 건너뜀 {skipped} · 실패 {failed}")
    if missing:
        print(f"원본 폴더에 더는 없는 파일 {len(missing)}개(raw에는 남아 있음):")
        for kind, rel_path in missing[:10]:
            print(f"  {kind} {rel_path}")
    return 0


STOP_REASONS = {
    "duration": "정해진 시간을 채움",
    "max_calls": "이번 수집의 호출 수를 채움",
    "quota": "하루 호출 수에 닿음",
    "rate_limited": "API가 한도 초과로 답함(429)",
    "errors": "오류가 연달아 남",
}


def cmd_collect(args: argparse.Namespace) -> int:
    from .collect import DailyQuota, collect_window, make_fetcher, read_key

    settings = load_collect_settings()
    out_root = settings.lake_root / "tdata_signal"
    quota = DailyQuota(out_root / "_quota", max_calls=settings.max_calls_per_day)
    fetch = make_fetcher(read_key(settings.key_file))
    result = collect_window(
        fetch=fetch,
        out_root=out_root,
        quota=quota,
        duration_s=args.minutes * 60,
        interval_s=args.interval,
        max_calls=args.max_calls,
    )
    for recovered in result.recovered:
        print(f"앞선 수집이 남긴 파일을 마무리함: {recovered.relative_to(settings.lake_root)}")
    saved_to = result.path.relative_to(settings.lake_root) if result.path else "없음(한 줄도 못 받음)"
    print(f"수집 끝({STOP_REASONS[result.stop_reason]}): 호출 {result.calls} · 받음 {result.saved} · 오류 {result.errors} → {saved_to}")
    remaining = "모름" if result.last_remaining is None else result.last_remaining
    print(f"오늘 쓴 호출 {result.calls_today}/{settings.max_calls_per_day} (API가 알려 준 남은 횟수: {remaining})")
    for message in result.messages:
        print("  오류:", message, file=sys.stderr)
    if result.saved == 0:
        return 1
    # 받기로 한 것의 80%를 못 채우면 실패로 알린다(받은 것은 남아 있다)
    planned = args.max_calls if args.max_calls is not None else int(args.minutes * 60 / args.interval)
    return 0 if result.saved >= 0.8 * planned else 1


def cmd_alert(args: argparse.Namespace) -> int:
    """알림 한 건을 남긴다. 알림을 남기다 실패해도 0으로 끝난다(부른 작업의 성패를 바꾸지 않는다)."""
    from .alerts import Alert, record

    try:
        alert = Alert(
            kind=args.kind,
            severity=args.severity,
            source=args.source,
            message=args.message,
            run_id=args.run_id or None,
            fingerprint=args.fingerprint or None,
        )
        with connect(load_settings()) as conn:
            alert_id = record(conn, alert)
        print(f"알림 {alert_id}번: [{alert.severity}] {alert.source} — {alert.clean_message()}")
    except Exception as error:  # noqa: BLE001
        print(f"알림을 남기지 못함: {type(error).__name__}", file=sys.stderr)
    return 0


def cmd_alert_dbt(args: argparse.Namespace) -> int:
    """dbt 결과 파일(run_results.json · sources.json)을 읽어 경고 · 실패를 알림으로 남긴다."""
    from pathlib import Path

    from .alerts import alerts_from_run_results, alerts_from_sources, load_json, record

    try:
        found = []
        if args.results and (results := load_json(Path(args.results))) is not None:
            found += alerts_from_run_results(results, args.source, args.run_id or None)
        if args.sources and (sources := load_json(Path(args.sources))) is not None:
            found += alerts_from_sources(sources, args.source, args.run_id or None)
        if not found:
            print("dbt 경고 · 실패 없음")
            return 0
        with connect(load_settings()) as conn:
            for alert in found:
                alert_id = record(conn, alert)
                print(f"알림 {alert_id}번: [{alert.severity}] {alert.clean_message()}")
    except Exception as error:  # noqa: BLE001
        print(f"알림을 남기지 못함: {type(error).__name__}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ingest", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="표 정의 적용").set_defaults(func=cmd_migrate)
    load = sub.add_parser("load", help="새 파일·바뀐 파일 적재")
    load.add_argument("--only", nargs="+", choices=SOURCE_KINDS, help="이 종류만")
    load.set_defaults(func=cmd_load)
    sub.add_parser("init-env", help=".env에 비어 있는 비밀 값을 만들어 채움(값은 찍지 않음)").set_defaults(func=cmd_init_env)
    roles = sub.add_parser("roles", help="DB 계정과 권한 맞추기(읽기 전용 계정, Airflow 메타데이터 DB)")
    roles.add_argument("--reader-only", action="store_true", help="읽기 전용 계정만(Airflow 계정 · DB는 건드리지 않는다)")
    roles.set_defaults(func=cmd_roles)
    sub.add_parser("create-db", help="POSTGRES_DB가 서버에 없으면 만들기(예시 자료용 DB)").set_defaults(func=cmd_create_db)
    sub.add_parser("drop-demo-db", help="예시 자료용 DB 지우기(이름이 _demo로 끝나는 DB만)").set_defaults(func=cmd_drop_demo_db)
    sub.add_parser("status", help="종류별 적재 현황").set_defaults(func=cmd_status)
    collect = sub.add_parser("collect", help="실시간 신호를 한 창(window)만큼 받아 lake에 남김")
    collect.add_argument("--minutes", type=float, default=15, help="받는 시간(분)")
    collect.add_argument("--interval", type=float, default=3, help="호출 간격(초)")
    collect.add_argument("--max-calls", type=int, default=None, help="이번 수집의 호출 수 상한(시험용)")
    collect.set_defaults(func=cmd_collect)
    from .alerts import KINDS, SEVERITIES

    alert = sub.add_parser("alert", help="운영 알림 한 건 남기기(ops.alert, 웹훅이 있으면 보냄)")
    alert.add_argument("--kind", required=True, choices=KINDS)
    alert.add_argument("--severity", required=True, choices=SEVERITIES)
    alert.add_argument("--source", required=True, help="알림을 낸 곳(예: airflow:signal_pipeline.load)")
    alert.add_argument("--message", required=True)
    alert.add_argument("--run-id", default="", help="Airflow 실행 ID")
    alert.add_argument("--fingerprint", default="", help="같은 까닭을 묶는 값(없으면 종류:낸 곳)")
    alert.set_defaults(func=cmd_alert)
    alert_dbt = sub.add_parser("alert-dbt", help="dbt 결과 파일의 경고 · 실패를 알림으로 남기기")
    alert_dbt.add_argument("--results", help="run_results.json 경로")
    alert_dbt.add_argument("--sources", help="sources.json 경로(dbt source freshness)")
    alert_dbt.add_argument("--source", required=True, help="알림을 낸 곳")
    alert_dbt.add_argument("--run-id", default="", help="Airflow 실행 ID")
    alert_dbt.set_defaults(func=cmd_alert_dbt)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
