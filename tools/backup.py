"""수집 원본(lake)과 DB를 프로젝트 폴더 밖에 떠 둔다.

    python -m tools.backup run            lake 사본 맞추기 → DB 덤프(웨어하우스 · Airflow 기록) → 오래된 덤프 정리
    python -m tools.backup restore-check  가장 최근 덤프를 일회용 PostgreSQL에 풀어 보고 표 목록 · 줄 수를 대조
    python -m tools.backup status         마지막 백업이 언제였고 얼마나 되는지

왜 밖에 두나
- 실시간 신호 API는 "지금 신호"만 준다. 지난 시각의 수집은 다시 받을 수 없다.
- lake와 pgdata는 git이 무시하는 폴더라 `git clean -xdf` 한 번에 지워진다. 그래서 백업은 프로젝트 폴더 밖
  (기본: 프로젝트 옆 `<프로젝트 이름>-backup`, 바꾸려면 .env의 BACKUP_ROOT)에 둔다.
- 같은 디스크라 디스크 고장까지는 막지 못한다. 다른 기계로 옮기는 법은 docs/runbook.md.

남기는 것
- lake: 새 파일 · 바뀐 파일만 복사한다. 백업 쪽에서는 지우지 않는다(수집 파일은 쌓이기만 한다).
- DB: `pg_dump -Fc`(압축된 사용자 지정 형식). 최근 14개와 달마다 첫 덤프를 남기고 나머지는 지운다.
- last_backup.json: 시각 · 파일 크기 · sha256 · 덤프 직전에 센 raw/ops 표의 줄 수(복원 시험에서 대조한다).
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ingest.settings import PROJECT_ROOT, read_env_file

KST = timezone(timedelta(hours=9))
KEEP_RECENT = 14  # 덤프를 몇 개까지 남기나(DB마다)
STALE_AFTER = timedelta(hours=36)  # 마지막 백업이 이보다 오래됐으면 status가 경고한다
DUMP_NAME = re.compile(r"^(?P<db>[a-z0-9_]+)_(?P<stamp>\d{8}-\d{6})\.dump$")
# 복원 시험에서 "덤프 직전보다 줄어들면 안 되는" 표: 적재 기록과 원본은 쌓이기만 한다.
APPEND_ONLY_SCHEMAS = ("raw", "ops")
CHECK_CONTAINER = "signal-dw-restore-check"


@dataclass(frozen=True)
class BackupSettings:
    root: Path
    lake_root: Path
    container: str
    pg_user: str
    warehouse_db: str
    airflow_db: str

    @property
    def db_dir(self) -> Path:
        return self.root / "db"

    @property
    def lake_copy(self) -> Path:
        return self.root / "lake"

    @property
    def manifest(self) -> Path:
        return self.root / "last_backup.json"


def default_backup_root(project_root: Path = PROJECT_ROOT) -> Path:
    """프로젝트 폴더 옆(같은 부모 폴더)의 `<이름>-backup`. 프로젝트 안에 두면 git clean에 같이 지워진다."""
    return project_root.parent / f"{project_root.name}-backup"


def load_backup_settings(env_file: Path | None = None) -> BackupSettings:
    values = read_env_file(env_file or PROJECT_ROOT / ".env")
    names = ("BACKUP_ROOT", "LAKE_ROOT", "POSTGRES_CONTAINER", "POSTGRES_USER", "POSTGRES_DB", "AIRFLOW_DB_NAME")
    values.update({k: v for k, v in os.environ.items() if k in names})
    if not values.get("POSTGRES_USER") or not values.get("POSTGRES_DB"):
        raise SystemExit("설정이 없습니다: POSTGRES_USER, POSTGRES_DB (.env.example 참고)")
    lake = values.get("LAKE_ROOT") or "lake"
    lake_root = Path(lake) if Path(lake).is_absolute() else (PROJECT_ROOT / lake)
    root = Path(values["BACKUP_ROOT"]).expanduser() if values.get("BACKUP_ROOT") else default_backup_root()
    return BackupSettings(
        root=root.resolve(),
        lake_root=lake_root.resolve(),
        container=values.get("POSTGRES_CONTAINER") or "signal-dw-postgres",
        pg_user=values["POSTGRES_USER"],
        warehouse_db=values["POSTGRES_DB"],
        airflow_db=values.get("AIRFLOW_DB_NAME") or "airflow",
    )


def ensure_outside_project(root: Path, project_root: Path = PROJECT_ROOT) -> None:
    root, project_root = root.resolve(), project_root.resolve()
    if root == project_root or project_root in root.parents:
        raise SystemExit(f"백업 폴더가 프로젝트 안에 있습니다({root.name}). 프로젝트 밖으로 정하세요(BACKUP_ROOT).")


# ───────────────────────── lake ─────────────────────────


def _skip(path: Path) -> bool:
    """쓰는 중인 파일(.part · .tmp)과 잠금 파일은 옮기지 않는다."""
    return path.name.endswith((".part", ".tmp", ".lock"))


def mirror_lake(source: Path, target: Path) -> dict[str, int]:
    """새 파일 · 크기나 시각이 바뀐 파일만 복사한다. 백업 쪽 파일은 지우지 않는다."""
    copied = unchanged = 0
    copied_bytes = 0
    if not source.exists():
        return {"copied": 0, "unchanged": 0, "copied_bytes": 0}
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source)
        if not path.is_file() or any(part.startswith(".") for part in rel.parts) or _skip(path):
            continue
        dest = target / path.relative_to(source)
        stat = path.stat()
        if dest.exists():
            dstat = dest.stat()
            if dstat.st_size == stat.st_size and int(dstat.st_mtime) == int(stat.st_mtime):
                unchanged += 1
                continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        temp = dest.with_name(dest.name + ".tmp")
        shutil.copy2(path, temp)
        os.replace(temp, dest)
        copied += 1
        copied_bytes += stat.st_size
    return {"copied": copied, "unchanged": unchanged, "copied_bytes": copied_bytes}


def tree_size(root: Path) -> tuple[int, int]:
    files = [p for p in root.rglob("*") if p.is_file()] if root.exists() else []
    return len(files), sum(p.stat().st_size for p in files)


# ───────────────────────── DB ─────────────────────────


def _docker(*args: str, stdin=None, stdout=None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], stdin=stdin, stdout=stdout or subprocess.PIPE, stderr=subprocess.PIPE, check=check)


def psql_rows(container: str, user: str, db: str, sql: str) -> list[list[str]]:
    """컨테이너 안의 psql로 질의하고 줄마다 칸을 나눠 돌려준다(비밀번호는 쓰지 않는다: 컨테이너 안 로컬 접속)."""
    done = _docker("exec", "-i", container, "psql", "-U", user, "-d", db, "-X", "-At", "-F", "\t", "-v", "ON_ERROR_STOP=1", "-c", sql)
    return [line.split("\t") for line in done.stdout.decode().splitlines() if line]


# dbt가 표를 바꿔 끼우는 동안 잠깐 생기는 표(__dbt_tmp · __dbt_backup)는 세지 않는다.
TABLES_SQL = r"""
SELECT table_schema || '.' || table_name
FROM information_schema.tables
WHERE table_type = 'BASE TABLE'
  AND table_schema NOT IN ('pg_catalog', 'information_schema')
  AND table_name NOT LIKE '%\_\_dbt\_%'
ORDER BY 1
"""


def count_rows(container: str, user: str, db: str, tables: list[str]) -> dict[str, int]:
    if not tables:
        return {}

    def quoted(name: str) -> str:
        return ".".join('"' + part.replace('"', '""') + '"' for part in name.split(".", 1))

    parts = [f"SELECT '{t.replace(chr(39), '')}', count(*) FROM {quoted(t)}" for t in tables]
    return {name: int(n) for name, n in psql_rows(container, user, db, " UNION ALL ".join(parts))}


def append_only_tables(all_tables: list[str]) -> list[str]:
    return [t for t in all_tables if t.split(".", 1)[0] in APPEND_ONLY_SCHEMAS]


def dump_database(settings: BackupSettings, db: str, stamp: str) -> Path:
    """pg_dump 결과를 임시 이름으로 받고, 목록을 읽어 보아 멀쩡할 때만 최종 이름으로 바꾼다."""
    settings.db_dir.mkdir(parents=True, exist_ok=True)
    final = settings.db_dir / f"{db}_{stamp}.dump"
    temp = final.with_name(final.name + ".tmp")
    with temp.open("wb") as out:
        done = _docker("exec", settings.container, "pg_dump", "-U", settings.pg_user, "-d", db, "-Fc", stdout=out, check=False)
    if done.returncode != 0 or temp.stat().st_size == 0:
        temp.unlink(missing_ok=True)
        raise SystemExit(f"{db} 덤프 실패: {done.stderr.decode().strip()[:300]}")
    with temp.open("rb") as archive:
        listed = _docker("exec", "-i", settings.container, "pg_restore", "--list", stdin=archive, check=False)
    if listed.returncode != 0:
        temp.unlink(missing_ok=True)
        raise SystemExit(f"{db} 덤프를 다시 읽지 못했습니다: {listed.stderr.decode().strip()[:300]}")
    os.replace(temp, final)
    return final


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dumps_to_delete(names: list[str], keep_recent: int = KEEP_RECENT) -> list[str]:
    """DB마다 최근 keep_recent개와 달마다 가장 이른 덤프를 남기고, 나머지 이름을 돌려준다."""
    by_db: dict[str, list[tuple[str, str]]] = {}
    for name in names:
        match = DUMP_NAME.match(name)
        if match:
            by_db.setdefault(match["db"], []).append((match["stamp"], name))
    doomed: list[str] = []
    for items in by_db.values():
        items.sort()
        keep = {name for _, name in items[-keep_recent:]}
        first_of_month: dict[str, str] = {}
        for stamp, name in items:
            first_of_month.setdefault(stamp[:6], name)
        keep |= set(first_of_month.values())
        doomed += [name for _, name in items if name not in keep]
    return sorted(doomed)


# ───────────────────────── 명령 ─────────────────────────


class _Lock:
    """같은 백업 폴더에 두 작업이 동시에 쓰지 않게 한다(예약 실행이 겹쳐도 하나는 바로 끝난다)."""

    def __init__(self, root: Path):
        root.mkdir(parents=True, exist_ok=True)
        self.file = (root / ".backup.lock").open("w")

    def __enter__(self):
        try:
            fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("다른 백업 작업이 돌고 있어 이번 것은 건너뜁니다.") from None
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.file, fcntl.LOCK_UN)
        self.file.close()


def run_backup(settings: BackupSettings) -> dict:
    ensure_outside_project(settings.root)
    with _Lock(settings.root):
        started = datetime.now(KST)
        stamp = started.strftime("%Y%m%d-%H%M%S")
        lake = mirror_lake(settings.lake_root, settings.lake_copy)
        lake_files, lake_bytes = tree_size(settings.lake_copy)
        tables = [row[0] for row in psql_rows(settings.container, settings.pg_user, settings.warehouse_db, TABLES_SQL)]
        counts = count_rows(settings.container, settings.pg_user, settings.warehouse_db, append_only_tables(tables))
        dumps = {}
        for db in (settings.warehouse_db, settings.airflow_db):
            path = dump_database(settings, db, stamp)
            dumps[db] = {"file": path.name, "bytes": path.stat().st_size, "sha256": sha256(path)}
        doomed = dumps_to_delete([p.name for p in settings.db_dir.glob("*.dump")])
        for name in doomed:
            (settings.db_dir / name).unlink()
        manifest = {
            "finished_at": datetime.now(KST).isoformat(timespec="seconds"),
            "seconds": round((datetime.now(KST) - started).total_seconds(), 1),
            "lake": {**lake, "files": lake_files, "bytes": lake_bytes},
            "dumps": dumps,
            "warehouse_tables": tables,
            "append_only_counts": counts,
            "deleted_dumps": doomed,
        }
        temp = settings.manifest.with_name(settings.manifest.name + ".tmp")
        temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, settings.manifest)
        manifest["recorded"] = record_backup_run(manifest)
        return manifest


def record_backup_run(manifest: dict) -> bool:
    """대시보드가 "마지막 백업"을 보이도록 ops.backup_run에 한 줄 남긴다. 실패해도 백업은 성공으로 둔다."""
    try:
        from ingest.db import connect
        from ingest.settings import load_settings

        with connect(load_settings()) as conn:
            conn.execute(
                """
                INSERT INTO ops.backup_run (finished_at, lake_files, lake_bytes, dump_bytes, seconds)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    manifest["finished_at"],
                    manifest["lake"]["files"],
                    manifest["lake"]["bytes"],
                    sum(info["bytes"] for info in manifest["dumps"].values()),
                    manifest["seconds"],
                ),
            )
        return True
    except Exception as error:  # noqa: BLE001
        print(f"백업 기록(ops.backup_run)을 남기지 못함: {type(error).__name__}", file=sys.stderr)
        return False


def run_restore_check(settings: BackupSettings) -> bool:
    """가장 최근 웨어하우스 덤프를 일회용 컨테이너에 풀고, 덤프 때의 표 목록 · 줄 수와 맞춰 본다."""
    if not settings.manifest.exists():
        raise SystemExit("아직 백업이 없습니다. 먼저 `python -m tools.backup run`.")
    manifest = json.loads(settings.manifest.read_text(encoding="utf-8"))
    dump = settings.db_dir / manifest["dumps"][settings.warehouse_db]["file"]
    if sha256(dump) != manifest["dumps"][settings.warehouse_db]["sha256"]:
        print(f"덤프 파일의 sha256이 기록과 다릅니다: {dump.name}")
        return False
    user, db = "check", "restore_check"
    _docker("rm", "-f", CHECK_CONTAINER, check=False)
    _docker(
        "run",
        "-d",
        "--rm",
        "--name",
        CHECK_CONTAINER,
        "-e",
        f"POSTGRES_USER={user}",
        "-e",
        f"POSTGRES_PASSWORD={secrets.token_hex(16)}",
        "-e",
        f"POSTGRES_DB={db}",
        "postgres:17",
    )
    try:
        # 처음 뜰 때는 초기화용으로 한 번 떴다가 내려간 뒤 다시 뜬다. 초기화가 끝났다는 기록을 본 뒤에 접속을 확인한다.
        for _ in range(90):
            logs = _docker("logs", CHECK_CONTAINER, check=False)
            initialized = b"init process complete" in logs.stdout + logs.stderr
            if initialized and _docker("exec", CHECK_CONTAINER, "pg_isready", "-U", user, "-d", db, check=False).returncode == 0:
                break
            time.sleep(1)
        else:
            print("일회용 PostgreSQL이 뜨지 않았습니다.")
            return False
        started = time.monotonic()
        with dump.open("rb") as archive:
            restored = _docker(
                "exec",
                "-i",
                CHECK_CONTAINER,
                "pg_restore",
                "-U",
                user,
                "-d",
                db,
                "--no-owner",
                "--no-acl",
                "--exit-on-error",
                stdin=archive,
                check=False,
            )
        took = time.monotonic() - started
        if restored.returncode != 0:
            print(f"복원 실패: {restored.stderr.decode().strip()[:300]}")
            return False
        tables = [row[0] for row in psql_rows(CHECK_CONTAINER, user, db, TABLES_SQL)]
        missing = sorted(set(manifest["warehouse_tables"]) - set(tables))
        counts = count_rows(CHECK_CONTAINER, user, db, list(manifest["append_only_counts"]))
        shrunk = {t: (n, counts.get(t, 0)) for t, n in manifest["append_only_counts"].items() if counts.get(t, 0) < n}
        print(
            f"복원 {took:.0f}초 · 표 {len(tables)}개(덤프 때 {len(manifest['warehouse_tables'])}개) · raw/ops 표 {len(counts)}개 줄 수 대조"
        )
        if missing:
            print(f"없는 표: {', '.join(missing)}")
        for table, (before, after) in shrunk.items():
            print(f"줄 수가 덤프 전보다 적음: {table} {before} → {after}")
        ok = not missing and not shrunk
        print("복원 시험 통과" if ok else "복원 시험 실패")
        return ok
    finally:
        _docker("stop", CHECK_CONTAINER, check=False)


def describe(settings: BackupSettings) -> int:
    if not settings.manifest.exists():
        print(f"백업 없음(폴더: {settings.root.name})")
        return 1
    manifest = json.loads(settings.manifest.read_text(encoding="utf-8"))
    finished = datetime.fromisoformat(manifest["finished_at"])
    age = datetime.now(KST) - finished
    dumps = " · ".join(f"{db} {info['bytes'] / 1e6:.1f} MB" for db, info in manifest["dumps"].items())
    print(
        f"마지막 백업 {finished:%Y-%m-%d %H:%M}({age.total_seconds() / 3600:.1f}시간 전) · "
        f"lake {manifest['lake']['files']}개 {manifest['lake']['bytes'] / 1e6:.1f} MB · 덤프 {dumps}"
    )
    kept = sorted(p.name for p in settings.db_dir.glob("*.dump"))
    print(f"남아 있는 덤프 {len(kept)}개")
    if age > STALE_AFTER:
        print(f"경고: 마지막 백업이 {STALE_AFTER.total_seconds() / 3600:.0f}시간보다 오래됐습니다.")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.backup", description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("run", "restore-check", "status"))
    args = parser.parse_args(argv)
    settings = load_backup_settings()
    if args.command == "run":
        m = run_backup(settings)
        dumps = " · ".join(f"{db} {info['bytes'] / 1e6:.1f} MB" for db, info in m["dumps"].items())
        print(
            f"{m['finished_at']} 백업 끝: lake 새로 {m['lake']['copied']}개(모두 {m['lake']['files']}개) · "
            f"덤프 {dumps} · 지운 옛 덤프 {len(m['deleted_dumps'])}개"
        )
        return 0
    if args.command == "restore-check":
        return 0 if run_restore_check(settings) else 1
    return describe(settings)


if __name__ == "__main__":
    sys.exit(main())
