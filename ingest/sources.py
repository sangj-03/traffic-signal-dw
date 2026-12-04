"""원본 종류별 적재기.

적재기는 파일 하나를 읽어 raw 표에 넣고 넣은 줄 수를 돌려준다.
값은 해석하지 않고 JSONB로 넣는다. 타입·단위·이름 정리는 dbt의 staging 모델이 맡는다.
"""

from __future__ import annotations

import csv
import gzip
import json
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import psycopg
from psycopg.types.json import Jsonb

Scrub = Callable[[Any], Any]
Loader = Callable[[psycopg.Cursor, int, Path, Scrub], int]


@dataclass(frozen=True)
class Source:
    kind: str  # ops.load_file.source_kind
    patterns: tuple[str, ...]  # SOURCE_ROOT 기준 glob
    loader: Loader
    note: str
    lake_patterns: tuple[str, ...] = ()  # LAKE_ROOT 기준 glob(수집기가 쓴 파일)


# ───────────────────────── 공통 적재기 ─────────────────────────


def csv_rows(table: str) -> Loader:
    """CSV의 한 줄을 payload 하나로 넣는다. 머리글이 열 이름이 된다."""

    def load(cur: psycopg.Cursor, file_id: int, path: Path, scrub: Scrub) -> int:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            rows = [(file_id, i, Jsonb(scrub(row))) for i, row in enumerate(csv.DictReader(fh), start=1)]
        cur.executemany(f"INSERT INTO {table} (file_id, row_no, payload) VALUES (%s, %s, %s)", rows)
        return len(rows)

    return load


def json_document(table: str) -> Loader:
    """JSON 파일 하나를 payload 하나로 넣는다."""

    def load(cur: psycopg.Cursor, file_id: int, path: Path, scrub: Scrub) -> int:
        payload = json.loads(path.read_text(encoding="utf-8"))
        cur.execute(f"INSERT INTO {table} (file_id, payload) VALUES (%s, %s)", (file_id, Jsonb(scrub(payload))))
        return 1

    return load


def json_list(table: str) -> Loader:
    """JSON 배열의 항목 하나를 payload 하나로 넣는다."""

    def load(cur: psycopg.Cursor, file_id: int, path: Path, scrub: Scrub) -> int:
        items = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(items, list):
            raise ValueError("JSON 배열이 아닙니다")
        rows = [(file_id, i, Jsonb(scrub(item))) for i, item in enumerate(items, start=1)]
        cur.executemany(f"INSERT INTO {table} (file_id, row_no, payload) VALUES (%s, %s, %s)", rows)
        return len(rows)

    return load


# ───────────────────────── 전용 적재기 ─────────────────────────


def load_vehicle_waits(cur: psycopg.Cursor, file_id: int, path: Path, scrub: Scrub) -> int:
    """차량별 대기시간 배열(.npy, 1차원 실수)을 배열 한 줄로 넣는다."""
    waits = np.load(path, allow_pickle=False)
    if waits.ndim != 1:
        raise ValueError(f"1차원 배열이 아닙니다: shape={waits.shape}")
    values = [float(x) for x in waits.astype("float32")]
    cur.execute(
        "INSERT INTO raw.team_eval_vehicle_waits (file_id, n_vehicles, waits) VALUES (%s, %s, %s::real[])",
        (file_id, len(values), values),
    )
    return len(values)


def load_signal_fetches(cur: psycopg.Cursor, file_id: int, path: Path, scrub: Scrub) -> int:
    """실시간 신호 기록(jsonl 또는 jsonl.gz). 한 줄 = API 호출 1회, rows = 교차로별 메시지."""
    rows = []
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, start=1):
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            messages = record.get("rows") or []
            rows.append((file_id, line_no, int(record["fetch_ms"]), len(messages), Jsonb(scrub(messages))))
    cur.executemany(
        "INSERT INTO raw.tdata_signal_fetches (file_id, line_no, fetch_ms, n_rows, payload) VALUES (%s, %s, %s, %s, %s)",
        rows,
    )
    return len(rows)


def summarize_net(path: Path) -> dict[str, Any]:
    """SUMO 도로망(net.xml)에서 신호 교차로·도로·차로 수를 센다. 주석과 좌표는 읽지 않는다."""
    junction_types: Counter[str] = Counter()
    tl_ids: set[str] = set()
    tl_links: dict[str, set[str]] = defaultdict(set)  # 신호 → 제어하는 연결(linkIndex)
    tl_in_lanes: dict[str, set[str]] = defaultdict(set)  # 신호 → 진입 차로
    tl_in_edges: dict[str, set[str]] = defaultdict(set)  # 신호 → 진입 도로
    n_edges = n_lanes = 0
    lane_length_m = 0.0
    speeds: Counter[str] = Counter()
    in_normal_edge = False

    for event, elem in ET.iterparse(path, events=("start", "end")):
        tag = elem.tag
        if event == "start":
            if tag == "edge":
                in_normal_edge = elem.get("function", "normal") == "normal"
                if in_normal_edge:
                    n_edges += 1
            elif tag == "lane" and in_normal_edge:
                n_lanes += 1
                lane_length_m += float(elem.get("length", "0") or 0)
                speeds[elem.get("speed", "")] += 1
            elif tag == "junction":
                junction_types[elem.get("type", "")] += 1
            elif tag == "tlLogic":
                tl_ids.add(elem.get("id", ""))
            elif tag == "connection" and elem.get("tl"):
                tl = elem.get("tl", "")
                tl_links[tl].add(elem.get("linkIndex", ""))
                tl_in_edges[tl].add(elem.get("from", ""))
                tl_in_lanes[tl].add(f"{elem.get('from', '')}_{elem.get('fromLane', '')}")
        elif tag == "edge":
            in_normal_edge = False
            elem.clear()

    signals = [
        {"tl_id": tl, "n_links": len(tl_links[tl]), "n_in_edges": len(tl_in_edges[tl]), "n_in_lanes": len(tl_in_lanes[tl])}
        for tl in sorted(tl_ids)
    ]
    return {
        "n_signals": len(tl_ids),
        "n_junctions": sum(junction_types.values()),
        "junction_types": dict(junction_types),
        "n_edges": n_edges,
        "n_lanes": n_lanes,
        "lane_length_m": round(lane_length_m, 1),
        "lane_speeds_mps": dict(speeds),
        "signals": signals,
    }


def load_map_stats(cur: psycopg.Cursor, file_id: int, path: Path, scrub: Scrub) -> int:
    cur.execute("INSERT INTO raw.map_stats (file_id, payload) VALUES (%s, %s)", (file_id, Jsonb(summarize_net(path))))
    return 1


# ───────────────────────── 원본 목록 ─────────────────────────

_EVAL_DIRS = ("team_eval/run_team/eval", "team_eval/run_team/eval_mp", "team_eval/run_ny/eval")
_GANGNAM = "team_eval/final/repro_gangnam"
_TRAIN_DIRS = ("team_eval/run_team/runs", "team_eval/run_ny/runs")

SOURCES: tuple[Source, ...] = (
    Source("team_eval_runs", tuple(f"{d}/*/runs.csv" for d in _EVAL_DIRS), csv_rows("raw.team_eval_runs"), "평가 결과표"),
    Source(
        "team_eval_summaries",
        tuple(f"{d}/*/summary.json" for d in _EVAL_DIRS),
        json_document("raw.team_eval_summaries"),
        "평가 요약(대조용)",
    ),
    Source("team_eval_vehicle_waits", tuple(f"{d}/*/waiting/*/*.npy" for d in _EVAL_DIRS), load_vehicle_waits, "차량별 대기시간"),
    Source(
        "gangnam_diag_runs",
        tuple(
            f"{_GANGNAM}/{name}.csv" for name in ("diag_results", "ny_trained_gangnam", "mp_interval_gangnam", "phaseops", "sanity_check")
        ),
        csv_rows("raw.gangnam_diag_runs"),
        "강남 진단 결과표",
    ),
    Source("gangnam_diag_details", (f"{_GANGNAM}/diag_*.json",), json_document("raw.gangnam_diag_details"), "강남 진단 상세"),
    Source("train_runs", tuple(f"{d}/*/seed*/run.json" for d in _TRAIN_DIRS), json_document("raw.train_runs"), "학습 설정"),
    Source("train_rounds", tuple(f"{d}/*/seed*/log.json" for d in _TRAIN_DIRS), json_list("raw.train_rounds"), "학습 라운드 기록"),
    Source(
        "tdata_signal_fetches",
        ("realmap/api_raw/rec_*.jsonl",),
        load_signal_fetches,
        "실시간 신호 기록",
        lake_patterns=("tdata_signal/dt=*/rec_*.jsonl.gz",),
    ),
    Source("tdata_crossroads", ("realmap/api_raw/crossroad_map.json",), json_list("raw.tdata_crossroads"), "교차로 위치"),
    Source("gangnam_tl_links", ("realmap/realmap_1_tl_links_matched.csv",), csv_rows("raw.gangnam_tl_links"), "강남 신호-API 짝"),
    Source("map_stats", ("team_eval/run_team/scenario/*/net.net.xml",), load_map_stats, "도로망 요약"),
)

SOURCE_KINDS = tuple(source.kind for source in SOURCES)
