# Airflow 공식 이미지 + 이 프로젝트의 작업 실행 환경.
#
# 적재 코드와 dbt는 Airflow와 다른 가상환경(/opt/dw-venv)에 둔다.
# 둘이 요구하는 패키지 판이 서로 달라서 한 환경에 넣으면 한쪽이 깨지기 때문이다.
# Airflow는 그 환경의 명령을 실행만 하고, 코드는 이미지에 넣지 않고 실행할 때 읽기 전용으로 붙인다.
FROM apache/airflow:3.4.0

USER root
RUN python -m venv /opt/dw-venv && chown -R airflow:0 /opt/dw-venv
USER airflow

COPY requirements.txt /tmp/dw-requirements.txt
RUN /opt/dw-venv/bin/pip install --no-cache-dir -r /tmp/dw-requirements.txt
