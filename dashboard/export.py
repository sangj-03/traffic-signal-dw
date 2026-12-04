"""대시보드가 읽는 자료를 파일(parquet)로 내보낸다: python -m dashboard.export

DB 없이 대시보드를 띄울 때 쓴다. 조회는 화면과 같은 것(dashboard/queries.py)이고,
읽기 전용 계정으로 마트만 읽으므로 차량 한 대의 값이나 파일 경로는 나가지 않는다.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .data import EXPORT_DIR, db_is_demo, read_from_db
from .queries import DATASETS


def export_all() -> dict[str, int]:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    for name in DATASETS:
        frame = read_from_db(name)
        frame.to_parquet(EXPORT_DIR / f"{name}.parquet", index=False)
        counts[name] = len(frame)
    manifest = {
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sample": db_is_demo(),     # 예시 자료(지어낸 값)에서 내보낸 것인가
        "datasets": counts,
    }
    (EXPORT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return counts


if __name__ == "__main__":
    for dataset, n_rows in export_all().items():
        print(f"{dataset:24s} {n_rows:>8,}줄")
    print(f"→ {EXPORT_DIR.relative_to(EXPORT_DIR.parent.parent)}/")
