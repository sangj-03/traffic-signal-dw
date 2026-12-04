"""실험 쪽 예시 자료: 학습 기록, 평가 결과(결과표 · 요약 · 차량별 대기시간).

수치는 아래의 지어낸 규칙에서 나온다(맵마다의 기본 대기시간 × 방식별 배수 × 교통량 × 잡음).
실제 실험 결과와 관계가 없고, 방식 사이의 순서도 의미가 없다.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np

from .world import REAL_MAP, read_seed, rng_for

# ───────── 지어낸 규칙 ─────────
BASE_WAIT_S = {"6x6": 60.0, "12x12": 85.0, "hz4x4": 45.0, "jinan3x4": 55.0, "ny16x3": 110.0, "ny28x7": 150.0, REAL_MAP: 70.0}
FAMILY_FACTOR = {"fixed_time": 1.9, "observed_program": 1.6, "max_pressure": 1.0, "colight": 0.72, "twohop_colight": 0.78}
MP_INTERVAL_FACTOR = {5: 0.82, 10: 0.86, 15: 0.93, 20: 1.0}
OTHER_MAP_FACTOR = 1.25  # 다른 맵에서 학습한 모델을 옮겨 쓸 때
ENV_UTURN_FACTOR = 9.0  # 실제 도로망 자리: 유턴 연결이 항상 적색인 환경 규칙
DEMAND_BASE = {"6x6": 400, "12x12": 900, "hz4x4": 280, "jinan3x4": 330, "ny16x3": 260, "ny28x7": 800, REAL_MAP: 360}
FREE_TRAVEL_S = {"6x6": 150.0, "12x12": 260.0, "hz4x4": 190.0, "jinan3x4": 170.0, "ny16x3": 210.0, "ny28x7": 330.0, REAL_MAP: 140.0}
REAL_DEMAND_SETS = {"hz4x4": 3, "jinan3x4": 3, "ny16x3": 1, "ny28x7": 2}
RANDOM_DEMAND_SETS = 10

MODEL_FAMILY = {"average_queue": "colight", "ave_twohop": "twohop_colight"}
FAMILY_MODEL = {family: model for model, family in MODEL_FAMILY.items()}
# 학습 실행: (묶음, 학습한 맵, 학습 시드들)
TRAIN_SUITES = (("run_team", "6x6", (0,)), ("run_ny", "ny28x7", (0, 1)))
TRAIN_ROUNDS = 40
METHOD_LABEL = {
    "fixed_time": "Fixed-time",
    "observed_program": "Observed signal program",
    "max_pressure": "MaxPressure",
    "colight": "CoLight (valid-best round per seed)",
    "twohop_colight": "2-hop CoLight (valid-best round per seed)",
}

RUNS_HEADER = (
    "method",
    "name",
    "train_seed",
    "round",
    "demand",
    "offset_seed",
    "checkpoint",
    "avg_waiting_time_s",
    "avg_travel_speed_kmh",
    "paper_travel_time_s",
    "avg_travel_time_s",
    "vehicles_inserted",
    "vehicles_finished",
    "vehicles_not_inserted",
)


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")


def write_csv(path: Path, header: tuple[str, ...], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def suite_of(trained_on_map: str) -> str:
    return next(suite for suite, map_key, _ in TRAIN_SUITES if map_key == trained_on_map)


def weights_dir(root: Path, trained_on_map: str, family: str, train_seed: int) -> str:
    """가중치 폴더의 절대 경로. 원본처럼 절대 경로로 적어 두면 적재기가 상대 경로로 바꾼다."""
    return f"{root.as_posix()}/team_eval/{suite_of(trained_on_map)}/weights/{FAMILY_MODEL[family]}/seed{train_seed}"


def demand_names(map_key: str, demand_kind: str) -> list[str]:
    if demand_kind == "random":
        return [f"seed_{1001 + i}" for i in range(RANDOM_DEMAND_SETS)]
    if demand_kind == "real":
        return [f"seed_{1 + i:04d}" for i in range(REAL_DEMAND_SETS.get(map_key, 2))]
    return ["seed_0001"]


def demand_total(seed: int, map_key: str, demand_kind: str, demand_name: str) -> int:
    """교통량 세트의 전체 차량 수. 같은 세트는 어느 평가 묶음에서 쓰든 같은 값이다."""
    base = DEMAND_BASE[map_key]
    if demand_kind == "team":
        return base
    spread, level = (0.12, 1.0) if demand_kind == "random" else (0.18, 1.1)
    rng = rng_for(seed, "demand", map_key, demand_kind, demand_name)
    return int(round(base * level * (1 + rng.uniform(-spread, spread))))


def outcome(rng: np.random.Generator, *, map_key: str, total: int, mean_wait: float) -> dict[str, float | int]:
    """평균 대기시간이 정해졌을 때의 나머지 결과(들어온 · 도착한 차량, 속도, 통행시간)."""
    not_inserted = int(total * min(0.15, max(0.0, (mean_wait - 300.0) / 6000.0)))
    inserted = total - not_inserted
    finished_share = min(0.985, max(0.2, 0.985 - mean_wait / 1500.0 + rng.normal(0, 0.01)))
    return {
        "inserted": inserted,
        "not_inserted": not_inserted,
        "finished": min(inserted, int(inserted * finished_share)),
        "speed_kmh": round(42.0 / (1.0 + mean_wait / 140.0) * float(rng.lognormal(0, 0.02)), 4),
        "travel_time_s": round(FREE_TRAVEL_S[map_key] + 1.15 * mean_wait, 3),
    }


# ───────── 학습 ─────────


def write_training(root: Path, seed: int) -> dict[tuple[str, str, int], int]:
    """학습 설정(run.json)과 라운드 기록(log.json). (학습한 맵, 계열, 시드) → 고른 라운드를 돌려준다."""
    grid = {row["map_key"]: int(row["grid_rows"]) * int(row["grid_cols"]) for row in read_seed("map_catalog")}
    selected: dict[tuple[str, str, int], int] = {}
    started_day = 10
    for suite, map_key, train_seeds in TRAIN_SUITES:
        for model, family in MODEL_FAMILY.items():
            for train_seed in train_seeds:
                rng = rng_for(seed, "train", suite, model, train_seed)
                floor_wait = BASE_WAIT_S[map_key] * FAMILY_FACTOR[family] * 1.05
                total = int(DEMAND_BASE[map_key] * 1.05)
                rounds = []
                best = math.inf
                for round_no in range(TRAIN_ROUNDS):
                    wait = round(floor_wait * (1 + 11 * math.exp(-round_no / (TRAIN_ROUNDS / 6))) * float(rng.lognormal(0, 0.07)), 3)
                    if wait == best:  # 가장 낮은 값이 둘이 되지 않게 한다(고른 라운드가 하나로 정해지게)
                        wait = round(wait + 0.001, 3)
                    result = outcome(rng, map_key=map_key, total=total, mean_wait=wait)
                    rounds.append(
                        {
                            "round": round_no,
                            "model": model,
                            "epsilon": round(max(0.05, 0.8 * 0.93**round_no), 4),
                            "train_travel_time": round(result["travel_time_s"] * float(rng.lognormal(0.05, 0.05)), 6),
                            "val_loss": float(rng.lognormal(-6.5, 0.4)),
                            "epochs": int(rng.integers(60, 101)),
                            "memory": min(12000, 1440 * (round_no + 1)),
                            "seconds": round(float(rng.uniform(18, 30)) * grid[map_key] / 36, 1),
                            "train_demands": " ".join(f"seed_{int(n):04d}" for n in rng.choice(np.arange(1, 41), size=2, replace=False)),
                            "test_demand": "seed_0901",
                            "test_travel_time": result["travel_time_s"],
                            "test_reward": round(-9.0 * wait, 6),
                            "test_vehicles": result["inserted"],
                            "test_finished": result["finished"],
                            "test_avg_waiting_time_s": wait,
                            "test_avg_travel_speed_kmh": result["speed_kmh"],
                            "test_avg_travel_time_s": result["travel_time_s"],
                            "test_paper_travel_time_s": round(result["travel_time_s"] - 0.1 * FREE_TRAVEL_S[map_key], 3),
                            "test_vehicles_not_inserted": result["not_inserted"],
                            "best_so_far": wait < best,
                        }
                    )
                    best = min(best, wait)
                selected[(map_key, family, train_seed)] = min(rounds, key=lambda r: (r["test_avg_waiting_time_s"], r["round"]))["round"]
                run_dir = root / f"team_eval/{suite}/runs/{model}/seed{train_seed}"
                scenario = f"{root.as_posix()}/team_eval/{suite}/scenario/{map_key}"
                write_json(
                    run_dir / "run.json",
                    {
                        "model": model,
                        "seed": train_seed,
                        "weights_dir": weights_dir(root, map_key, family, train_seed),
                        "sumocfg": f"{scenario}/{map_key}.sumocfg",
                        "demand_dir": f"{scenario}/random_demand",
                        "phases": "paper",
                        "adjacency": "hop",
                        "delta_time": 5,
                        "yellow_time": 3,
                        "lock_steps": 1,
                        "max_lane_num": 4,
                        "episode_length": 3600,
                        "generators": 2,
                        "rounds": TRAIN_ROUNDS,
                        "keep_rounds": 0,
                        "n_heads": 4,
                        "num_agents": grid[map_key],
                        "num_actions": 4,
                        "feature_dim": 12,
                        "started": f"2026-02-{started_day:02d} 09:30:00",
                    },
                )
                write_json(run_dir / "log.json", rounds)
                started_day += 1
    return selected


# ───────── 평가 ─────────


def vehicle_waits(rng: np.random.Generator, n_vehicles: int, mean_wait: float) -> np.ndarray:
    """차량별 대기시간(초). 한 번도 멈추지 않은 차량이 섞여 있고, 시뮬레이터처럼 1초 단위다."""
    shape = 1.3
    waits = rng.gamma(shape, mean_wait / shape, size=n_vehicles)
    waits[rng.random(n_vehicles) < 0.12] = 0.0
    return np.clip(np.round(waits), 0, 3600).astype(np.float32)


def _methods_of(eval_set_key: str) -> list[str]:
    """평가 묶음마다 돌린 제어 방식(참조 표 controller_catalog의 method_key)."""
    if "/eval_mp/" in eval_set_key:
        return ["maxpressure"]
    if eval_set_key.endswith("_program"):
        return ["teamsignal"]
    if eval_set_key.startswith("run_ny/"):
        return [
            "fixed",
            "maxpressure",
            "colight_ny_trained_valid_best",
            "colight_6x6_trained_valid_best",
            "2_hop_colight_6x6_trained_valid_best",
            "2_hop_colight_ny_trained_valid_best",
        ]
    return ["fixed", "maxpressure", "colight_valid_best", "2_hop_colight_valid_best"]


def write_evaluation(root: Path, seed: int, selected: dict[tuple[str, str, int], int]) -> int:
    """평가 묶음마다 결과표(runs.csv) · 요약(summary.json) · 차량별 대기시간(waiting/*/*.npy). 실행 수를 돌려준다."""
    controllers = {row["method_key"]: row for row in read_seed("controller_catalog")}
    n_runs = 0
    for eval_set in read_seed("eval_set_catalog"):
        key, map_key, demand_kind = eval_set["eval_set_key"], eval_set["map_key"], eval_set["demand_kind"]
        mp_interval = int(eval_set["mp_interval_s"]) if eval_set["mp_interval_s"] else 20
        eval_dir = root / "team_eval" / key
        rows: list[dict[str, object]] = []
        for method_key in _methods_of(key):
            family = controllers[method_key]["family"]
            trained_on = controllers[method_key]["trained_on_map"]
            learned = family in FAMILY_MODEL
            if family == "fixed_time":
                variants = [{"offset_seed": k} for k in (1, 2, 3)]
            elif learned:
                variants = [{"train_seed": s} for s in ((0, 1) if trained_on == "ny28x7" else (0,))]
            else:
                variants = [{}]
            factor = FAMILY_FACTOR[family]
            if family == "max_pressure":
                factor *= MP_INTERVAL_FACTOR[mp_interval]
            if learned and trained_on != map_key:
                factor *= OTHER_MAP_FACTOR
            if map_key == REAL_MAP and family != "observed_program":
                factor *= ENV_UTURN_FACTOR
            for demand_name in demand_names(map_key, demand_kind):
                total = demand_total(seed, map_key, demand_kind, demand_name)
                demand_factor = (total / DEMAND_BASE[map_key]) ** 1.5
                for variant in variants:
                    train_seed = variant.get("train_seed")
                    offset_seed = variant.get("offset_seed")
                    train_round = selected[(trained_on, family, train_seed)] if learned else None
                    rng = rng_for(seed, "eval", key, method_key, demand_name, train_seed, offset_seed)
                    target = BASE_WAIT_S[map_key] * factor * demand_factor * float(rng.lognormal(0, 0.05))
                    if train_seed:
                        target *= 1.04  # 학습 시드마다 조금 다른 모델
                    result = outcome(rng, map_key=map_key, total=total, mean_wait=target)
                    waits = vehicle_waits(rng, int(result["inserted"]), target)
                    mean_wait = round(float(waits.mean(dtype=np.float64)), 3)
                    travel_time = round(FREE_TRAVEL_S[map_key] + 1.15 * mean_wait, 3)

                    suffix = (
                        f"_offset{offset_seed}"
                        if offset_seed is not None
                        else (f"_train{train_seed}_round{train_round}" if learned else "")
                    )
                    waits_path = eval_dir / "waiting" / method_key / f"{demand_name}{suffix}.npy"
                    waits_path.parent.mkdir(parents=True, exist_ok=True)
                    np.save(waits_path, waits)
                    rows.append(
                        {
                            "method": method_key,
                            "name": METHOD_LABEL[family],
                            "train_seed": "" if train_seed is None else train_seed,
                            "round": "" if train_round is None else train_round,
                            "demand": demand_name,
                            "offset_seed": "" if offset_seed is None else offset_seed,
                            "checkpoint": f"{weights_dir(root, trained_on, family, train_seed)}/best.pt" if learned else "",
                            "avg_waiting_time_s": mean_wait,
                            "avg_travel_speed_kmh": result["speed_kmh"],
                            "paper_travel_time_s": round(travel_time - 0.1 * FREE_TRAVEL_S[map_key], 3),
                            "avg_travel_time_s": travel_time,
                            "vehicles_inserted": result["inserted"],
                            "vehicles_finished": result["finished"],
                            "vehicles_not_inserted": result["not_inserted"],
                        }
                    )
        write_csv(eval_dir / "runs.csv", RUNS_HEADER, rows)
        write_json(eval_dir / "summary.json", {"summary": _summarize(rows)})
        n_runs += len(rows)
    return n_runs


def _summarize(rows: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    """평가 코드가 남기는 요약: 방식마다 실행 수와 평균. 창고는 이 값을 다시 계산한 값과 대조한다."""
    summary: dict[str, dict[str, object]] = {}
    for method_key in dict.fromkeys(row["method"] for row in rows):
        mine = [row for row in rows if row["method"] == method_key]
        train_seeds = {row["train_seed"] for row in mine if row["train_seed"] != ""}
        summary[str(method_key)] = {
            "name": mine[0]["name"],
            "episodes": len(mine),
            "demands": len({row["demand"] for row in mine}),
            "train_seeds": len(train_seeds),
            "avg_waiting_time_s": float(np.mean([row["avg_waiting_time_s"] for row in mine])),
            "avg_travel_speed_kmh": float(np.mean([row["avg_travel_speed_kmh"] for row in mine])),
            "avg_travel_time_s": float(np.mean([row["avg_travel_time_s"] for row in mine])),
            "finished_pct": float(np.mean([100.0 * row["vehicles_finished"] / row["vehicles_inserted"] for row in mine])),
            "vehicles_not_inserted": float(np.mean([row["vehicles_not_inserted"] for row in mine])),
        }
    return summary
