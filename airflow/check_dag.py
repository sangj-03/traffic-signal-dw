"""DAG 불러오기 검사: 운영과 같은 Airflow 이미지 안에서 DAG 폴더를 읽어 보고 약속한 모양인지 확인한다.

    make dag-check     (CI의 dag 작업도 이것을 돌린다)

DB도 네트워크도 없이 돈다(docker run --network none). 확인하는 것:
- 불러오기 오류가 하나도 없다.
- 작업 일곱 개와 그 순서가 그대로다.
- 실행의 성패를 정하는 finish의 규칙이 none_failed다. 기본값(all_success)이면 수집을 건너뛴 순간 finish가 건너뜀으로 끝나,
  뒤에 최신성 확인이 실패해도 실행이 성공으로 남는다(docs/incidents.md 장애 2).
- 모든 작업에 실패 콜백(알림)이 있다.
- 수집 시각표가 collect_times.py의 cron 식과 같고, 놓친 실행을 메우지 않으며, 한 번에 하나만 돈다.
"""

from __future__ import annotations

import sys

DAGS = "/opt/airflow/dags"
sys.path.insert(0, DAGS)  # Airflow가 띄울 때 DAG 폴더를 모듈 경로에 넣는 것과 같게

from airflow.dag_processing.dagbag import DagBag  # noqa: E402
from collect_times import cron_expressions  # noqa: E402

EXPECTED_UPSTREAM = {
    "collect": set(),
    "load": {"collect"},
    "transform": {"load"},
    "check_freshness": {"transform"},
    "predict": {"check_freshness"},
    "forecast": {"predict"},
    "finish": {"collect", "check_freshness", "forecast"},
}


def problems() -> list[str]:
    bag = DagBag(dag_folder=DAGS)
    found = [f"불러오기 오류: {path}\n{error}" for path, error in bag.import_errors.items()]
    if set(bag.dags) != {"signal_pipeline"}:
        return [*found, f"DAG 목록이 다르다: {sorted(bag.dags)}"]
    dag = bag.dags["signal_pipeline"]

    upstream = {task_id: set(task.upstream_task_ids) for task_id, task in dag.task_dict.items()}
    if upstream != EXPECTED_UPSTREAM:
        found.append(f"작업이나 순서가 다르다: {upstream}")
    rule = dag.task_dict["finish"].trigger_rule if "finish" in dag.task_dict else None
    if getattr(rule, "value", rule) != "none_failed":
        found.append(f"finish의 규칙이 none_failed가 아니다: {rule}")
    for task_id, task in sorted(dag.task_dict.items()):
        if not task.on_failure_callback:
            found.append(f"{task_id}에 실패 콜백(알림)이 없다")

    timetable = dag.timetable
    crons = [sub._expression for sub in getattr(timetable, "_timetables", [])]
    if type(timetable).__name__ != "MultipleCronTriggerTimetable" or crons != cron_expressions():
        found.append(f"수집 시각표가 collect_times.py와 다르다: {type(timetable).__name__} {crons}")
    if dag.catchup:
        found.append("catchup이 켜져 있다(놓친 시각은 메우지 않기로 했다)")
    if dag.max_active_runs != 1:
        found.append(f"max_active_runs = {dag.max_active_runs}(하나씩만 돌아야 한다)")
    return found


if __name__ == "__main__":
    issues = problems()
    for issue in issues:
        print(f"문제: {issue}", file=sys.stderr)
    if issues:
        sys.exit(1)
    print(f"DAG 검사 통과: signal_pipeline · 작업 {len(EXPECTED_UPSTREAM)}개 · finish = none_failed · cron 식 {len(cron_expressions())}개")
