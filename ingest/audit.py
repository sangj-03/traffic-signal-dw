"""적재 이력: 같은 파일을 두 번 넣지 않고, 내용이 바뀐 파일은 통째로 바꿔 넣는다."""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

import psycopg


def sha256_file(path: Path, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def start_batch(conn: psycopg.Connection) -> int:
    row = conn.execute("INSERT INTO ops.load_batch DEFAULT VALUES RETURNING batch_id").fetchone()
    assert row is not None
    return int(row[0])


def finish_batch(conn: psycopg.Connection, batch_id: int, *, status: str, seen: int, loaded: int,
                 skipped: int, failed: int, rows: int, message: str | None = None) -> None:
    conn.execute(
        """
        UPDATE ops.load_batch
           SET finished_at = now(), status = %s, files_seen = %s, files_loaded = %s,
               files_skipped = %s, files_failed = %s, rows_loaded = %s, message = %s
         WHERE batch_id = %s
        """,
        (status, seen, loaded, skipped, failed, rows, message, batch_id),
    )


def resolve_rel_path(rel_path: str, roots: Mapping[str, Path]) -> Path | None:
    """이력의 상대 경로를 실제 경로로 바꾼다. `lake/…`는 수집 폴더, 나머지는 실험 원본 폴더 기준이다."""
    root_name, _, rest = rel_path.partition("/")
    if root_name == "lake":
        return roots["lake"] / rest if "lake" in roots else None
    return roots["source"] / rel_path if "source" in roots else None


def missing_files(conn: psycopg.Connection, roots: Mapping[str, Path] | Path) -> list[tuple[str, str]]:
    """적재 이력에는 있는데 폴더에 더는 없는 파일의 (종류, 상대 경로) 목록.

    원본에서 파일이 사라져도 raw의 줄은 지우지 않는다(받은 것을 보관하는 층이다).
    대신 여기서 알려 줘서, 지울지 말지를 사람이 정하게 한다.
    """
    if isinstance(roots, Path):
        roots = {"source": roots}
    rows = conn.execute("SELECT source_kind, rel_path FROM ops.load_file ORDER BY source_kind, rel_path").fetchall()
    missing = []
    for kind, rel_path in rows:
        path = resolve_rel_path(rel_path, roots)
        if path is not None and not path.is_file():
            missing.append((kind, rel_path))
    return missing


def claim_file(cur: psycopg.Cursor, *, batch_id: int, kind: str, rel_path: str, sha256: str,
               size_bytes: int, mtime: float) -> int | None:
    """이 파일을 넣어야 하면 새 file_id를, 이미 같은 내용이 들어 있으면 None을 돌려준다.

    내용이 바뀐 파일은 옛 load_file 행을 지운다. raw 표가 ON DELETE CASCADE로 묶여 있어
    그 파일에서 온 줄도 함께 지워지고, 호출한 쪽이 같은 트랜잭션에서 새 줄을 넣는다.
    """
    cur.execute(
        "SELECT file_id, sha256 FROM ops.load_file WHERE source_kind = %s AND rel_path = %s FOR UPDATE",
        (kind, rel_path),
    )
    row = cur.fetchone()
    if row is not None:
        if row[1] == sha256:
            return None
        cur.execute("DELETE FROM ops.load_file WHERE file_id = %s", (row[0],))
    cur.execute(
        """
        INSERT INTO ops.load_file (source_kind, rel_path, sha256, size_bytes, file_mtime, batch_id)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING file_id
        """,
        (kind, rel_path, sha256, size_bytes, datetime.fromtimestamp(mtime, tz=timezone.utc), batch_id),
    )
    new_row = cur.fetchone()
    assert new_row is not None
    return int(new_row[0])
