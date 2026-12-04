"""예시 자료 만들기: python -m sample [--out sample/out] [--seed N]"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from .experiments import write_evaluation, write_training
from .gangnam import write_gangnam
from .network import Network, build_grid
from .signals import kst, sessions, write_crossroads, write_sessions, write_tl_links
from .world import DEFAULT_SEED, PROJECT_ROOT, REAL_MAP, grid_sizes, real_map_signals

MARKER = "SAMPLE_DATA.txt"  # 이 파일이 있는 폴더만 지우고 다시 만든다
SPACING_M = {"6x6": 300.0, "12x12": 300.0, "hz4x4": 600.0, "jinan3x4": 500.0, "ny16x3": 200.0, "ny28x7": 200.0, REAL_MAP: 450.0}


def write_networks(root: Path) -> Network:
    """맵마다 도로망 파일 하나. 실제 도로망 자리의 맵은 뒤에서 신호 짝을 만드는 데 쓰므로 돌려준다."""
    signals = {(signal.row, signal.col): signal for signal in real_map_signals()}
    real_network: Network | None = None
    for map_key, (rows, cols) in grid_sizes().items():
        if map_key == REAL_MAP:
            network = build_grid(
                rows,
                cols,
                spacing_m=SPACING_M[map_key],
                lanes=3,
                speed_we="16.67",
                title=map_key,
                junction_id=lambda r, c: signals[(r, c)].tl_id,
                left_allowed=lambda r, c, leg: signals[(r, c)].has_left(leg),
            )
            real_network = network
        else:
            network = build_grid(rows, cols, spacing_m=SPACING_M.get(map_key, 300.0), lanes=2, title=map_key)
        path = root / f"team_eval/run_team/scenario/{map_key}/net.net.xml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(network.xml, encoding="utf-8")
    if real_network is None:
        raise SystemExit(f"참조 표(map_catalog)에 {REAL_MAP} 맵이 없습니다")
    return real_network


def build(out: Path, seed: int = DEFAULT_SEED) -> dict[str, int]:
    """예시 자료 한 벌을 out 아래에 만든다. 이미 만든 것이 있으면 지우고 다시 만든다."""
    out = out.resolve()
    if out.exists() and any(out.iterdir()):
        if not (out / MARKER).exists():
            raise SystemExit(f"{out}: 예시 자료 폴더가 아닙니다({MARKER}가 없음). 비어 있는 폴더나 새 경로를 주세요.")
        shutil.rmtree(out)
    source, lake_parent = out / "source", out
    source.mkdir(parents=True)

    signals = real_map_signals()
    network = write_networks(source)
    selected = write_training(source, seed)
    counts = {
        "맵(도로망 파일)": len(grid_sizes()),
        "학습 실행": len(selected),
        "평가 실행": write_evaluation(source, seed, selected),
        "진단 실행": write_gangnam(source, seed, signals),
        "교차로(위치 목록)": write_crossroads(source, seed, signals),
        "맵 신호와 API 칸의 짝": write_tl_links(source, seed, signals, network),
        "실시간 신호 호출": write_sessions(lake_parent, seed, signals),
    }
    (out / MARKER).write_text(
        "이 폴더의 파일은 예시 자료 생성기(python -m sample)가 만든 것입니다.\n"
        "값은 모두 난수로 지어낸 것이고 실제 교차로 · 실제 실험 결과와 관계가 없습니다.\n"
        f"시드: {seed}\n"
        "실시간 신호 기록 구간(한국 시간):\n"
        + "".join(f"  {session.origin:9s} {kst(session)}  {session.n_fetches}번\n" for session in sessions()),
        encoding="utf-8",
    )
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sample", description=__doc__)
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "sample" / "out", help="만들 폴더(기본 sample/out)")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="난수 시드")
    args = parser.parse_args(argv)
    counts = build(args.out, args.seed)
    for label, count in counts.items():
        print(f"{label:24s} {count:>6,}")
    n_files = sum(1 for path in args.out.resolve().rglob("*") if path.is_file())
    print(f"→ {args.out}  (파일 {n_files:,}개)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
