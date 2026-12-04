"""검사 공통 준비물.

통합 검사는 실제 PostgreSQL에 일회용 데이터베이스를 만들어 돌린다(끝나면 지운다).
PostgreSQL에 연결할 수 없으면 통합 검사만 건너뛴다.
"""

from __future__ import annotations

import dataclasses
import json
import os
import uuid
from pathlib import Path

import numpy as np
import psycopg
import pytest
from psycopg import sql

from ingest.db import connect
from ingest.migrate import migrate
from ingest.settings import PROJECT_ROOT, Settings, read_env_file

RUNS_HEADER = (
    "method,name,train_seed,round,demand,offset_seed,checkpoint,avg_waiting_time_s,avg_travel_speed_kmh,"
    "paper_travel_time_s,avg_travel_time_s,vehicles_inserted,vehicles_finished,vehicles_not_inserted"
)

NET_XML = """<?xml version="1.0" encoding="UTF-8"?>
<!-- 주석에 적힌 경로는 읽지 않는다: C:/Users/someone/net.net.xml -->
<net version="1.20">
    <edge id=":J_0" function="internal"><lane id=":J_0_0" index="0" speed="13.89" length="9.0"/></edge>
    <edge id="in_w" from="W" to="J"><lane id="in_w_0" index="0" speed="13.89" length="100.0"/>
        <lane id="in_w_1" index="1" speed="13.89" length="100.0"/></edge>
    <edge id="in_s" from="S" to="J"><lane id="in_s_0" index="0" speed="13.89" length="50.5"/></edge>
    <edge id="out_e" from="J" to="E"><lane id="out_e_0" index="0" speed="13.89" length="100.0"/></edge>
    <tlLogic id="J" type="static" programID="0" offset="0"><phase duration="30" state="GGr"/></tlLogic>
    <junction id="J" type="traffic_light" x="0" y="0"/>
    <junction id="W" type="dead_end" x="-100" y="0"/>
    <connection from="in_w" to="out_e" fromLane="0" toLane="0" tl="J" linkIndex="0" dir="s" state="O"/>
    <connection from="in_w" to="out_e" fromLane="1" toLane="0" tl="J" linkIndex="1" dir="s" state="O"/>
    <connection from="in_s" to="out_e" fromLane="0" toLane="0" tl="J" linkIndex="2" dir="r" state="o"/>
    <connection from="in_w" to="out_e" fromLane="0" toLane="0" via=":J_0_0" dir="s" state="M"/>
</net>
"""


def write_source_tree(root: Path) -> Path:
    """SOURCES의 glob 무늬에 맞는 작은 원본 폴더를 만든다. 종류마다 파일 하나씩."""
    eval_dir = root / "team_eval/run_team/eval/6x6"
    (eval_dir / "waiting/fixed").mkdir(parents=True)
    (eval_dir / "runs.csv").write_text(
        RUNS_HEADER + "\n"
        f"fixed,Fixed-time,,,seed_0001,1,,120.5,20.1,300.0,310.0,3,2,0\n"
        f"colight_valid_best,CoLight,0,83,seed_0001,,{root}/team_eval/run_team/weights/average_queue/seed0/best.pt,"
        "39.0,30.2,200.0,210.0,3,3,0\n",
        encoding="utf-8",
    )
    (eval_dir / "summary.json").write_text(
        json.dumps(
            {
                "summary": {"fixed": {"name": "Fixed-time", "episodes": 1, "avg_waiting_time_s": 120.5}},
                "made_by": "/home/someone/code/evaluate.py",
            }
        ),
        encoding="utf-8",
    )
    np.save(eval_dir / "waiting/fixed/seed_0001_offset1.npy", np.array([0.0, 120.5, 241.0], dtype=np.float32))

    gangnam = root / "team_eval/final/repro_gangnam"
    gangnam.mkdir(parents=True)
    (gangnam / "diag_results.csv").write_text("tag,method,uturn,waiting\nmaxpressure_env_s0,maxpressure,env,1066.0\n", encoding="utf-8")
    (gangnam / "diag_maxpressure_env_s0.json").write_text(
        json.dumps({"lights": ["A", "B"], "halt_by_light": [[1, 2], [3, 4]], "bad_number": float("nan")}),
        encoding="utf-8",
    )

    train = root / "team_eval/run_team/runs/average_queue/seed0"
    train.mkdir(parents=True)
    (train / "run.json").write_text(json.dumps({"model": "average_queue", "seed": 0, "rounds": 2}), encoding="utf-8")
    (train / "log.json").write_text(
        json.dumps([{"round": 0, "valid": {"wait": 50.0}}, {"round": 1, "valid": {"wait": 45.0}}]), encoding="utf-8"
    )

    api = root / "realmap/api_raw"
    api.mkdir(parents=True)
    (api / "rec_20261126.jsonl").write_text(
        json.dumps({"fetch_ms": 1795000000000, "rows": [{"itstId": "1", "ntStsgStatNm": "stop-And-Remain"}]}) + "\n"
        "\n" + json.dumps({"fetch_ms": 1795000002000, "rows": [{"itstId": "1"}, {"itstId": "2"}]}) + "\n",
        encoding="utf-8",
    )
    (api / "crossroad_map.json").write_text(
        json.dumps([{"itstId": "1", "itstNm": "가"}, {"itstId": "2", "itstNm": "나"}]), encoding="utf-8"
    )
    (root / "realmap/realmap_1_tl_links_matched.csv").write_text("tl,itstId,api_dir\nA,1,nt\n", encoding="utf-8")

    scenario = root / "team_eval/run_team/scenario/6x6"
    scenario.mkdir(parents=True)
    (scenario / "net.net.xml").write_text(NET_XML, encoding="utf-8")
    return root


@pytest.fixture
def source_root(tmp_path: Path) -> Path:
    return write_source_tree(tmp_path / "source")


def _server_settings() -> Settings | None:
    values = read_env_file(PROJECT_ROOT / ".env")
    values.update({k: v for k, v in os.environ.items() if k.startswith("POSTGRES_")})
    if not all(values.get(k) for k in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB")):
        return None
    return Settings(
        pg_host=values.get("POSTGRES_HOST", "127.0.0.1"),
        pg_port=int(values.get("POSTGRES_PORT", "5432")),
        pg_user=values["POSTGRES_USER"],
        pg_password=values["POSTGRES_PASSWORD"],
        pg_db=values["POSTGRES_DB"],
        source_root=PROJECT_ROOT,
    )


@pytest.fixture(scope="session")
def test_database():
    """표 정의만 적용한 빈 일회용 데이터베이스의 설정. 검사가 끝나면 데이터베이스를 지운다."""
    server = _server_settings()
    if server is None:
        pytest.skip("PostgreSQL 설정(.env)이 없습니다")
    try:
        admin = connect(server)
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL에 연결할 수 없습니다: {exc}")
    name = f"signal_dw_test_{uuid.uuid4().hex[:10]}"
    admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    settings = dataclasses.replace(server, pg_db=name)
    try:
        with connect(settings) as conn:
            migrate(conn)
        yield settings
    finally:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
        admin.close()


@pytest.fixture
def conn(test_database: Settings):
    """검사 하나가 쓰는 연결. 검사마다 적재 이력과 raw를 비운 상태에서 시작한다."""
    with connect(test_database) as connection:
        connection.execute("TRUNCATE ops.load_file, ops.load_batch RESTART IDENTITY CASCADE")
        yield connection
