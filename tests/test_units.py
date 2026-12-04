"""DB 없이 도는 단위 검사: 설정 읽기, 표 정의 순서, 파일 해시, 도로망 요약."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from ingest.audit import sha256_file
from ingest.migrate import MIGRATIONS_DIR, pending_migrations
from ingest.settings import load_settings, read_env_file
from ingest.sources import SOURCE_KINDS, SOURCES, summarize_net


# ───────── 설정 ─────────

def test_env_file_skips_comments_and_keeps_equals_in_values(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("# 주석\n\nPOSTGRES_USER = dw \nPOSTGRES_PASSWORD=a=b=c\n잘못된 줄\n", encoding="utf-8")
    assert read_env_file(env) == {"POSTGRES_USER": "dw", "POSTGRES_PASSWORD": "a=b=c"}


def test_missing_env_file_is_empty(tmp_path: Path):
    assert read_env_file(tmp_path / "없는파일") == {}


def test_environment_overrides_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    env = tmp_path / ".env"
    env.write_text(
        "POSTGRES_USER=file_user\nPOSTGRES_PASSWORD=pw\nPOSTGRES_DB=db\nPOSTGRES_PORT=1111\n"
        f"SOURCE_ROOT={tmp_path}\n",
        encoding="utf-8",
    )
    for key in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB", "POSTGRES_HOST", "POSTGRES_PORT", "SOURCE_ROOT"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("POSTGRES_USER", "env_user")
    settings = load_settings(env)
    assert settings.pg_user == "env_user"
    assert settings.pg_port == 1111
    assert settings.source_root == tmp_path.resolve()


def test_missing_required_setting_stops_with_a_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    for key in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB", "SOURCE_ROOT"):
        monkeypatch.delenv(key, raising=False)
    env = tmp_path / ".env"
    env.write_text("POSTGRES_USER=dw\n", encoding="utf-8")
    with pytest.raises(SystemExit) as stopped:
        load_settings(env)
    assert "POSTGRES_PASSWORD" in str(stopped.value)


# ───────── 표 정의 ─────────

def test_pending_migrations_are_in_number_order_and_skip_applied(tmp_path: Path):
    for name in ("0010_later.sql", "0002_second.sql", "0001_first.sql", "notes.txt"):
        (tmp_path / name).write_text("select 1;", encoding="utf-8")
    assert [p.stem for p in pending_migrations(set(), tmp_path)] == ["0001_first", "0002_second", "0010_later"]
    assert [p.stem for p in pending_migrations({"0001_first"}, tmp_path)] == ["0002_second", "0010_later"]


def test_real_migration_files_have_unique_numbers():
    numbers = [path.stem.split("_", 1)[0] for path in MIGRATIONS_DIR.glob("*.sql")]
    assert numbers, "표 정의 파일이 없습니다"
    assert len(numbers) == len(set(numbers))


# ───────── 파일 해시 ─────────

def test_sha256_matches_hashlib_and_changes_with_content(tmp_path: Path):
    path = tmp_path / "a.bin"
    path.write_bytes(b"x" * 3_000_000)          # 읽는 단위(1 MiB)보다 큰 파일
    assert sha256_file(path) == hashlib.sha256(b"x" * 3_000_000).hexdigest()
    before = sha256_file(path)
    path.write_bytes(b"x" * 2_999_999 + b"y")
    assert sha256_file(path) != before


# ───────── 원본 목록 ─────────

def test_source_kinds_are_unique():
    assert len(SOURCE_KINDS) == len(set(SOURCE_KINDS))
    assert all(source.patterns for source in SOURCES)


# ───────── 도로망 요약 ─────────

def test_net_summary_counts_signals_edges_and_lanes(source_root: Path):
    summary = summarize_net(source_root / "team_eval/run_team/scenario/6x6/net.net.xml")
    assert summary["n_signals"] == 1
    assert summary["n_edges"] == 3                  # 교차로 안쪽 연결(internal)은 세지 않는다
    assert summary["n_lanes"] == 4
    assert summary["lane_length_m"] == pytest.approx(350.5)
    assert summary["junction_types"] == {"traffic_light": 1, "dead_end": 1}
    assert summary["signals"] == [{"tl_id": "J", "n_links": 3, "n_in_edges": 2, "n_in_lanes": 3}]


def test_net_summary_does_not_carry_file_comments(source_root: Path):
    summary = summarize_net(source_root / "team_eval/run_team/scenario/6x6/net.net.xml")
    assert "Users" not in repr(summary)
