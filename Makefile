# 자주 쓰는 명령. 설정값은 .env에서 읽는다.
SHELL := /bin/bash
PY  := .venv/bin/python
DASH_PY := .venv-dash/bin/python
DBT := cd dbt && ../.venv/bin/dbt
ENV := set -a && . ./.env && set +a
AIRFLOW := docker compose --profile airflow
AIRFLOW_IMAGE := $(shell sed -n 's/^FROM //p' airflow/Dockerfile)
# 검사 도구의 판(.pre-commit-config.yaml · CI와 같게)
RUFF_VERSION := 0.17.6
SQLFLUFF_VERSION := 4.6.0

# make collect MINUTES=1 처럼 바꿔 쓴다
MINUTES  ?= 15
INTERVAL ?= 3

.PHONY: help init-env up down migrate roles load status build test docs all psql \
        collect pipeline freshness verify-incremental predict predict-status schedule \
        backup restore-check backup-status lint fmt dag-check \
        airflow-build airflow-up airflow-down airflow-ps airflow-unpause airflow-pause airflow-trigger airflow-runs \
        dashboard-env dashboard export figures test-dashboard test-ingest \
        sample demo demo-test demo-dashboard demo-figures demo-psql demo-clean publish-check readme-stats \
        setup quickstart

help:
	@grep -E '^[a-z-]+:.*##' Makefile | sed -E 's/:.*## /\t/' | expand -t 22

# ───────── 기반 ─────────

init-env: ## .env에 비어 있는 비밀 값을 만들어 채우기(값은 화면에 찍지 않는다)
	$(PY) -m ingest init-env

setup: ## 처음 받은 저장소 준비: .env(없을 때만 .env.example에서) · 가상환경 둘(없을 때만) · 비어 있는 비밀 값
	@test -f .env || cp .env.example .env
	@test -d .venv || (uv venv -q .venv --python 3.12 && uv pip install -q --python $(PY) -r requirements.txt)
	@test -d .venv-dash || $(MAKE) -s dashboard-env
	$(PY) -m ingest init-env

quickstart: setup ## 처음부터 예시 자료로 끝까지: setup → PostgreSQL → make demo (그다음 make demo-dashboard)
	$(MAKE) -s up demo

up: ## PostgreSQL 띄우기
	docker compose up -d --wait

down: ## 모두 내리기(데이터는 pgdata · lake에 남는다)
	$(AIRFLOW) down

migrate: ## 표 정의 적용
	$(PY) -m ingest migrate

roles: ## DB 계정 맞추기(읽기 전용 계정, Airflow 메타데이터 DB)
	$(PY) -m ingest roles

load: ## 원본 폴더와 수집 폴더에서 새 파일·바뀐 파일만 raw에 적재
	$(PY) -m ingest load

status: ## 종류별 적재 현황
	$(PY) -m ingest status

build: ## 참조 표 + 정제·마트 모델 만들고 품질 검사까지(dbt build)
	$(ENV) && $(DBT) build

test: test-ingest ## 적재 코드 단위 검사 + dbt 품질 검사(대시보드 검사는 make test-dashboard)
	$(ENV) && $(DBT) test

test-ingest: ## 적재 · 수집 · 예시 자료 코드의 단위 검사(pytest)
	$(PY) -m pytest -q tests

docs: ## 데이터 사전·계보 그림 만들기(dbt/target)
	$(ENV) && $(DBT) docs generate

all: up migrate roles load build predict ## 처음부터 끝까지

psql: ## DB에 접속
	$(ENV) && docker exec -it -e PGPASSWORD="$$POSTGRES_PASSWORD" signal-dw-postgres psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"

# ───────── 실시간 신호 수집 ─────────

collect: ## 실시간 신호를 한 번 받기(기본 15분 · 3초 간격. 예: make collect MINUTES=1)
	$(PY) -m ingest collect --minutes $(MINUTES) --interval $(INTERVAL)

pipeline: ## 수집한 파일을 적재하고 실시간 신호 모델 → 신호 예측 채점 → 예측 마트(Airflow가 수집 뒤에 하는 일과 같다)
	$(PY) -m ingest load --only tdata_signal_fetches
	$(ENV) && $(DBT) build --selector signal_pipeline
	$(PY) -m predict score
	$(ENV) && $(DBT) build --selector forecast

freshness: ## 마지막으로 받은 신호가 얼마나 오래됐는지(15시간 넘으면 경고, 39시간 넘으면 실패)
	$(ENV) && $(DBT) source freshness

verify-incremental: ## 증분으로 쌓은 관측 표가 처음부터 다시 만든 것과 같은지 대조
	$(ENV) && $(DBT) test --select tag:audit

schedule: ## 앞으로 7일의 수집 시각(08시 매일 + 12일 주기로 도는 두 번)
	$(PY) airflow/dags/collect_times.py

# ───────── 백업 ─────────
# 수집 원본은 다시 받을 수 없다. 프로젝트 폴더 밖(기본: 옆 폴더 <이름>-backup)에 떠 둔다. 자세한 것은 docs/runbook.md 5절.

backup: ## lake 사본 맞추기 + DB 덤프(웨어하우스 · Airflow 기록) + 오래된 덤프 정리
	$(PY) -m tools.backup run

restore-check: ## 가장 최근 덤프를 일회용 PostgreSQL에 풀어 보고 표 · 줄 수 대조(복원 시험)
	$(PY) -m tools.backup restore-check

backup-status: ## 마지막 백업 시각과 크기(36시간 넘으면 경고)
	$(PY) -m tools.backup status

# ───────── 신호 예측 ─────────

predict: ## 신호 예측: 아직 채점하지 않은 기록 구간을 채점하고 계획표를 다시 만든 뒤 예측 마트까지(RESCORE=1이면 모두 다시 채점)
	$(PY) -m predict score $(if $(RESCORE),--rescore,)
	$(ENV) && $(DBT) build --selector forecast

predict-status: ## 신호 예측의 채점 현황(모델별 채점 수 · 오차)
	$(PY) -m predict status

# ───────── Airflow(정해진 시각의 수집) ─────────

airflow-build: ## Airflow 이미지 만들기
	$(AIRFLOW) build airflow-init

airflow-up: roles ## Airflow 띄우기(화면은 이 컴퓨터의 127.0.0.1:AIRFLOW_PORT)
	$(AIRFLOW) up -d

airflow-down: ## Airflow만 내리기(PostgreSQL은 그대로)
	$(AIRFLOW) stop airflow-apiserver airflow-scheduler airflow-dag-processor
	$(AIRFLOW) rm -f airflow-apiserver airflow-scheduler airflow-dag-processor airflow-init

airflow-ps: ## 컨테이너 상태
	$(AIRFLOW) ps --all --format 'table {{.Name}}\t{{.Status}}'

airflow-unpause: ## 예약 실행 켜기(하루 세 번. 시각은 make schedule)
	$(AIRFLOW) exec -T airflow-scheduler airflow dags unpause signal_pipeline

airflow-pause: ## 예약 실행 끄기
	$(AIRFLOW) exec -T airflow-scheduler airflow dags pause signal_pipeline

airflow-trigger: ## 지금 한 번 돌리기(예: make airflow-trigger MINUTES=2)
	$(AIRFLOW) exec -T airflow-scheduler airflow dags trigger signal_pipeline --conf '{"minutes": $(MINUTES), "interval": $(INTERVAL)}'

airflow-runs: ## 최근 실행 목록
	$(AIRFLOW) exec -T airflow-scheduler airflow dags list-runs signal_pipeline 2>/dev/null | head -20

# ───────── 대시보드 ─────────
# 대시보드는 따로 만든 가상환경(.venv-dash)에서 돈다. 창고를 만드는 환경(dbt)과 라이브러리가 섞이지 않게 하려는 것이다.

dashboard-env: ## 대시보드용 가상환경 만들기(처음 한 번)
	uv venv .venv-dash --python 3.12
	uv pip install --python $(DASH_PY) -r requirements-dashboard.txt

dashboard: ## 대시보드 띄우기(이 컴퓨터의 127.0.0.1:58501, 읽기 전용 계정으로 마트만 읽는다)
	$(DASH_PY) -m streamlit run dashboard/app.py

export: ## 대시보드가 읽는 집계를 파일로 내보내기(dashboard/data/*.parquet, DB 없이 띄울 때 쓴다)
	$(DASH_PY) -m dashboard.export

figures: ## 문서에 넣는 그림을 대시보드와 같은 코드로 만들기(docs/img/*.png)
	$(DASH_PY) -m dashboard.figures

test-dashboard: ## 대시보드 검사: 화면마다, 고를 수 있는 조건마다 끝까지 그려지는가
	$(DASH_PY) -m pytest -q dashboard/tests

readme-stats: ## README의 숫자 칸을 창고와 코드에서 다시 세어 채우기(CHECK=1이면 다를 때 실패만)
	$(ENV) && $(PY) -m tools.readme_stats $(if $(CHECK),--check,)


# ───────── 예시 자료(원본 폴더 없이 돌려 보기) ─────────
# 지어낸 값으로 만든 자료(sample/out)를 다른 DB에 넣어 전 과정을 돌린다. 창고 DB와 lake는 건드리지 않는다.
# dbt 산출물도 따로 둔다(dbt/target-demo).
DEMO_DB ?= signal_dw_demo
DEMO := $(ENV) && export POSTGRES_DB=$(DEMO_DB) SOURCE_ROOT=$(CURDIR)/sample/out/source LAKE_ROOT=$(CURDIR)/sample/out/lake \
        DBT_TARGET_PATH=target-demo DASHBOARD_SOURCE=db
# make demo-figures FIG_DIR=다른/폴더 처럼 바꿔 쓴다
FIG_DIR ?= sample/out/figures

sample: ## 예시 자료 만들기(sample/out. 구조는 원본과 같고 값은 지어낸 것)
	$(PY) -m sample --out sample/out

demo: sample ## 예시 자료로 처음부터 끝까지: 새 DB → 표 정의 → 적재 → dbt build(검사 포함) → 신호 예측 채점 → 읽기 전용 계정
	@echo "── 1/5 새 DB($(DEMO_DB))와 표 정의"
	@$(DEMO) && $(PY) -m ingest drop-demo-db && $(PY) -m ingest create-db && $(PY) -m ingest migrate
	@echo "── 2/5 적재(sample/out → raw)"
	@$(DEMO) && $(PY) -m ingest load
	@echo "── 3/5 dbt build(참조 표 · 모델 · 검사. 신호 예측의 마트는 채점 뒤에)"
	@$(DEMO) && $(DBT) build --exclude tag:forecast
	@echo "── 4/5 신호 예측: 채점 → 예측 마트"
	@$(DEMO) && $(PY) -m predict score && $(DBT) build --selector forecast
	@echo "── 5/5 읽기 전용 계정의 권한"
	@$(DEMO) && $(PY) -m ingest roles --reader-only
	@echo "끝. 대시보드: make demo-dashboard · 대시보드 검사: make demo-test · 지우기: make demo-clean"

demo-test: ## 예시 자료 DB로 대시보드 검사 돌리기(make demo 다음에)
	@$(DEMO) && $(DASH_PY) -m pytest -q dashboard/tests

demo-dashboard: ## 예시 자료 DB로 대시보드 띄우기(이 컴퓨터의 127.0.0.1:58502)
	@$(DEMO) && $(DASH_PY) -m streamlit run dashboard/app.py --server.port 58502

demo-figures: ## 예시 자료 DB로 문서용 그림 만들기(기본 sample/out/figures. docs/img는 건드리지 않는다)
	@$(DEMO) && $(DASH_PY) -m dashboard.figures $(FIG_DIR)

demo-psql: ## 예시 자료 DB에 접속(make up으로 띄운 PostgreSQL일 때)
	@$(DEMO) && docker exec -it -e PGPASSWORD="$$POSTGRES_PASSWORD" signal-dw-postgres psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"

demo-clean: ## 예시 자료와 그 DB 지우기
	@$(DEMO) && $(PY) -m ingest drop-demo-db
	rm -rf sample/out dbt/target-demo

# ───────── 공개 전 점검 ─────────

publish-check: ## 올라갈 파일에 비밀 값 · 계정 이름 · 팀 자산이 섞이지 않았는지 훑기(docs/publish-checklist.md)
	$(PY) -m tools.publish_check

# ───────── 코드 검사 ─────────

lint: ## 파이썬(ruff) · dbt SQL(sqlfluff) 검사. 고치지 않고 보기만(CI의 lint 작업과 같다)
	uvx ruff@$(RUFF_VERSION) check .
	uvx ruff@$(RUFF_VERSION) format --check .
	uvx --from sqlfluff==$(SQLFLUFF_VERSION) sqlfluff lint dbt

fmt: ## 위 검사가 스스로 고칠 수 있는 것을 고치기
	uvx ruff@$(RUFF_VERSION) check --fix .
	uvx ruff@$(RUFF_VERSION) format .
	uvx --from sqlfluff==$(SQLFLUFF_VERSION) sqlfluff fix dbt

dag-check: ## DAG를 운영과 같은 Airflow 이미지에서 읽어 보고 모양 확인(DB · 네트워크 없이, CI의 dag 작업과 같다)
	docker run --rm --network none \
	  -v "$(CURDIR)/airflow/dags:/opt/airflow/dags:ro" \
	  -v "$(CURDIR)/airflow/check_dag.py:/opt/check_dag.py:ro" \
	  $(AIRFLOW_IMAGE) python /opt/check_dag.py
