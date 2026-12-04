"""예시 자료 생성기 검사.

확인하는 성질
  - 원본 종류마다 적재기가 찾는 파일이 나온다(구조가 원본과 같다).
  - 평가 묶음과 제어 방식은 dbt 참조 표에 적힌 것과 같다.
  - 같은 폴더에 다시 만들면 바이트까지 같고, 예시 자료 폴더가 아닌 곳은 지우지 않는다.
  - 값끼리 서로 맞는다(차량별 대기시간의 평균 = 결과표의 평균, 같은 교통량 세트의 차량 수는 어디서나 같다,
    평가에 쓴 라운드 = 검증이 가장 좋은 라운드). 같은 성질을 dbt 검사가 창고에서 다시 확인한다.
  - 실제 교차로 번호가 섞여 들어가지 않는다.
  - (DB) 적재가 실패 없이 끝나고, 다시 돌리면 아무것도 넣지 않는다.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pytest

from ingest.collect import MAP_ITST_IDS
from ingest.load import find_files, run_load
from ingest.sources import SOURCE_KINDS, SOURCES
from sample.__main__ import MARKER, build
from sample.world import REAL_MAP, read_seed


@pytest.fixture(scope="module")
def sample_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("sample") / "out"
    build(out)
    return out


def roots(sample_root: Path) -> dict[str, Path]:
    return {"source": sample_root / "source", "lake": sample_root / "lake"}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def digest(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*")) if path.is_file()
    }


# ───────── 구조 ─────────

def test_every_source_kind_has_files(sample_root: Path):
    for source in SOURCES:
        assert find_files(source, roots(sample_root)), source.kind


def test_signal_records_come_from_both_the_old_recording_and_the_collector(sample_root: Path):
    source = next(s for s in SOURCES if s.kind == "tdata_signal_fetches")
    paths = [rel_path for _, rel_path in find_files(source, roots(sample_root))]
    assert any(path.startswith("lake/") for path in paths)
    assert any(not path.startswith("lake/") for path in paths)


def test_eval_sets_and_methods_follow_the_reference_tables(sample_root: Path):
    team_eval = sample_root / "source/team_eval"
    made = {path.parent.relative_to(team_eval).as_posix() for path in team_eval.glob("*/eval*/*/runs.csv")}
    assert made == {row["eval_set_key"] for row in read_seed("eval_set_catalog")}

    used = {row["method"] for path in team_eval.glob("*/eval*/*/runs.csv") for row in read_csv(path)}
    assert used == {row["method_key"] for row in read_seed("controller_catalog")}


def test_maps_follow_the_reference_table(sample_root: Path):
    scenario = sample_root / "source/team_eval/run_team/scenario"
    assert {path.parent.name for path in scenario.glob("*/net.net.xml")} == {row["map_key"] for row in read_seed("map_catalog")}


# ───────── 다시 만들기 ─────────

def test_same_folder_gives_the_same_bytes(tmp_path: Path):
    out = tmp_path / "out"
    build(out)
    first = digest(out)
    build(out)
    assert digest(out) == first and len(first) > 400


def test_it_does_not_replace_a_folder_it_did_not_make(tmp_path: Path):
    mine = tmp_path / "notes.txt"
    mine.write_text("내 파일", encoding="utf-8")
    with pytest.raises(SystemExit, match=MARKER):
        build(tmp_path)
    assert mine.read_text(encoding="utf-8") == "내 파일"


# ───────── 값끼리 맞는가 ─────────

def test_vehicle_waits_agree_with_the_result_table(sample_root: Path):
    eval_dir = sample_root / "source/team_eval/run_ny/eval/ny28x7_real"     # 고정 주기 · MaxPressure · 학습 모델이 다 있다
    rows = read_csv(eval_dir / "runs.csv")
    assert len(rows) == len(list(eval_dir.glob("waiting/*/*.npy")))
    for row in rows:
        if row["offset_seed"]:
            suffix = f"_offset{row['offset_seed']}"
        elif row["train_seed"]:
            suffix = f"_train{row['train_seed']}_round{row['round']}"
        else:
            suffix = ""
        waits = np.load(eval_dir / "waiting" / row["method"] / f"{row['demand']}{suffix}.npy", allow_pickle=False)
        assert len(waits) == int(row["vehicles_inserted"])
        assert abs(float(waits.mean(dtype=np.float64)) - float(row["avg_waiting_time_s"])) < 0.001
        assert 0 <= int(row["vehicles_finished"]) <= int(row["vehicles_inserted"])
        assert waits.min() >= 0 and waits.max() <= 3600


def test_a_demand_set_has_one_total_wherever_it_is_used(sample_root: Path):
    source = sample_root / "source"
    totals: dict[tuple[str, str, str], set[int]] = defaultdict(set)
    for eval_set in read_seed("eval_set_catalog"):
        for row in read_csv(source / "team_eval" / eval_set["eval_set_key"] / "runs.csv"):
            key = (eval_set["map_key"], eval_set["demand_kind"], row["demand"])
            totals[key].add(int(row["vehicles_inserted"]) + int(row["vehicles_not_inserted"]))
    for path in (source / "team_eval/final/repro_gangnam").glob("*.csv"):
        for row in read_csv(path):
            totals[(REAL_MAP, "team", "seed_0001")].add(int(row["vehicles"]) + int(row["not_inserted"]))
    assert len(totals) == 40
    assert {key: values for key, values in totals.items() if len(values) != 1} == {}


def test_summary_is_the_mean_of_the_result_table(sample_root: Path):
    eval_dir = sample_root / "source/team_eval/run_team/eval/6x6"
    rows = read_csv(eval_dir / "runs.csv")
    summary = json.loads((eval_dir / "summary.json").read_text(encoding="utf-8"))["summary"]
    assert set(summary) == {row["method"] for row in rows}
    for method, entry in summary.items():
        mine = [float(row["avg_waiting_time_s"]) for row in rows if row["method"] == method]
        assert entry["episodes"] == len(mine)
        assert abs(entry["avg_waiting_time_s"] - sum(mine) / len(mine)) < 1e-9


def test_evaluated_round_is_the_best_validation_round(sample_root: Path):
    source = sample_root / "source"
    best_round: dict[str, int] = {}
    for run_file in source.glob("team_eval/*/runs/*/seed*/run.json"):
        run = json.loads(run_file.read_text(encoding="utf-8"))
        log = json.loads((run_file.parent / "log.json").read_text(encoding="utf-8"))
        assert len(log) == run["rounds"]
        best_round[run["weights_dir"] + "/best.pt"] = min(log, key=lambda r: (r["test_avg_waiting_time_s"], r["round"]))["round"]
    assert len(best_round) == 6

    checked = 0
    for path in source.glob("team_eval/*/eval*/*/runs.csv"):
        for row in read_csv(path):
            if row["checkpoint"]:
                assert int(row["round"]) == best_round[row["checkpoint"]]
                checked += 1
    assert checked > 50


def test_duplicated_diagnostic_tags_carry_the_same_result(sample_root: Path):
    gangnam = sample_root / "source/team_eval/final/repro_gangnam"
    by_tag: dict[str, list[dict[str, str]]] = defaultdict(list)
    for path in gangnam.glob("*.csv"):
        for row in read_csv(path):
            by_tag[row["tag"]].append(row)
    duplicated = {tag: rows for tag, rows in by_tag.items() if len(rows) > 1}
    assert duplicated                                                     # 원본처럼 두 결과표에 걸친 실행이 있다
    for rows in duplicated.values():
        assert len({(row["waiting"], row["vehicles"], row["finished"]) for row in rows}) == 1
    assert {path.stem.removeprefix("diag_") for path in gangnam.glob("diag_*.json")} == set(by_tag)


# ───────── 실시간 신호 ─────────

def test_signal_records_use_invented_intersections_only(sample_root: Path):
    seen: set[str] = set()
    for path in (sample_root / "lake/tdata_signal").glob("dt=*/rec_*.jsonl.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            previous = 0
            for line in fh:
                record = json.loads(line)
                assert record["fetch_ms"] > previous                     # 호출 시각은 늘어난다
                previous = record["fetch_ms"]
                assert 15 <= len(record["rows"]) <= 16                   # 가끔 교차로 하나가 빠진다
                seen.update(message["itstId"] for message in record["rows"])
    assert len(seen) == 16
    assert not seen & set(MAP_ITST_IDS)                                  # 실제 교차로 번호가 아니다


# ───────── 적재(DB) ─────────

@pytest.mark.db
def test_sample_loads_without_failures_and_reloads_nothing(conn, sample_root: Path):
    first = run_load(conn, roots(sample_root))
    assert first.failed == 0 and first.loaded == first.seen
    assert set(first.by_kind) == set(SOURCE_KINDS)

    # 원본처럼 절대 경로로 적힌 값이 DB에는 상대 경로로 들어간다
    relative, absolute = conn.execute(
        """
        SELECT count(*) FILTER (WHERE payload ->> 'weights_dir' ~ '^team_eval/run_(team|ny)/weights/'),
               count(*) FILTER (WHERE payload ->> 'weights_dir' LIKE '/%%')
          FROM raw.train_runs
        """
    ).fetchone()
    assert (relative, absolute) == (6, 0)

    again = run_load(conn, roots(sample_root))
    assert (again.loaded, again.skipped, again.failed) == (0, first.seen, 0)
