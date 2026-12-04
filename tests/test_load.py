"""적재 통합 검사: 실제 PostgreSQL의 일회용 데이터베이스에 작은 원본 폴더를 넣어 본다.

확인하는 성질
  - 여러 번 돌려도 결과가 같다(같은 파일은 다시 넣지 않는다).
  - 내용이 바뀐 파일은 통째로 바뀐다(옛 줄이 남지 않는다).
  - 파일 하나가 깨져도 나머지는 들어가고, 깨진 파일의 옛 내용은 그대로 남는다.
  - DB에 절대 경로와 계정 이름이 남지 않는다.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from ingest.audit import missing_files
from ingest.load import run_load
from ingest.migrate import migrate
from ingest.sources import SOURCE_KINDS

pytestmark = pytest.mark.db

RUNS_CSV = "team_eval/run_team/eval/6x6/runs.csv"
SUMMARY_JSON = "team_eval/run_team/eval/6x6/summary.json"


def count(conn, table: str) -> int:
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_first_load_puts_every_source_kind_in_raw(conn, source_root: Path):
    result = run_load(conn, source_root)

    assert (result.seen, result.loaded, result.skipped, result.failed) == (11, 11, 0, 0)
    assert set(result.by_kind) == set(SOURCE_KINDS)
    assert count(conn, "raw.team_eval_runs") == 2
    assert count(conn, "raw.train_rounds") == 2
    assert count(conn, "raw.tdata_crossroads") == 2
    assert count(conn, "raw.tdata_signal_fetches") == 2          # 빈 줄은 건너뛴다
    assert count(conn, "raw.map_stats") == 1

    status, files_loaded, rows_loaded = conn.execute(
        "SELECT status, files_loaded, rows_loaded FROM ops.load_batch WHERE batch_id = %s", (result.batch_id,)
    ).fetchone()
    assert (status, files_loaded) == ("success", 11)
    assert rows_loaded == result.rows == conn.execute("SELECT sum(n_rows) FROM ops.load_file").fetchone()[0]


def test_values_arrive_as_received(conn, source_root: Path):
    run_load(conn, source_root)

    n_vehicles, waits = conn.execute("SELECT n_vehicles, waits FROM raw.team_eval_vehicle_waits").fetchone()
    assert n_vehicles == 3
    assert waits == pytest.approx([0.0, 120.5, 241.0])

    line_no, fetch_ms, n_rows = conn.execute(
        "SELECT line_no, fetch_ms, n_rows FROM raw.tdata_signal_fetches ORDER BY line_no DESC LIMIT 1"
    ).fetchone()
    assert (line_no, fetch_ms, n_rows) == (3, 1795000002000, 2)   # 줄 번호는 원본 파일의 줄 그대로

    method = conn.execute("SELECT payload ->> 'method' FROM raw.team_eval_runs WHERE row_no = 2").fetchone()[0]
    assert method == "colight_valid_best"


def test_no_absolute_paths_or_account_names_reach_the_database(conn, source_root: Path):
    run_load(conn, source_root)

    checkpoint = conn.execute("SELECT payload ->> 'checkpoint' FROM raw.team_eval_runs WHERE row_no = 2").fetchone()[0]
    assert checkpoint == "team_eval/run_team/weights/average_queue/seed0/best.pt"

    made_by = conn.execute("SELECT payload ->> 'made_by' FROM raw.team_eval_summaries").fetchone()[0]
    assert made_by == "~/code/evaluate.py"

    assert conn.execute("SELECT payload -> 'bad_number' FROM raw.gangnam_diag_details").fetchone()[0] is None

    rel_paths = [row[0] for row in conn.execute("SELECT rel_path FROM ops.load_file")]
    assert all(not path.startswith("/") for path in rel_paths)
    assert str(source_root) not in conn.execute("SELECT string_agg(payload::text, ' ') FROM raw.map_stats").fetchone()[0]


def test_second_load_skips_everything(conn, source_root: Path):
    run_load(conn, source_root)
    before = {table: count(conn, table) for table in ("ops.load_file", "raw.team_eval_runs", "raw.train_rounds")}

    again = run_load(conn, source_root)

    assert (again.loaded, again.skipped, again.failed, again.rows) == (0, 11, 0, 0)
    assert {table: count(conn, table) for table in before} == before


def test_changed_file_replaces_its_old_rows(conn, source_root: Path):
    run_load(conn, source_root)
    old_file_id = conn.execute("SELECT file_id FROM ops.load_file WHERE rel_path = %s", (RUNS_CSV,)).fetchone()[0]

    path = source_root / RUNS_CSV
    path.write_text(path.read_text(encoding="utf-8") + "maxpressure,MaxPressure,,,seed_0001,,,80.4,25.0,250.0,260.0,3,3,0\n", encoding="utf-8")
    result = run_load(conn, source_root)

    assert (result.loaded, result.skipped) == (1, 10)
    assert count(conn, "raw.team_eval_runs") == 3
    files = conn.execute("SELECT file_id, n_rows FROM ops.load_file WHERE rel_path = %s", (RUNS_CSV,)).fetchall()
    assert len(files) == 1 and files[0][1] == 3                   # 이력은 파일당 한 줄
    assert files[0][0] != old_file_id
    assert conn.execute("SELECT count(*) FROM raw.team_eval_runs WHERE file_id = %s", (old_file_id,)).fetchone()[0] == 0


def test_broken_file_fails_alone_and_keeps_the_previous_version(conn, source_root: Path):
    run_load(conn, source_root)
    (source_root / SUMMARY_JSON).write_text("{ 깨진 json", encoding="utf-8")

    result = run_load(conn, source_root)

    assert (result.loaded, result.skipped, result.failed) == (0, 10, 1)
    assert len(result.errors) == 1 and "team_eval_summaries" in result.errors[0]
    assert str(source_root) not in result.errors[0]
    # 깨진 파일의 적재는 되돌려지고, 앞서 넣은 내용이 그대로 남는다
    assert conn.execute("SELECT payload -> 'summary' -> 'fixed' ->> 'episodes' FROM raw.team_eval_summaries").fetchone()[0] == "1"
    status, message = conn.execute("SELECT status, message FROM ops.load_batch WHERE batch_id = %s", (result.batch_id,)).fetchone()
    assert status == "failed" and "team_eval_summaries" in message

    # 고친 뒤 다시 돌리면 그 파일만 들어간다
    (source_root / SUMMARY_JSON).write_text(json.dumps({"summary": {"fixed": {"episodes": 9}}}), encoding="utf-8")
    fixed = run_load(conn, source_root)
    assert (fixed.loaded, fixed.skipped, fixed.failed) == (1, 10, 0)
    assert conn.execute("SELECT payload -> 'summary' -> 'fixed' ->> 'episodes' FROM raw.team_eval_summaries").fetchone()[0] == "9"


def test_only_loads_the_requested_kinds(conn, source_root: Path):
    result = run_load(conn, source_root, only={"train_runs", "train_rounds"})

    assert set(result.by_kind) == {"train_runs", "train_rounds"}
    assert result.seen == 2
    assert count(conn, "raw.team_eval_runs") == 0


def test_file_removed_from_source_is_reported_not_deleted(conn, source_root: Path):
    run_load(conn, source_root)
    (source_root / RUNS_CSV).unlink()

    result = run_load(conn, source_root)

    assert result.seen == 10
    assert count(conn, "raw.team_eval_runs") == 2                 # 받은 것은 지우지 않는다
    assert missing_files(conn, source_root) == [("team_eval_runs", RUNS_CSV)]


def test_migrate_is_applied_once(conn):
    assert migrate(conn) == []
    assert count(conn, "ops.schema_migrations") >= 1
