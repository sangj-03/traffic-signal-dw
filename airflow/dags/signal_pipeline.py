"""실시간 신호 수집 파이프라인.

    collect ──► load ──► transform ──► check_freshness ──► predict ──► forecast ──► finish
       └─────────────────────────────────────────────────────────────────────────────┘

- **collect**   서울시 실시간 신호 API를 15분 동안 3초 간격으로 불러 `lake/`에 파일 하나로 남긴다.
- **load**      새 파일만 raw에 넣는다(파일 해시로 판단하므로 다시 돌려도 같은 결과).
- **transform** 실시간 신호에서 나오는 모델과 검사만 다시 만든다(`dbt build --selector signal_pipeline`).
- **check_freshness**  방금 받은 것이 실제로 DB까지 들어왔는지 본다(`dbt source freshness`).
- **predict**   방금 받은 기록 구간을 그보다 먼저 끝난 자료만으로 예측해 보고 채점한다. 예측에 쓰는 시간대 계획표도
                지금까지의 자료로 다시 만든다(`python -m predict score`. 이미 채점한 구간은 건너뛴다).
- **forecast**  채점 결과를 마트로 묶고 검사한다(`dbt build --selector forecast`).
- **finish**    앞의 일 가운데 실패가 하나도 없을 때만 성공한다. 이 실행의 성패가 여기서 정해진다.

시각은 하루 세 번(한국 시간): 08시는 매일, 나머지 두 번은 12일 주기로 24시간을 돈다(`collect_times.py`).
API 한도가 하루 1,000회라 한 번에 300회씩 하루 900회를 쓴다.
(2026-12-04 오후까지는 08 · 13 · 18시 고정이었다. 시간대마다 바뀌는 신호 계획을 모두 보려고 바꿨다.)

다시 시도
- 수집은 다시 시도하지 않는다. 다시 받으면 호출 300회를 또 써서 그날의 남은 수집을 못 한다.
  수집이 도중에 실패해도 받은 만큼은 파일로 남고, load는 그것을 넣는다(`trigger_rule="all_done"`).
- 적재 · 변환 · 채점은 몇 번을 돌려도 결과가 같으므로 다시 시도한다.

놓친 시각은 메우지 않는다. "지금 신호"를 주는 API라서 지난 시각의 값은 받을 수 없다.
- `catchup=False`라서 서버가 꺼져 있던 동안의 실행을 줄줄이 만들지 않는다.
- 다만 Airflow는 가장 최근에 놓친 한 번을 켜지자마자 돌린다. 그 실행이 예정 시각보다 30분 넘게 늦었으면
  collect가 스스로 건너뛴다(오후 2시 반에 받은 것을 "13시 수집"으로 남기지 않는다).

알림(ops.alert, 대시보드 맨 위에 뜬다. 메신저 웹훅은 정해 두었을 때만)
- 재시도까지 다 쓰고 실패한 작업: `on_failure_callback`이 `python -m ingest alert`를 부른다.
- 늦게 시작해 건너뛴 수집: collect가 건너뛰기 전에 남긴다.
- dbt 검사의 경고 · 실패와 최신성 경고: dbt를 돌린 바로 뒤에 결과 파일을 읽어 남긴다(`python -m ingest alert-dbt`).
  dbt의 종료 코드는 그대로 돌려주므로 작업의 성패는 바뀌지 않는다.
"""

from __future__ import annotations

import subprocess
from datetime import timedelta

import pendulum
from airflow.sdk import Param, dag, task
from airflow.timetables.trigger import MultipleCronTriggerTimetable
from collect_times import cron_expressions

PROJECT = "/opt/dw"
LATE_LIMIT = timedelta(minutes=30)
PYTHON = "/opt/dw-venv/bin/python"
DBT = "/opt/dw-venv/bin/dbt"
RUN_ID = '"${AIRFLOW_CTX_DAG_RUN_ID:-}"'  # bash 작업에 Airflow가 넣어 주는 실행 ID


def raise_alert(context, *, kind: str, severity: str, message: str) -> None:
    """알림 한 건을 남긴다. 알림이 실패해도 작업의 결과는 바꾸지 않는다."""
    ti = context.get("ti") or context.get("task_instance")
    dag_run = context.get("dag_run")
    source = f"airflow:{ti.dag_id}.{ti.task_id}" if ti is not None else "airflow:signal_pipeline"
    try:
        subprocess.run(
            [
                PYTHON,
                "-m",
                "ingest",
                "alert",
                "--kind",
                kind,
                "--severity",
                severity,
                "--source",
                source,
                "--run-id",
                getattr(dag_run, "run_id", None) or "",
                "--message",
                message,
            ],
            cwd=PROJECT,
            timeout=60,
            check=False,
        )
    except Exception:  # noqa: BLE001
        pass


def on_task_failure(context) -> None:
    """재시도까지 다 쓰고 실패한 작업."""
    ti = context.get("ti") or context.get("task_instance")
    error = context.get("exception")
    detail = f": {type(error).__name__}: {error}" if error is not None else ""
    message = f"{getattr(ti, 'task_id', '작업')} 실패(시도 {getattr(ti, 'try_number', '?')}회){detail}"
    raise_alert(context, kind="task_failed", severity="error", message=message[:900])


def dbt_then_alert(command: str, task: str, results: str = "run_results.json") -> str:
    """dbt를 돌리고 그 결과 파일의 경고 · 실패를 알림으로 남긴다. 종료 코드는 dbt의 것을 그대로 돌려준다.

    결과 파일은 dbt 명령마다 덮어써지므로, 앞 작업이 남긴 것을 잘못 읽지 않게 먼저 지운다.
    """
    flag = "--sources" if results == "sources.json" else "--results"
    record = (
        f'(cd {PROJECT} && {PYTHON} -m ingest alert-dbt {flag} "$DBT_TARGET_PATH/{results}" '
        f"--source airflow:signal_pipeline.{task} --run-id {RUN_ID})"
    )
    return f'rm -f "$DBT_TARGET_PATH/{results}"; {DBT} {command}; rc=$?; {record}; exit $rc'


@dag(
    dag_id="signal_pipeline",
    description="실시간 신호: 수집 → 적재 → 변환 · 검사 → 최신성 확인 → 신호 예측 채점",
    schedule=MultipleCronTriggerTimetable(*cron_expressions(), timezone="Asia/Seoul"),
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Seoul"),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(hours=1, minutes=30),
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=2),
        "execution_timeout": timedelta(minutes=20),
        "on_failure_callback": on_task_failure,
    },
    params={
        "minutes": Param(15, type="number", minimum=0.2, maximum=30, description="받는 시간(분)"),
        "interval": Param(3, type="number", minimum=2, maximum=60, description="호출 간격(초)"),
    },
    tags=["signal"],
    doc_md=__doc__,
)
def signal_pipeline():
    @task.bash(cwd=PROJECT, retries=0, execution_timeout=timedelta(minutes=45))
    def collect(params: dict, dag_run=None) -> str:
        # 예약 실행이 예정 시각보다 너무 늦게 시작됐으면 받지 않는다(종료 코드 99 = 건너뜀).
        planned_at = getattr(dag_run, "logical_date", None)
        if planned_at is not None and str(getattr(dag_run.run_type, "value", dag_run.run_type)) == "scheduled":
            late = pendulum.now("UTC") - planned_at
            if late > LATE_LIMIT:
                minutes_late = int(late.total_seconds() // 60)
                note = f"예정 시각보다 {minutes_late}분 늦게 시작되어 이번 수집은 건너뜁니다"
                record = (
                    f"{PYTHON} -m ingest alert --kind collect_skipped --severity warning "
                    f"--source airflow:signal_pipeline.collect --run-id {RUN_ID} --message '{note}'"
                )
                return f"echo '{note}'; {record}; exit 99"
        # 값은 위의 Param이 숫자와 범위를 확인한다. 한 번 더 숫자로 바꿔서 명령에 넣는다.
        minutes, interval = float(params["minutes"]), float(params["interval"])
        return f"{PYTHON} -m ingest collect --minutes {minutes} --interval {interval}"

    @task.bash(cwd=PROJECT, trigger_rule="all_done")
    def load() -> str:
        return f"{PYTHON} -m ingest load --only tdata_signal_fetches"

    @task.bash(cwd=f"{PROJECT}/dbt")
    def transform() -> str:
        return dbt_then_alert("build --selector signal_pipeline", "transform")

    @task.bash(cwd=f"{PROJECT}/dbt")
    def check_freshness() -> str:
        return dbt_then_alert("source freshness", "check_freshness", "sources.json")

    @task.bash(cwd=PROJECT)
    def predict() -> str:
        return f"{PYTHON} -m predict score"

    @task.bash(cwd=f"{PROJECT}/dbt")
    def forecast() -> str:
        return dbt_then_alert("build --selector forecast", "forecast")

    @task(retries=0, trigger_rule="none_failed")
    def finish() -> None:
        """실행의 성패를 정하는 마지막 일.

        수집 · 확인 · 채점 가운데 하나라도 실패했으면 이 일이 돌지 않아 실행 전체가 실패로 남는다.
        수집을 건너뛴 실행(너무 늦게 시작된 예약 실행)은 실패가 아니므로, 최신성 확인만 통과하면 성공이다.
        """

    collected = collect()
    fresh = check_freshness()
    scored = forecast()
    collected >> load() >> transform() >> fresh >> predict() >> scored
    [collected, fresh, scored] >> finish()


signal_pipeline()
