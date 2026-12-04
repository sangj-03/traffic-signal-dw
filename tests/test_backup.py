"""백업 도구 중 DB 없이 확인할 수 있는 부분: lake 사본 맞추기, 덤프 정리 규칙, 백업 폴더 위치."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tools.backup import default_backup_root, dumps_to_delete, ensure_outside_project, mirror_lake


def _write(path: Path, text: str, mtime: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def test_mirror_copies_new_files_and_skips_partial_ones(tmp_path):
    lake, copy = tmp_path / "lake", tmp_path / "copy"
    _write(lake / "tdata_signal" / "dt=2026-12-04" / "rec_080002.jsonl.gz", "a")
    _write(lake / "tdata_signal" / "dt=2026-12-04" / "rec_130000.jsonl.gz.part", "still writing")
    _write(lake / "tdata_signal" / ".collect.lock", "")
    _write(lake / "tdata_signal" / "_quota" / "2026-12-04.json", "{}")

    first = mirror_lake(lake, copy)

    assert first["copied"] == 2
    assert (copy / "tdata_signal" / "dt=2026-12-04" / "rec_080002.jsonl.gz").read_text() == "a"
    assert not (copy / "tdata_signal" / "dt=2026-12-04" / "rec_130000.jsonl.gz.part").exists()
    assert not (copy / "tdata_signal" / ".collect.lock").exists()


def test_mirror_copies_only_changes_and_never_deletes(tmp_path):
    lake, copy = tmp_path / "lake", tmp_path / "copy"
    _write(lake / "q.json", "{}", mtime=1_700_000_000)
    _write(lake / "old.jsonl.gz", "x", mtime=1_700_000_000)
    mirror_lake(lake, copy)

    _write(lake / "q.json", '{"calls": 300}', mtime=1_700_000_600)  # 하루 호출 기록은 수집 때마다 바뀐다
    (lake / "old.jsonl.gz").unlink()  # 원본에서 사라져도
    second = mirror_lake(lake, copy)

    assert second == {"copied": 1, "unchanged": 0, "copied_bytes": len('{"calls": 300}')}
    assert (copy / "q.json").read_text() == '{"calls": 300}'
    assert (copy / "old.jsonl.gz").exists()  # 백업 쪽에서는 지우지 않는다


def test_mirror_of_missing_lake_is_empty(tmp_path):
    assert mirror_lake(tmp_path / "nothing", tmp_path / "copy") == {"copied": 0, "unchanged": 0, "copied_bytes": 0}


def test_retention_keeps_recent_and_first_of_each_month():
    names = [f"signal_dw_202612{day:02d}-024000.dump" for day in range(1, 21)]
    names += ["signal_dw_20261130-024000.dump", "airflow_20261201-024000.dump", "notes.txt"]

    doomed = dumps_to_delete(names, keep_recent=14)

    # 12월 1~20일 중 최근 14개(7~20일)와 12월의 첫 덤프(1일), 11월의 첫 덤프(30일)를 남긴다
    assert doomed == [f"signal_dw_202612{day:02d}-024000.dump" for day in range(2, 7)]


def test_retention_counts_each_database_separately():
    names = [f"airflow_202612{day:02d}-024000.dump" for day in range(1, 4)]
    names += [f"signal_dw_202612{day:02d}-024000.dump" for day in range(1, 4)]
    assert dumps_to_delete(names, keep_recent=1) == [
        "airflow_20261202-024000.dump",
        "signal_dw_20261202-024000.dump",
    ]


def test_default_root_is_next_to_the_project(tmp_path):
    project = tmp_path / "traffic-signal-dw"
    assert default_backup_root(project) == tmp_path / "traffic-signal-dw-backup"


def test_backup_root_inside_the_project_is_refused(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    with pytest.raises(SystemExit):
        ensure_outside_project(project / "backup", project)
    with pytest.raises(SystemExit):
        ensure_outside_project(project, project)
    ensure_outside_project(tmp_path / "proj-backup", project)  # 옆 폴더는 된다
