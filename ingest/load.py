"""원본 폴더를 훑어 새 파일과 내용이 바뀐 파일만 raw에 넣는다."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from .audit import claim_file, finish_batch, sha256_file, start_batch
from .scrub import make_scrubber
from .sources import SOURCES, Source


@dataclass
class LoadResult:
    batch_id: int
    seen: int = 0
    loaded: int = 0
    skipped: int = 0
    failed: int = 0
    rows: int = 0
    by_kind: dict[str, dict[str, int]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def count(self, kind: str, outcome: str, rows: int = 0) -> None:
        entry = self.by_kind.setdefault(kind, {"loaded": 0, "skipped": 0, "failed": 0, "rows": 0})
        entry[outcome] += 1
        entry["rows"] += rows


def find_files(source: Source, roots: Mapping[str, Path]) -> list[tuple[Path, str]]:
    """이 종류의 파일과, 이력에 남길 상대 경로. lake의 파일은 경로 앞에 `lake/`를 붙여 구분한다."""
    found: dict[str, Path] = {}
    for root_name, patterns in (("source", source.patterns), ("lake", source.lake_patterns)):
        root = roots.get(root_name)
        if root is None:
            continue
        prefix = "" if root_name == "source" else f"{root_name}/"
        for pattern in patterns:
            for path in root.glob(pattern):
                if path.is_file():
                    found[prefix + path.relative_to(root).as_posix()] = path
    return [(found[rel_path], rel_path) for rel_path in sorted(found)]


def run_load(conn: psycopg.Connection, roots: Mapping[str, Path] | Path, only: set[str] | None = None) -> LoadResult:
    """파일 하나가 트랜잭션 하나다. 한 파일이 실패해도 나머지는 계속 넣고, 실패는 이력에 남긴다.

    `roots`는 {"source": 실험 원본 폴더, "lake": 수집 폴더}. 폴더 하나만 주면 실험 원본으로 본다.
    """
    if isinstance(roots, Path):
        roots = {"source": roots}
    source_root = roots["source"]
    scrub = make_scrubber(source_root)
    result = LoadResult(batch_id=start_batch(conn))
    try:
        for source in SOURCES:
            if only and source.kind not in only:
                continue
            for path, rel_path in find_files(source, roots):
                result.seen += 1
                stat = path.stat()
                try:
                    with conn.transaction(), conn.cursor() as cur:
                        file_id = claim_file(
                            cur,
                            batch_id=result.batch_id,
                            kind=source.kind,
                            rel_path=rel_path,
                            sha256=sha256_file(path),
                            size_bytes=stat.st_size,
                            mtime=stat.st_mtime,
                        )
                        if file_id is None:
                            result.skipped += 1
                            result.count(source.kind, "skipped")
                            continue
                        n_rows = source.loader(cur, file_id, path, scrub)
                        cur.execute("UPDATE ops.load_file SET n_rows = %s WHERE file_id = %s", (n_rows, file_id))
                    result.loaded += 1
                    result.rows += n_rows
                    result.count(source.kind, "loaded", n_rows)
                except Exception as exc:  # 파일 단위로 격리한다
                    result.failed += 1
                    result.count(source.kind, "failed")
                    # 오류 문구에 절대 경로가 들어 있을 수 있어 같은 규칙으로 지운다
                    result.errors.append(f"{source.kind} {rel_path}: {type(exc).__name__}: {scrub(str(exc))}")
    except BaseException:
        finish_batch(
            conn,
            result.batch_id,
            status="failed",
            seen=result.seen,
            loaded=result.loaded,
            skipped=result.skipped,
            failed=result.failed,
            rows=result.rows,
            message="중단됨",
        )
        raise
    finish_batch(
        conn,
        result.batch_id,
        status="success" if result.failed == 0 else "failed",
        seen=result.seen,
        loaded=result.loaded,
        skipped=result.skipped,
        failed=result.failed,
        rows=result.rows,
        message="\n".join(result.errors[:20]) or None,
    )
    return result
