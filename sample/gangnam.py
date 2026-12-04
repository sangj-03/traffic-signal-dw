"""실제 도로망 자리의 진단 실행: 결과표 5개와 실행마다의 상세(diag_<tag>.json).

원본과 같은 꼴로 만든다.
  - 결과표마다 열이 조금 다르다(diag_results에는 weights · route 열이 없다).
  - 같은 실행(tag)이 결과표 두 곳에 적혀 있기도 하다(값은 같다).
  - 상세의 1분 스냅샷 수는 방식에 따라 다르다(MaxPressure 61개, 학습 모델 60개).
  - 학습 모델만 신호 사용 비중과 가장 오래 유지한 시간이 있고, 한 실행만 5초마다의 신호 기록이 있다.
같은 조건의 실행은 결과가 같다(시뮬레이션이 결정적이라는 가정).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .experiments import (
    BASE_WAIT_S,
    DEMAND_BASE,
    ENV_UTURN_FACTOR,
    FAMILY_FACTOR,
    MODEL_FAMILY,
    MP_INTERVAL_FACTOR,
    OTHER_MAP_FACTOR,
    outcome,
    weights_dir,
    write_csv,
    write_json,
)
from .world import REAL_MAP, Signal, rng_for

GANGNAM_DIR = "team_eval/final/repro_gangnam"
METHOD_FAMILY = {"maxpressure": "max_pressure", "colight": "colight", "twohop": "twohop_colight"}
UTURN_FACTOR = {"env": ENV_UTURN_FACTOR, "left": 1.6, "follow": 1.15, "always": 1.0}
UTURN_SHARE = 0.165  # 전체 차량 가운데 유턴하는 차량의 몫
N_DECISIONS = 720  # 5초마다 한 번, 한 시간

_RESULT_COLUMNS = (
    "waiting",
    "speed",
    "finished",
    "vehicles",
    "not_inserted",
    "ut_fin",
    "other_fin",
    "halt_end",
    "halt_ut_end",
    "qmax",
    "sec",
)
_CONDITION_COLUMNS = ("uturn", "keep", "clip", "no2hop", "seed", "phases4")
HEADER_PLAIN = ("tag", "method", *_CONDITION_COLUMNS, *_RESULT_COLUMNS)
HEADER_WITH_WEIGHTS = ("tag", "method", "weights", "route", *_CONDITION_COLUMNS, *_RESULT_COLUMNS)


@dataclass(frozen=True)
class DiagRun:
    table: str  # 결과표 이름
    tag: str
    method: str  # maxpressure · colight · twohop
    uturn: str  # env · left · follow · always
    sumo_seed: int
    keep: bool = False  # 빈 신호 자리를 남긴다
    clip: float | None = None  # 모델 입력 상한
    no2hop: bool = False  # 두 칸 이웃 정보를 뺀다
    weights: str = ""  # 빈 값 · 이름표 · 가중치 경로
    mp_interval: int = 20
    trained_on: str = "6x6"
    train_seed: int = 0
    with_phase_log: bool = False

    @property
    def learned(self) -> bool:
        return self.method != "maxpressure"

    @property
    def condition(self) -> tuple:
        """결과를 정하는 조건. 조건이 같은 실행은 tag가 달라도 결과가 같다."""
        if not self.learned:
            return (self.method, self.uturn, self.sumo_seed, self.keep, self.mp_interval)
        return (self.method, self.uturn, self.sumo_seed, self.keep, self.clip, self.no2hop, self.trained_on, self.train_seed)


def diag_runs(root: Path) -> list[DiagRun]:
    runs: list[DiagRun] = []
    methods = ("maxpressure", "colight", "twohop")
    learned = ("colight", "twohop")

    # 유턴 규칙 4가지 × 방식 3개
    for method in methods:
        runs.append(DiagRun("diag_results", f"{method}_env_s0", method, "env", 0))
        runs.append(DiagRun("diag_results", f"{method}_left_s0", method, "left", 0))
        for s in range(3):
            runs.append(DiagRun("diag_results", f"{method}_follow_s{s}", method, "follow", s))
            runs.append(DiagRun("diag_results", f"{method}_always_s{s}", method, "always", s))
    # 모델 입력 · 신호 구성을 바꿔 본 실행
    runs.append(DiagRun("diag_results", "maxpressure_follow_keep_s0", "maxpressure", "follow", 0, keep=True))
    for method in learned:
        runs.append(DiagRun("diag_results", f"{method}_always_clip3_s0", method, "always", 0, clip=3.0))
        runs.append(DiagRun("diag_results", f"{method}_follow_clip3_s0", method, "follow", 0, clip=3.0))
        runs.append(DiagRun("diag_results", f"{method}_follow_clip40_s0", method, "follow", 0, clip=40.0))
        runs.append(DiagRun("diag_results", f"{method}_follow_keep_s0", method, "follow", 0, keep=True))
        for s in range(3):
            runs.append(DiagRun("diag_results", f"{method}_always_keep_s{s}", method, "always", s, keep=True))
            runs.append(DiagRun("diag_results", f"{method}_follow_keep_clip3_s{s}", method, "follow", s, keep=True, clip=3.0))
    runs.append(DiagRun("diag_results", "twohop_follow_no2hop_s0", "twohop", "follow", 0, no2hop=True))
    for s in range(3):
        runs.append(
            DiagRun("diag_results", f"twohop_follow_keep_clip3_no2hop_s{s}", "twohop", "follow", s, keep=True, clip=3.0, no2hop=True)
        )

    # 다른 맵(뉴욕)에서 학습한 모델
    for model, family in MODEL_FAMILY.items():
        method = "colight" if family == "colight" else "twohop"
        for train_seed in (0, 1):
            for s in range(3):
                runs.append(
                    DiagRun(
                        "ny_trained_gangnam",
                        f"ny_{model}_t{train_seed}_always_s{s}",
                        method,
                        "always",
                        s,
                        weights=f"{weights_dir(root, 'ny28x7', family, train_seed)}/best.pt",
                        trained_on="ny28x7",
                        train_seed=train_seed,
                    )
                )
    # MaxPressure의 판단 간격. 20초(기본)는 diag_results에도 있는 실행이다
    for s in range(3):
        runs.append(DiagRun("mp_interval_gangnam", f"maxpressure_always_s{s}", "maxpressure", "always", s, weights="team_6x6_seed0"))
    for interval in (10, 15, 5):
        for s in range(3):
            runs.append(
                DiagRun(
                    "mp_interval_gangnam",
                    f"maxpressure_always_s{s}_mp{interval}",
                    "maxpressure",
                    "always",
                    s,
                    weights="team_6x6_seed0",
                    mp_interval=interval,
                )
            )
    # 신호 기록을 남긴 실행과, 가중치 경로를 직접 준 확인용 실행(둘 다 colight_always_s0과 같은 조건)
    runs.append(DiagRun("phaseops", "phaseops_colight_always_s0", "colight", "always", 0, weights="team_6x6_seed0", with_phase_log=True))
    runs.append(
        DiagRun(
            "sanity_check", "sanity_colight_always_s0", "colight", "always", 0, weights=f"{weights_dir(root, '6x6', 'colight', 0)}/best.pt"
        )
    )
    return runs


def _phase_log(rng: np.random.Generator, signals: list[Signal]) -> np.ndarray:
    """학습 모델이 5초마다 고른 신호 번호(결정 × 교차로). 한 신호를 몇 번 이어서 켠 뒤 다른 신호로 넘어간다."""
    log = np.zeros((N_DECISIONS, len(signals)), dtype=np.int64)
    for j, signal in enumerate(signals):
        phase = int(rng.integers(signal.n_phases))
        step = 0
        while step < N_DECISIONS:
            hold = 2 + int(rng.geometric(0.22))
            log[step : step + hold, j] = phase
            step += hold
            if rng.random() < 0.7:
                phase = (phase + 1) % signal.n_phases
            else:
                phase = int((phase + 1 + rng.integers(signal.n_phases - 1)) % signal.n_phases)
    return log


def _phase_stats(log: np.ndarray, signals: list[Signal]) -> tuple[list[dict[str, float]], list[int]]:
    """신호 기록에서 신호 번호별 사용 비중(합 1)과, 한 신호를 가장 오래 유지한 시간(초)."""
    shares, holds = [], []
    for j, signal in enumerate(signals):
        column = log[:, j]
        values = [round(float(np.mean(column == phase)), 3) for phase in range(signal.n_phases)]
        values[int(np.argmax(values))] = round(values[int(np.argmax(values))] + (1.0 - sum(values)), 3)  # 반올림한 합을 1로 맞춘다
        shares.append({str(phase): value for phase, value in enumerate(values)})
        switches = np.flatnonzero(np.diff(column) != 0)
        edges = np.concatenate(([-1], switches, [len(column) - 1]))
        holds.append(int(np.diff(edges).max()) * 5)
    return shares, holds


def _simulate(seed: int, run: DiagRun, signals: list[Signal]) -> tuple[dict[str, object], dict[str, object]]:
    """실행 하나의 결과표 줄(결과 열)과 상세."""
    rng = rng_for(seed, "gangnam", *run.condition)
    family = METHOD_FAMILY[run.method]
    total = DEMAND_BASE[REAL_MAP]
    factor = FAMILY_FACTOR[family] * UTURN_FACTOR[run.uturn]
    if run.learned:
        factor *= OTHER_MAP_FACTOR * (1.4 if run.trained_on != "6x6" else 1.0)
        factor *= (1.05 if run.keep else 1.0) * (0.97 if run.clip == 3.0 else 1.0) * (1.02 if run.no2hop else 1.0)
    else:
        factor *= MP_INTERVAL_FACTOR[run.mp_interval] * (1.03 if run.keep else 1.0)
    mean_wait = round(BASE_WAIT_S[REAL_MAP] * factor * float(rng.lognormal(0, 0.04)), 3)
    result = outcome(rng, map_key=REAL_MAP, total=total, mean_wait=mean_wait)

    # 유턴 차량과 그 밖의 차량. 환경 규칙(env)에서는 유턴 신호가 열리지 않아 유턴 차량이 도착하지 못한다.
    uturn_total = round(total * UTURN_SHARE)
    uturn_in = uturn_total - round(int(result["not_inserted"]) * UTURN_SHARE)
    other_in = int(result["inserted"]) - uturn_in
    uturn_done = 0 if run.uturn == "env" else min(uturn_in, int(uturn_in * (int(result["finished"]) / int(result["inserted"]) - 0.02)))
    other_done = min(other_in, max(0, int(result["finished"]) - uturn_done))

    # 1분마다 교차로별로 멈춰 있던 차량. 환경 규칙에서는 시간이 갈수록 쌓인다.
    n_snapshots = 60 if run.learned else 61
    busy = rng_for(seed, "gangnam-busy").lognormal(0, 0.5, size=len(signals))  # 교차로마다의 붐빔(실행과 무관하게 같다)
    busy = busy / busy.sum()
    halts, uturn_halts = [], []
    for n in range(n_snapshots):
        progress = n / (n_snapshots - 1)
        level = min(0.6 * total, 0.18 * mean_wait * ((0.35 + 1.3 * progress) if run.uturn == "env" else 1.0))
        row = rng.poisson(level * busy)
        halts.append([int(v) for v in row])
        uturn_halts.append(int(rng.binomial(int(row.sum()), 0.35 if run.uturn == "env" else 0.1)))

    detail: dict[str, object] = {
        "lights": [signal.tl_id for signal in signals],
        "phase_names": [signal.phase_names for signal in signals],
    }
    max_input = ""
    if run.learned:
        log = _phase_log(rng, signals)
        shares, holds = _phase_stats(log, signals)
        detail["phase_share"] = shares
        detail["longest_hold_s"] = holds
        if run.with_phase_log:
            detail["phase_log"] = [[int(v) for v in step] for step in log]
        raw_input = float(rng.uniform(5, 25)) * (3.0 if run.uturn == "env" else 1.0)
        max_input = f"{min(raw_input, run.clip) if run.clip else raw_input:.1f}"
    detail["halt_by_light"] = halts
    detail["halt_uturn_lanes"] = uturn_halts

    columns = {
        "waiting": mean_wait,
        "speed": result["speed_kmh"],
        "finished": uturn_done + other_done,
        "vehicles": result["inserted"],
        "not_inserted": result["not_inserted"],
        "ut_fin": f"{uturn_done}/{uturn_in}",
        "other_fin": f"{other_done}/{other_in}",
        "halt_end": sum(halts[-1]),
        "halt_ut_end": uturn_halts[-1],
        "qmax": max_input,
        "sec": round(float(rng.uniform(4, 22)), 1),
    }
    return columns, detail


def write_gangnam(root: Path, seed: int, signals: list[Signal]) -> int:
    """결과표 5개와 실행마다의 상세를 쓴다. 실행(tag) 수를 돌려준다."""
    ordered = sorted(signals, key=lambda signal: signal.tl_id)  # 상세의 교차로 순서는 이름순
    four_phase = sum(signal.n_phases == 4 for signal in ordered)
    tables: dict[str, list[dict[str, object]]] = {}
    tags: set[str] = set()
    for run in diag_runs(root):
        columns, detail = _simulate(seed, run, ordered)
        if run.with_phase_log or run.tag not in tags:
            write_json(root / GANGNAM_DIR / f"diag_{run.tag}.json", detail)
        tags.add(run.tag)
        tables.setdefault(run.table, []).append(
            {
                "tag": run.tag,
                "method": run.method,
                "weights": run.weights,
                "route": "seed_0001.rou.xml",
                "uturn": run.uturn,
                "keep": str(run.keep),
                "clip": "" if run.clip is None else f"{run.clip:.1f}",
                "no2hop": str(run.no2hop),
                "seed": run.sumo_seed,
                "phases4": four_phase,
                **columns,
            }
        )
    for table, rows in tables.items():
        header = HEADER_PLAIN if table == "diag_results" else HEADER_WITH_WEIGHTS
        write_csv(root / GANGNAM_DIR / f"{table}.csv", header, [{column: row[column] for column in header} for row in rows])
    return len(tags)
