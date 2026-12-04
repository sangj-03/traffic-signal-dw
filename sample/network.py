"""격자 도로망(net.net.xml)을 만든다.

적재기(ingest.sources.summarize_net)가 읽는 요소만 담는다: 도로 · 차로 · 교차로 · 신호 · 신호가 제어하는 연결.
차로의 모양(좌표)이 없어서 SUMO로 돌릴 수 있는 완전한 도로망은 아니다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable
from xml.sax.saxutils import quoteattr

from .world import LEGS

# 진입로(leg)에서 나가는 쪽: 직진은 맞은편, 우회전 · 좌회전은 우측통행 기준
_STRAIGHT = {"N": "S", "E": "W", "S": "N", "W": "E"}
_RIGHT = {"N": "W", "E": "N", "S": "E", "W": "S"}
_LEFT = {"N": "E", "E": "S", "S": "W", "W": "N"}
_AXIS = {"N": "NS", "S": "NS", "E": "WE", "W": "WE"}


@dataclass(frozen=True)
class Approach:
    """신호 교차로의 진입로 1개와 그 차로가 쓰는 신호 연결 번호."""

    in_edge: str
    straight_links: tuple[int, ...]
    straight_lanes: tuple[int, ...]
    straight_to: str
    left_links: tuple[int, ...]
    left_lanes: tuple[int, ...]
    left_to: str


@dataclass
class Network:
    xml: str
    signal_ids: list[str]
    approaches: dict[tuple[str, str], Approach] = field(default_factory=dict)   # (신호 이름, 진입로) → 진입로


def build_grid(
    rows: int,
    cols: int,
    *,
    spacing_m: float,
    lanes: int,
    junction_id: Callable[[int, int], str] = lambda r, c: f"J_{r + 1}_{c + 1}",
    left_allowed: Callable[[int, int, str], bool] = lambda r, c, leg: True,
    speed_we: str = "13.89",
    speed_ns: str = "13.89",
    title: str = "",
) -> Network:
    """행 × 열 격자. 모든 격자점이 신호 교차로이고, 가장자리 바깥에는 막다른 끝점이 하나씩 붙는다."""

    def neighbor(r: int, c: int, leg: str) -> str:
        dr, dc = {"N": (-1, 0), "E": (0, 1), "S": (1, 0), "W": (0, -1)}[leg]
        nr, nc = r + dr, c + dc
        if 0 <= nr < rows and 0 <= nc < cols:
            return junction_id(nr, nc)
        return f"end_{leg}_{(c if leg in 'NS' else r) + 1}"

    def edge_id(start: str, end: str) -> str:
        return f"{start}__{end}"

    edges: list[str] = []
    junctions: list[str] = []
    logics: list[str] = []
    connections: list[str] = []
    network = Network(xml="", signal_ids=[])
    seen_ends: set[str] = set()

    def add_edge(start: str, end: str, leg: str) -> None:
        speed = speed_ns if leg in "NS" else speed_we
        lane_xml = "".join(
            f'<lane id={quoteattr(f"{edge_id(start, end)}_{i}")} index="{i}" speed="{speed}" length="{spacing_m:.2f}"/>'
            for i in range(lanes)
        )
        edges.append(f'    <edge id={quoteattr(edge_id(start, end))} from={quoteattr(start)} to={quoteattr(end)} priority="1">{lane_xml}</edge>')

    for r in range(rows):
        for c in range(cols):
            here = junction_id(r, c)
            network.signal_ids.append(here)
            junctions.append(f'    <junction id={quoteattr(here)} type="traffic_light" x="{c * spacing_m:.2f}" y="{-r * spacing_m:.2f}"/>')
            # 교차로 안쪽의 내부 도로. 적재기는 function="internal"인 도로를 세지 않는다.
            edges.append(
                f'    <edge id={quoteattr(f":{here}_0")} function="internal">'
                f'<lane id={quoteattr(f":{here}_0_0")} index="0" speed="{speed_we}" length="9.00"/></edge>'
            )
            links: list[tuple[str, str]] = []   # (진입로, 동작) — 순서가 곧 신호 연결 번호다
            for leg in LEGS:
                other = neighbor(r, c, leg)
                add_edge(other, here, leg)          # 들어오는 도로
                if other.startswith("end_"):
                    add_edge(here, other, leg)      # 바깥으로 나가는 도로(안쪽 이웃 사이의 도로는 이웃이 만든다)
                    if other not in seen_ends:
                        seen_ends.add(other)
                        dr, dc = {"N": (-1, 0), "E": (0, 1), "S": (1, 0), "W": (0, -1)}[leg]
                        junctions.append(
                            f'    <junction id={quoteattr(other)} type="dead_end" '
                            f'x="{(c + dc) * spacing_m:.2f}" y="{-(r + dr) * spacing_m:.2f}"/>'
                        )
                in_edge = edge_id(other, here)
                with_left = left_allowed(r, c, leg)
                # 차로 0: 우회전 + 직진, 가운데 차로: 직진, 맨 안쪽 차로: 좌회전(좌회전이 없으면 직진)
                straight_lanes = tuple(range(lanes - 1)) if with_left else tuple(range(lanes))
                moves = [("r", 0, _RIGHT[leg])] + [("s", lane, _STRAIGHT[leg]) for lane in straight_lanes]
                if with_left:
                    moves.append(("l", lanes - 1, _LEFT[leg]))
                straight_links: list[int] = []
                left_links: list[int] = []
                for direction, lane, out_leg in moves:
                    link_index = len(links)
                    links.append((leg, direction))
                    out_edge = edge_id(here, neighbor(r, c, out_leg))
                    connections.append(
                        f'    <connection from={quoteattr(in_edge)} to={quoteattr(out_edge)} fromLane="{lane}" '
                        f'toLane="{min(lane, lanes - 1)}" tl={quoteattr(here)} linkIndex="{link_index}" dir="{direction}" state="o"/>'
                    )
                    if direction == "s":
                        straight_links.append(link_index)
                    elif direction == "l":
                        left_links.append(link_index)
                network.approaches[(here, leg)] = Approach(
                    in_edge=in_edge,
                    straight_links=tuple(straight_links),
                    straight_lanes=straight_lanes,
                    straight_to=edge_id(here, neighbor(r, c, _STRAIGHT[leg])),
                    left_links=tuple(left_links),
                    left_lanes=(lanes - 1,) if with_left else (),
                    left_to=edge_id(here, neighbor(r, c, _LEFT[leg])) if with_left else "",
                )
            logics.append(_tl_logic(here, links))

    header = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f"<!-- 예시 자료({title or f'{rows}x{cols}'}): 지어낸 격자 도로망이다. 적재기가 읽는 요소만 담았고 SUMO로 돌릴 수는 없다. -->\n"
        '<net version="1.20">\n'
    )
    network.xml = header + "\n".join(edges + logics + junctions + connections) + "\n</net>\n"
    return network


def _tl_logic(tl_id: str, links: list[tuple[str, str]]) -> str:
    """신호 프로그램: 동서 직진 → 남북 직진 → 동서 좌회전 → 남북 좌회전(있을 때만), 사이마다 황색."""
    phases = []
    for axis, kind in (("WE", "through"), ("NS", "through"), ("WE", "left"), ("NS", "left")):
        on = [
            _AXIS[leg] == axis and (direction == "l") == (kind == "left")
            for leg, direction in links
        ]
        if not any(on):
            continue
        phases.append(f'<phase duration="30" state="{"".join("G" if lit else "r" for lit in on)}"/>')
        phases.append(f'<phase duration="3" state="{"".join("y" if lit else "r" for lit in on)}"/>')
    return f'    <tlLogic id={quoteattr(tl_id)} type="static" programID="0" offset="0">{"".join(phases)}</tlLogic>'
