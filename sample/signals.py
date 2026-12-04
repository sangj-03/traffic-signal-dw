"""실시간 신호 쪽 예시 자료: 호출 기록(jsonl · jsonl.gz), 교차로 위치 목록, 맵 신호와 API 칸의 짝.

교차로마다 고정 주기 신호 계획을 지어내고, 제어기가 약 2초마다 상태를 보내며 그 메시지가 몇 초 늦게
API에 보인다고 가정해 호출 기록을 만든다. 그래서 실제 기록에서 생기는 일이 그대로 생긴다:
같은 메시지를 다시 받는 호출, 교차로가 빠진 호출, 남은 시간을 모르는 칸, 교차로마다 다른 칸.

신호 계획의 위상은 한국 시간 자정부터 센다. 실제 서울 신호처럼 시간대마다 정해진 계획으로 돌아서,
같은 시각이면 날이 달라도 녹색이 같은 순간에 켜진다(신호 예측 python -m predict가 이것을 맞힌다).
"""

from __future__ import annotations

import gzip
import json
from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from .experiments import write_csv, write_json
from .network import Network
from .world import DIRECTION_DEG, DIRECTION_KO, LEGS, Signal, rng_for

KST = ZoneInfo("Asia/Seoul")
UNKNOWN_DS = 36001  # 남은 시간을 모른다는 뜻의 값(0.1초 단위)
KST_OFFSET_S = 9 * 3600  # 한국 시간 = 협정 세계시 + 9시간
GREEN = "protected-Movement-Allowed"
PERMISSIVE = "permissive-Movement-Allowed"
YELLOW = "protected-clearance"
PERMISSIVE_YELLOW = "permissive-clearance"
RED = "stop-And-Remain"
PEAK_HOURS = {7, 8, 9, 17, 18, 19}
_AXIS = {"N": "NS", "S": "NS", "E": "WE", "W": "WE"}

TL_LINKS_HEADER = (
    "tl_id",
    "itstId",
    "itstNm",
    "match_dist_m",
    "from_edge",
    "approach_from_deg",
    "api_dir",
    "api_dir_ko",
    "angle_diff_deg",
    "movement",
    "linkIndex",
    "from_lanes",
    "to_edges",
    "api_status_field",
    "api_remain_field",
    "api_field_seen",
)


@dataclass(frozen=True)
class Session:
    """끊기지 않고 이어진 수집 한 번."""

    origin: str  # recording(손으로 남긴 기록) · collector(수집기)
    start: datetime
    interval_s: float
    n_fetches: int

    @property
    def rel_path(self) -> str:
        if self.origin == "recording":
            return f"source/realmap/api_raw/rec_{self.start:%m%d_%H%M}.jsonl"
        return f"lake/tdata_signal/dt={self.start:%Y-%m-%d}/rec_{self.start:%H%M%S}.jsonl.gz"


def sessions() -> list[Session]:
    """기록 5번: 손으로 남긴 것 1번(2초 간격), 수집기 4번(3초 간격 · 15분 = 300번).

    3/4 08시는 도중에 끊긴 수집이다. 3/4 08시와 3/5 13시는 앞날의 같은 시간대(3/3 08시 · 13시)가 있어
    신호 예측이 채점된다.
    """
    return [
        Session("recording", datetime(2026, 3, 2, 14, 20, 0, tzinfo=KST), 2.0, 240),
        Session("collector", datetime(2026, 3, 3, 8, 0, 2, tzinfo=KST), 3.0, 300),
        Session("collector", datetime(2026, 3, 3, 13, 0, 1, tzinfo=KST), 3.0, 300),
        Session("collector", datetime(2026, 3, 4, 8, 0, 3, tzinfo=KST), 3.0, 204),
        Session("collector", datetime(2026, 3, 5, 13, 0, 2, tzinfo=KST), 3.0, 300),
    ]


# ───────── 신호 계획 ─────────


@dataclass(frozen=True)
class Plan:
    cycle_s: float
    offset_s: float
    timelines: dict[tuple[str, str], list[tuple[float, float, str]]]  # (방향 코드, 동작) → 한 주기의 (시작, 끝, 상태)


def _fill_red(windows: list[tuple[float, float, str]], cycle_s: float) -> list[tuple[float, float, str]]:
    """겹치지 않는 창(시작, 끝, 상태) 사이를 적색으로 채워 한 주기를 덮는다."""
    timeline: list[tuple[float, float, str]] = []
    cursor = 0.0
    for start, end, status in sorted(windows):
        if start > cursor:
            timeline.append((cursor, start, RED))
        timeline.append((start, end, status))
        cursor = end
    if cursor < cycle_s:
        timeline.append((cursor, cycle_s, RED))
    return timeline


def build_plan(seed: int, signal: Signal, hour: int) -> Plan:
    """교차로의 신호 계획. 순서는 동서 직진 → 동서 좌회전 → 남북 직진 → 남북 좌회전(있을 때만)."""
    rng = rng_for(seed, "plan", signal.itst_id)
    greens = {
        ("WE", "through"): int(rng.integers(38, 56)),
        ("WE", "left"): int(rng.integers(12, 20)),
        ("NS", "through"): int(rng.integers(30, 46)),
        ("NS", "left"): int(rng.integers(12, 18)),
    }
    yellow = 3.0 if rng.random() < 0.5 else 4.0
    offset = float(rng.uniform(0, 60))
    if hour in PEAK_HOURS:  # 붐비는 시간대에는 직진 녹색이 길다
        greens[("WE", "through")] += 12
        greens[("NS", "through")] += 8
    order = [("WE", "through"), ("WE", "left"), ("NS", "through")] + ([("NS", "left")] if signal.ns_left == "protected" else [])
    stage_start: dict[tuple[str, str], float] = {}
    cursor = 0.0
    for stage in order:
        stage_start[stage] = cursor
        cursor += greens[stage] + yellow
    cycle = cursor

    def window(stage: tuple[str, str], go: str, clearance: str) -> list[tuple[float, float, str]]:
        start = stage_start[stage]
        return [(start, start + greens[stage], go), (start + greens[stage], start + greens[stage] + yellow, clearance)]

    timelines: dict[tuple[str, str], list[tuple[float, float, str]]] = {}
    for leg in LEGS:
        code, axis = signal.code(leg), _AXIS[leg]
        other_axis = "NS" if axis == "WE" else "WE"
        timelines[(code, "St")] = _fill_red(window((axis, "through"), GREEN, YELLOW), cycle)
        if signal.has_left(leg):
            if axis == "NS" and signal.ns_left == "permissive":  # 비보호 좌회전: 직진 신호 동안 허용
                timelines[(code, "Lt")] = _fill_red(window((axis, "through"), PERMISSIVE, PERMISSIVE_YELLOW), cycle)
            else:
                timelines[(code, "Lt")] = _fill_red(window((axis, "left"), GREEN, YELLOW), cycle)
        # 이 진입로를 가로지르는 횡단보도는 엇갈리는 축의 직진 신호 동안 열리고, 끝나기 전에 5초 깜빡인다.
        walk_start = stage_start[(other_axis, "through")]
        walk = max(7.0, greens[(other_axis, "through")] - 9.0)
        crossing = [(walk_start, walk_start + walk, PERMISSIVE), (walk_start + walk, walk_start + walk + 5.0, PERMISSIVE_YELLOW)]
        timelines[(code, "Pd")] = _fill_red(crossing, cycle)
        if signal.has_bicycle and leg == "E":
            timelines[(code, "Bc")] = _fill_red(crossing, cycle)
    return Plan(cycle_s=cycle, offset_s=offset, timelines=timelines)


def state_at(timeline: list[tuple[float, float, str]], tau: float) -> tuple[str, float]:
    """주기 안의 시각 tau에서의 상태와, 그 상태가 끝날 때까지 남은 시간(초)."""
    index = min(bisect_right([start for start, _, _ in timeline], tau) - 1, len(timeline) - 1)
    start, end, status = timeline[index]
    remaining = end - tau
    step = (index + 1) % len(timeline)
    while step != index and timeline[step][2] == status:  # 주기 끝에서 처음으로 이어지는 같은 상태
        remaining += timeline[step][1] - timeline[step][0]
        step = (step + 1) % len(timeline)
    return status, remaining


def message(signal: Signal, plan: Plan, sent_s: float, visible_s: float, seq: int) -> dict[str, object]:
    """제어기가 sent_s에 보낸 신호 메시지 1개(API가 돌려주는 꼴)."""
    sent = datetime.fromtimestamp(sent_s, tz=KST)
    sent_utc = sent.astimezone(UTC)
    equipment = f"SMP{signal.itst_id:010d}"
    seconds_of_day = (sent_s + KST_OFFSET_S) % 86400  # 한국 시간 자정부터(서머타임 없음)
    tau = (seconds_of_day - plan.offset_s) % plan.cycle_s
    remains: dict[str, float] = {}
    statuses: dict[str, str] = {}
    for (code, movement), timeline in plan.timelines.items():
        status, remaining = state_at(timeline, tau)
        tenths = float(round(remaining * 10))
        if signal.zero_while_yellow and status in (YELLOW, PERMISSIVE_YELLOW):
            tenths = 0.0
        if signal.hides_red_walk and movement == "Pd" and status == RED:
            tenths = float(UNKNOWN_DS)
        remains[f"{code}{movement}sgRmdrCs"] = tenths
        statuses[f"{code}{movement}sgStatNm"] = status
    minute_of_year = (sent_utc.timetuple().tm_yday - 1) * 1440 + sent_utc.hour * 60 + sent_utc.minute
    return {
        "dataId": f"SPAT-{equipment}-{int(sent_s)}-{seq}",
        "trsmDy": sent.day,
        "trsmUtcTime": float(round(sent_s * 1000)),
        "trsmYear": f"{sent:%Y}",
        "trsmMt": f"{sent:%m}",
        "trsmTm": f"{sent:%H%M%S}",
        "trsmMs": f"{sent.microsecond // 1000:03d}",
        "itstId": str(signal.itst_id),
        "eqmnId": equipment,
        "msgCreatMin": float(minute_of_year),
        "msgCreatDs": float(int((sent_utc.second + sent_utc.microsecond / 1e6) * 10)),
        **remains,
        **statuses,
        "rgtrId": "V2X",
        "regDt": datetime.fromtimestamp(visible_s, tz=UTC).isoformat(timespec="milliseconds"),
    }


def session_lines(seed: int, session: Session, signals: list[Signal]) -> list[str]:
    """기록 구간 하나의 호출 기록. 한 줄 = 호출 1회 {"fetch_ms": …, "rows": [교차로별 메시지]}."""
    rng = rng_for(seed, "session", session.rel_path)
    start_s = session.start.timestamp()
    end_s = start_s + session.interval_s * session.n_fetches + 5
    # 호출 시각: 정해진 간격에 조금씩 늦고, 가끔 응답이 느리다
    fetch_s = start_s + session.interval_s * np.arange(session.n_fetches) + rng.uniform(0, 0.15, session.n_fetches)
    fetch_s = fetch_s + np.where(rng.random(session.n_fetches) < 0.02, rng.uniform(0.5, 1.5, session.n_fetches), 0.0)
    fetch_s = np.round(np.sort(fetch_s), 3)

    feeds = []
    for signal in signals:
        plan = build_plan(seed, signal, session.start.hour)
        n_messages = int((end_s - start_s + 40) / 2.0) + 2
        sent = start_s - 40 + rng.uniform(0, 2.0) + 2.0 * np.arange(n_messages) + rng.normal(0, 0.05, n_messages)
        sent = np.round(np.sort(sent), 3)
        visible = np.maximum.accumulate(sent + rng.uniform(2.5, 5.5, n_messages))  # API에 보이기 시작하는 때
        feeds.append((signal, plan, sent, visible, {}))

    lines = []
    for fetched in fetch_s:
        dropped = int(rng.integers(len(signals))) if rng.random() < 0.007 else -1  # 가끔 교차로 하나가 빠진다
        rows = []
        for position, (signal, plan, sent, visible, cache) in enumerate(feeds):
            latest = int(np.searchsorted(visible, fetched, side="right")) - 1
            if latest < 0 or position == dropped:
                continue
            if latest not in cache:
                cache[latest] = message(signal, plan, float(sent[latest]), float(visible[latest]), latest)
            rows.append(cache[latest])
        lines.append(json.dumps({"fetch_ms": int(round(fetched * 1000)), "rows": rows}, ensure_ascii=False))
    return lines


def write_sessions(out: Path, seed: int, signals: list[Signal]) -> int:
    """기록 구간마다 파일 하나. 수집기 파일은 수집기와 같은 방법으로 압축한다(시각을 넣지 않아 다시 만들어도 같다)."""
    n_fetches = 0
    for session in sessions():
        lines = session_lines(seed, session, signals)
        path = out / session.rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(lines) + "\n"
        if path.suffix == ".gz":
            with path.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as packed:
                packed.write(text.encode("utf-8"))
        else:
            path.write_text(text, encoding="utf-8")
        n_fetches += len(lines)
    return n_fetches


# ───────── API 쪽 참조 파일 ─────────


def write_crossroads(root: Path, seed: int, signals: list[Signal]) -> int:
    """교차로 위치 목록. 맵의 16곳과 그 밖의 교차로가 섞여 있고, 좌표 자릿수가 틀린 곳이 두 곳 있다."""
    rng = rng_for(seed, "crossroads")
    registered = "2026-01-15T09:00:00.000+00:00"
    items = []
    for signal in signals:
        items.append(
            {
                "itstId": str(signal.itst_id),
                "itstNm": signal.name,
                "mapCtptIntLat": round(37.5200 - 0.0040 * signal.row + float(rng.normal(0, 0.0003)), 7),
                "mapCtptIntLot": round(127.0300 + 0.0050 * signal.col + float(rng.normal(0, 0.0003)), 7),
                "laneWidth": int(rng.choice([300, 325, 350])),
                "limitSpedTypeNm": None,
                "limitSped": str(rng.choice(["694", "833", "555, 833"])),
                "itstEngNm": None,
                "rgtrId": "V2X",
                "regDt": registered,
            }
        )
    for n in range(40):
        latitude = round(float(rng.uniform(37.45, 37.65)), 7)
        longitude = round(float(rng.uniform(126.85, 127.15)), 7)
        if n == 11:  # 자릿수가 틀린 좌표(창고는 고쳐 쓰지 않고 빈 값으로 둔다)
            latitude = round(latitude / 100, 7)
        if n == 27:
            longitude = round(longitude / 10, 7)
        items.append(
            {
                "itstId": str(9101 + n),
                "itstNm": f"예시 교차로 {n + 1}",
                "mapCtptIntLat": latitude,
                "mapCtptIntLot": longitude,
                "laneWidth": None if n % 5 == 0 else int(rng.choice([300, 325, 350])),
                "limitSpedTypeNm": None,
                "limitSped": None if n % 4 == 0 else str(rng.choice(["555", "694", "833"])),
                "itstEngNm": None,
                "rgtrId": "V2X",
                "regDt": registered,
            }
        )
    write_json(root / "realmap/api_raw/crossroad_map.json", items)
    return len(items)


def write_tl_links(root: Path, seed: int, signals: list[Signal], network: Network) -> int:
    """맵 신호의 (진입로, 동작)과 API 칸의 짝. 맵의 진입로 각도를 API 방향 코드에 맞춘 결과다."""
    rng = rng_for(seed, "tl_links")
    rows = []
    for signal in signals:
        distance = int(rng.integers(2, 26))
        for leg in LEGS:
            code = signal.code(leg)
            approach = network.approaches[(signal.tl_id, leg)]
            deviation = int(rng.integers(-20, 21))
            moves = [("좌회전", "Lt", approach.left_links, approach.left_lanes, approach.left_to)] if signal.has_left(leg) else []
            moves.append(("직진", "St", approach.straight_links, approach.straight_lanes, approach.straight_to))
            for label, movement, links, lanes, to_edge in moves:
                rows.append(
                    {
                        "tl_id": signal.tl_id,
                        "itstId": signal.itst_id,
                        "itstNm": signal.name,
                        "match_dist_m": distance,
                        "from_edge": approach.in_edge,
                        "approach_from_deg": (DIRECTION_DEG[code] + deviation) % 360,
                        "api_dir": code,
                        "api_dir_ko": DIRECTION_KO[code],
                        "angle_diff_deg": abs(deviation),
                        "movement": label,
                        "linkIndex": " ".join(str(link) for link in links),
                        "from_lanes": " ".join(str(lane) for lane in lanes),
                        "to_edges": to_edge,
                        "api_status_field": f"{code}{movement}sgStatNm",
                        "api_remain_field": f"{code}{movement}sgRmdrCs",
                        "api_field_seen": "Y",
                    }
                )
    write_csv(root / "realmap/realmap_1_tl_links_matched.csv", TL_LINKS_HEADER, rows)
    return len(rows)


def kst(session: Session) -> str:
    """기록 구간의 시작과 끝(한국 시간)을 글로."""
    end = session.start + timedelta(seconds=session.interval_s * session.n_fetches)
    return f"{session.start:%Y-%m-%d %H:%M}~{end:%H:%M}"
