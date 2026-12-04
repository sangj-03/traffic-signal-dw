# 운영 안내서

정해진 시각에 도는 수집 파이프라인을 켜고, 살피고, 문제가 생겼을 때 손보는 방법입니다.
명령은 모두 프로젝트 폴더에서 `make …`로 돌립니다(`make help`에 목록).

## 1. 무엇이 어디서 도는가

| 무엇 | 어디 | 비고 |
|---|---|---|
| PostgreSQL 17 | 컨테이너 `signal-dw-postgres`, `127.0.0.1:55432` | 데이터는 `pgdata/` |
| Airflow 3.4 화면 · API | 컨테이너 `signal-dw-airflow-apiserver`, `127.0.0.1:58080` | 로그인 사용자 `admin`, 비밀번호는 `airflow/auth/passwords.json` |
| Airflow 스케줄러(작업도 여기서 실행) | 컨테이너 `signal-dw-airflow-scheduler` | API 키 · 수집 폴더 · 코드는 이 컨테이너에만 붙는다 |
| Airflow DAG 읽기 | 컨테이너 `signal-dw-airflow-dag-processor` | `airflow/dags/` |
| 수집 파일 | `lake/tdata_signal/dt=날짜/rec_시분초.jsonl.gz` | 한 줄 = API 호출 1회 |
| 하루 호출 수 | `lake/tdata_signal/_quota/날짜.json` | 수집기가 호출 전에 적는다 |
| 실행 기록 | `airflow/logs/` | dbt 기록은 `airflow/logs/dbt/` |
| 신호 예측의 채점 기록 · 계획표 | DB 스키마 `ml` | 코드는 `predict/`. 성적은 마트 `mart_forecast_session` · `mart_forecast_itst` |
| 대시보드 | 호스트에서 `make dashboard`, `127.0.0.1:58501` | 띄워 둘 때만 돈다. 읽기 전용 계정으로 마트만 읽는다(`docs/dashboard.md`) |
| 백업 | 호스트 crontab, 매일 02:40 · 매월 1일 03:10 복원 시험 | 프로젝트 밖 `<프로젝트 폴더 이름>-backup/`(5절 "백업과 복원") |

포트는 모두 이 컴퓨터 안에서만 열립니다. 다른 컴퓨터에서 화면을 보려면 SSH 터널을 씁니다.

```bash
ssh -L 58080:127.0.0.1:58080 <서버>     # 그다음 브라우저에서 http://localhost:58080
```

컨테이너는 모두 `restart: unless-stopped`라서 서버가 꺼졌다 켜지면 스스로 다시 뜹니다.

## 2. 파이프라인

DAG `signal_pipeline`은 하루 세 번(한국 시간) 돕니다. 08:00은 매일이고, 나머지 두 번은 12일 주기로 하루 24시간을 돕니다.
그날이 주기의 몇째 날인지는 날짜로 정합니다: 1 · 13 · 25일은 00 · 12시, 2 · 14 · 26일은 01 · 13시, … 12 · 24일은 11 · 23시
(08시가 겹치는 9 · 21일만 18 · 20시). 앞으로 7일의 시각은 `make schedule`로 봅니다. 시각표는 `airflow/dags/collect_times.py` 한 곳에 있습니다.
(2026-12-04 14시까지는 08 · 13 · 18시 고정이었습니다. 바꾼 까닭은 `docs/decisions.md` 15절.)

```
collect ──► load ──► transform ──► check_freshness ──► predict ──► forecast ──► finish
```

| 작업 | 하는 일 | 걸리는 시간 | 실패하면 |
|---|---|---|---|
| collect | API를 15분 동안 3초 간격으로 300번 불러 파일 하나로 남김 | 15분 | 다시 시도하지 않음. 받은 만큼은 남고 다음 작업이 넣는다 |
| load | 새 파일만 raw에 넣음 | 수 초 | 2분 뒤 다시(2번까지) |
| transform | 실시간 신호 모델 9개와 검사 44개만 다시 만듦 | 5초 안팎 | 2분 뒤 다시(2번까지) |
| check_freshness | 방금 받은 것이 DB까지 들어왔는지 확인 | 수 초 | 2분 뒤 다시(2번까지) |
| predict | 아직 채점하지 않은 기록 구간을 그보다 먼저 끝난 자료만으로 예측해 채점하고, 시간대 계획표를 다시 만듦 | 1초 안팎 | 2분 뒤 다시(2번까지) |
| forecast | 채점 결과로 예측 마트 4개와 검사 28개를 다시 만듦 | 10초 안팎 | 2분 뒤 다시(2번까지) |
| finish | 앞의 일 가운데 실패가 없을 때만 성공 | — | 이 실행 전체가 실패로 남는다 |

API 한도는 하루 1,000회(자정에 초기화)입니다. 하루 900회를 쓰고, 수집기는 950회에서 스스로 멈춥니다.

## 3. 켜고 끄기

```bash
make up                 # PostgreSQL
make airflow-up         # Airflow(계정 맞추기 → 메타데이터 표 → 컨테이너 3개)
make airflow-unpause    # 예약 실행 켜기
make airflow-pause      # 예약 실행 끄기(컨테이너는 그대로)
make airflow-down       # Airflow만 내리기
make down               # 모두 내리기(데이터는 pgdata · lake에 남는다)
```

지금 한 번 돌리기: `make airflow-trigger MINUTES=2` (짧게 시험할 때는 MINUTES를 줄입니다. 호출 수는 그날 한도에 들어갑니다.)

Airflow 없이 손으로 돌리기: `make collect` 다음 `make pipeline`. DAG가 하는 일(적재 → 변환 → 채점 → 예측 마트)과 같습니다.

## 4. 날마다 볼 것

```bash
make airflow-runs       # 최근 실행과 성패
make freshness          # 마지막으로 받은 신호가 얼마나 오래됐는지
make status             # 종류별 적재 현황, 마지막 적재, 원본에서 사라진 파일
make predict-status     # 신호 예측: 모델별 채점한 구간 수와 오차
make schedule           # 앞으로 7일의 수집 시각
```

수집의 질은 `marts.dim_signal_session`에 한 줄씩 쌓입니다(대시보드의 "수집 상태" 쪽이 이 표입니다).

| 열 | 정상일 때 | 벗어나면 |
|---|---|---|
| `fetches_vs_plan_pct` | 100 근처 | 낮으면 도중에 끊긴 것. 그 실행의 collect 기록을 본다. 손으로 짧게 돌린 수집은 15분 기준이라 낮게 나온다(2분이면 13.3) |
| `avg_gap_s` | 3.0 | 크면 응답이 느렸던 것 |
| `n_incomplete_fetches` | 0 | 교차로 16곳이 다 오지 않은 호출 수. 구간의 5%를 넘으면 검사가 실패한다 |
| `avg_delay_s` | 4초 안팎(12/4 08시 15분 수집: 3.74초) | 제어기가 보낸 뒤 받기까지의 시간. 크게 늘면 상태가 바뀐 시각 추정이 나빠진다 |
| `repeat_pct` | 7% 안팎(3초 간격, 12/4 08시: 7.3%) | 같은 메시지를 다시 받은 비율. 2초 간격으로 받았을 때는 10~13%였다. 크게 늘면 제어기가 갱신을 멈춘 것 |

신호 예측의 성적은 `marts.mart_forecast_session`에 기록 구간 × 모델마다 한 줄씩 쌓입니다(대시보드의 "신호 예측"). 시간대 계획표(`tod_plan`)의 줄을 봅니다.

| 열 | 정상일 때 | 벗어나면 |
|---|---|---|
| `coverage_pct` | 그 시간대를 전에 받은 적이 있으면 100 | 0이면 처음 받는 시간대라 예측하지 않은 것(정상). 수집 시각이 12일 주기로 돌므로 시간대가 차차 채워진다 |
| `median_abs_error_s` | 1~2초(12/4 13시: 1.14초) | 크게 늘면 신호 계획이 예측에 쓴 날과 다르다. 아래 `n_itst_off`로 어느 교차로인지 본다 |
| `n_itst_off` | 0 | 녹색 시작 오차의 중앙값이 5초를 넘은 교차로 수. 그 교차로의 계획이 바뀌었거나 요일에 따라 다른 것. 할 일은 없다 — 다음에 같은 시간대를 받으면 계획표가 그날 값으로 바뀐다. 교차로별로는 `mart_forecast_itst` |

### 알림

파이프라인은 문제가 생기면 스스로 `ops.alert`에 한 줄을 남깁니다. 대시보드는 24시간 안의 실패 · 경고를 **모든 화면 맨 위**에 띄우고,
"수집 상태" 화면 아래에 최근 14일의 알림을 까닭마다 한 줄로 보여 줍니다(`marts.mart_alert_recent`).

| 언제 | 종류 · 심각도 | 누가 남기나 |
|---|---|---|
| 작업이 재시도까지 다 쓰고 실패 | `task_failed` · 실패 | DAG의 `on_failure_callback` |
| 예약 실행이 30분 넘게 늦어 수집을 건너뜀 | `collect_skipped` · 경고 | collect 작업 |
| dbt 검사가 경고 · 실패를 냄 | `dbt_warning` · 경고 / `dbt_error` · 실패 | dbt를 돌린 바로 뒤(`python -m ingest alert-dbt`) |
| 마지막으로 받은 신호가 15시간 넘음 | `freshness` · 경고(39시간 넘으면 실패) | check_freshness 작업 |

대시보드는 그 밖에도 마지막 수집이 15시간을 넘었거나 마지막 백업이 36시간을 넘으면 맨 위에 경고합니다(알림 표와 상관없이 매번 계산).

**메신저로 받기(선택).** 웹훅 주소를 `.env`에 넣고 스케줄러를 다시 띄웁니다. 같은 까닭의 알림은 24시간에 한 번만 보냅니다.
웹훅 주소는 그 자체가 비밀이므로 저장소에 올리지 않습니다(`.env`는 git이 무시합니다).

```bash
# .env
ALERT_WEBHOOK_URL=<Slack · Discord가 만들어 준 웹훅 주소>
ALERT_WEBHOOK_KIND=slack          # slack · discord · generic(JSON 그대로)
make airflow-up                    # 스케줄러가 새 값으로 다시 뜬다(예약 시각부터 25분은 피한다)
.venv/bin/python -m ingest alert --kind test --severity info --source manual --message "알림 시험"   # 받아지는지 확인
```

## 5. 문제가 생겼을 때

### 수집이 실패로 남았다

collect 기록의 마지막 두 줄에 까닭이 나옵니다.

| 끝난 까닭 | 뜻 | 할 일 |
|---|---|---|
| 하루 호출 수에 닿음 / API가 한도 초과로 답함(429) | 그날 한도를 다 썼다 | 없음. 자정이 지나면 풀린다. 손으로 여러 번 돌린 날에 생긴다 |
| 오류가 연달아 남 | API나 네트워크가 10번 연속 실패 | API 상태 확인. 받은 만큼은 파일로 남아 있다 |
| 정해진 시간을 채움(그런데 실패) | 받은 호출이 계획의 80%에 못 미침 | 응답이 느렸던 것. `avg_gap_s` 확인 |
| 다른 수집이 돌고 있습니다 | 앞 수집이 아직 안 끝났다 | 손으로 돌린 수집과 겹친 것. 끝나길 기다린다 |

수집은 다시 시도하지 않습니다. 놓친 시각의 신호는 다시 받을 수 없고, 다시 받으면 그날의 남은 수집 몫을 씁니다.

### 서버가 꺼졌다 켜졌다

- 컨테이너는 스스로 다시 뜹니다. `make airflow-ps`로 확인합니다.
- 수집 도중에 꺼졌다면 `lake/…/rec_*.jsonl.part` 파일이 남습니다. 다음 수집이 시작할 때 온전한 줄만 골라 `.jsonl.gz`로 마무리하고, 그 실행의 load가 함께 넣습니다. 손댈 것이 없습니다.
- 꺼져 있던 동안의 실행은 메우지 않습니다. 가장 최근에 놓친 한 번은 Airflow가 켜지자마자 만들지만, 예정 시각보다 30분 넘게 늦었으면 collect가 건너뛰고 나머지 일만 돕니다. 이때 마지막 수집이 39시간 안이면 그 실행은 성공으로, 더 오래됐으면 최신성 확인에서 실패로 남습니다.

### DB가 내려가 있었다

수집은 DB에 붙지 않으므로 파일은 계속 쌓입니다. load · transform만 실패합니다. DB를 올린 뒤 `make pipeline` 한 번이면 밀린 파일을 모두 넣고 모델을 맞춥니다.

### 검사가 실패했다(transform)

`airflow/logs/dbt/dbt.log`나 화면의 작업 기록에서 실패한 검사 이름을 봅니다.

| 검사 | 뜻 | 할 일 |
|---|---|---|
| `assert_sessions_have_all_intersections` | 한 구간에서 호출의 5% 넘게 교차로가 빠졌다 | 그 구간의 주기 값은 믿지 않는다. 제어기 문제라 기다린다. 계속되면 교차로 목록을 확인한다 |
| `not_null_fct_signal_state_obs_signal_state` · `accepted_values_…signal_state…` | API가 처음 보는 상태 이름을 보냈다 | `stg_tdata__signal_states`의 상태 이름 짝에 새 이름을 더한다 |
| `unique_combination_fct_signal_state_obs_…` | 같은 관측이 두 번 들어갔다 | `make verify-incremental`로 대조하고, 다르면 아래 "관측 표를 다시 만들기" |
| `assert_signal_obs_cover_every_file` | 관측 표에 빠진 파일이 있다 | `make pipeline`을 다시 돌린다. 그래도 남으면 아래 "관측 표를 다시 만들기" |
| `assert_signal_timing_is_plausible` (경고) | 황색 15초 초과나 주기 30초 미만 · 400초 초과 | 막지 않는다. 그날의 호출 간격과 지연을 본다. 제어기 메시지가 몇 분 멈춰도 생긴다(12/4 13:00~13:06, 네 교차로가 멈춰 녹색 두 번을 놓침 → 432초, `docs/incidents.md` 장애 1). 그 구간은 `repeat_pct`와 `max_delay_s`가 함께 크다(16.6% · 394초). 원인을 확인했으면 `dbt/seeds/acknowledged_issues.csv`에 교차로와 구간을 적고 장애 기록을 남긴다 → 다음 실행부터 그 구간만 빠진다 |
| `assert_crossroad_coordinates_are_in_seoul` (경고, 50곳 넘으면 실패) | 교차로 위치 API에 좌표가 서울 밖인 교차로가 새로 생겼다 | 이미 아는 20곳은 `acknowledged_issues.csv`(SRC-1)에 있어 빠진다. 새로 생긴 곳이 원본 결함이면 같은 표에 더한다. 50곳을 넘으면 API의 좌표 형식이 바뀐 것이니 `stg_tdata__crossroads`를 본다 |

### 신호 예측이 실패했다(predict · forecast)

수집한 자료는 이미 들어간 뒤라 잃는 것은 없습니다. 채점은 아직 하지 않은 구간을 찾아서 하므로, 고친 뒤 `make predict` 한 번이면 밀린 구간을 모두 채점합니다.

| 무엇 | 뜻 | 할 일 |
|---|---|---|
| predict가 `CheckViolation`(`forecast_run_check…`)으로 실패 | 채점할 구간보다 늦게 끝난 자료로 모델을 맞추려 했다. DB가 저장을 막은 것 | 코드의 자료 고르기(`predict/store.py`의 `run_scoring`)를 고치기 전에는 다시 돌리지 않는다 |
| predict가 그 밖의 오류로 실패 | 마트의 열 이름이 바뀌었거나 DB에 붙지 못했다 | `make predict`로 손으로 돌려 오류 문구를 본다 |
| `assert_forecast_saw_only_the_past` 실패 | 예측에 쓴 자료가 채점한 구간보다 늦다 | 위와 같다. 고친 뒤 `make predict RESCORE=1`로 그 판을 모두 다시 채점한다 |
| `assert_every_session_is_scored` (경고) | 채점이 빠진 기록 구간이 있다 | `make predict` |

**모델을 고쳤을 때.** `predict/model.py`를 고쳐 결과가 달라지면 판을 올립니다: `predict/__init__.py`의 `MODEL_VERSION`과
`dbt/dbt_project.yml`의 `forecast_model_version`을 함께 바꾸고(둘이 다르면 검사 `test_model_version_matches_dbt_var`가 실패) `make predict`.
새 판은 지난 구간을 모두 처음부터 채점하고, 옛 판의 기록은 `ml.forecast_run`에 남습니다. 판을 그대로 두고 다시 채점만 하려면 `make predict RESCORE=1`
(실행마다 `code_sha`에 그때의 코드가 남습니다). 공휴일은 `dbt/seeds/public_holidays.csv`에 있고 지금은 2026-12-25 · 2027-01-01뿐입니다.
수집을 이어 가면 해마다 더하고 `make build` → `make predict RESCORE=1`.

### 최신성 확인이 실패했다(check_freshness)

방금 수집했는데 실패했다면 받은 것이 DB에 안 들어간 것입니다. 차례로 봅니다.

1. `ls lake/tdata_signal/dt=오늘날짜/` — 파일이 있는가(`.part`만 있으면 수집이 아직 돌거나 도중에 죽은 것).
2. `make status` — 마지막 적재가 성공했는가, 실패한 파일이 있는가.
3. `make pipeline` — 손으로 넣어 본다. 오류 문구가 그대로 나온다.

### 관측 표를 다시 만들기

관측 표(`fct_signal_state_obs`)만 증분입니다. 의심스러우면 대조하고, 다르면 처음부터 다시 만듭니다. 원본은 raw에 그대로 있으므로 잃는 것이 없습니다.

```bash
make verify-incremental                                           # 처음부터 다시 만든 것과 한 줄씩 대조
cd dbt && ../.venv/bin/dbt build --select fct_signal_state_obs+ --full-refresh
```

### 백업과 복원

실시간 신호 API는 "지금 신호"만 줍니다. 지난 수집 파일(`lake/`)을 잃으면 다시 받을 수 없습니다.
그런데 `lake/`와 `pgdata/`는 git이 무시하는 폴더라 `git clean -xdf` 한 번에도 지워집니다. 그래서 프로젝트 폴더 **밖**에 떠 둡니다.

| 무엇 | 어디에 | 언제 |
|---|---|---|
| `lake/` 사본(새 파일 · 바뀐 파일만, 백업 쪽에서는 지우지 않음) | `<백업 폴더>/lake/` | 매일 02:40(crontab) |
| 웨어하우스 · Airflow 기록 DB 덤프(`pg_dump -Fc`) | `<백업 폴더>/db/` — 최근 14개와 달마다 첫 덤프를 남김 | 매일 02:40 |
| 복원 시험: 가장 최근 덤프를 일회용 PostgreSQL에 풀고 표 목록 · raw/ops 줄 수를 덤프 직전과 대조 | 일회용 컨테이너(끝나면 지움) | 매월 1일 03:10 |

백업 폴더는 기본이 프로젝트 옆의 `<프로젝트 폴더 이름>-backup`이고, `.env`의 `BACKUP_ROOT`로 바꿉니다(프로젝트 안은 거부).
기록은 `<백업 폴더>/backup.log`, 마지막 백업의 크기 · sha256 · 줄 수는 `<백업 폴더>/last_backup.json`에 남습니다.

```bash
make backup            # 지금 한 번(몇 초)
make backup-status     # 마지막 백업 시각 · 크기(36시간 넘게 없으면 경고)
make restore-check     # 복원 시험(10초 안팎)
```

crontab에 넣는 두 줄(경로는 이 컴퓨터에 맞게):

```cron
40 2 * * * cd <프로젝트 폴더> && .venv/bin/python -m tools.backup run >> <백업 폴더>/backup.log 2>&1
10 3 1 * * cd <프로젝트 폴더> && .venv/bin/python -m tools.backup restore-check >> <백업 폴더>/backup.log 2>&1
```

**한계와 다른 기계로 옮기기.** 백업 폴더는 같은 서버, 같은 디스크에 있습니다. 실수로 지우거나 DB가 깨진 경우는 막지만 디스크 고장은 막지 못합니다.
그래서 일주일에 한 번 다른 기계로 가져갑니다. 다시 받을 수 없는 것은 `lake/`뿐이고 한 달에 약 25 MB라 가볍습니다.

```bash
# 다른 기계(노트북 등)에서. Windows PowerShell에도 scp가 있다.
scp -r <사용자>@<서버>:<백업 폴더>/lake  ./signal-dw-backup/
scp    <사용자>@<서버>:<백업 폴더>/db/<가장 최근 signal_dw 덤프>  ./signal-dw-backup/
```

되살리기(덤프에서):

```bash
make up && make roles
docker exec -i signal-dw-postgres pg_restore -U <계정> -d signal_dw --clean --if-exists < <덤프 파일>
```

### DB를 통째로 잃었다

덤프가 있으면 위의 "되살리기"가 가장 빠릅니다. 덤프가 없어도 원본 두 곳(실험 결과 폴더와 `lake/` 또는 그 사본)이 남아 있으면
전부 다시 만들 수 있습니다. 적재가 파일 해시 기준이라 몇 번을 돌려도 같은 결과입니다.

```bash
make all                # PostgreSQL → 표 정의 → 계정 → 적재 → 모델 · 검사
```

### 비밀 값을 바꾼다

| 무엇 | 방법 |
|---|---|
| API 키 | 키 파일(`TDATA_KEY_FILE`)의 내용만 바꾼다. 다음 수집부터 새 키를 읽는다 |
| DB 계정 비밀번호(읽기 전용 · Airflow) | `.env`의 값을 지우고 `make init-env` → `make roles` → `make airflow-up`(컨테이너가 새 값으로 다시 뜬다) |
| Airflow 화면 비밀번호 | `airflow/auth/passwords.json`을 지우고 화면 컨테이너를 다시 띄우면 새로 만들어진다 |

API 키는 요청 주소에 들어갑니다. 수집기는 오류 문구에서 키를 지운 뒤에만 기록하므로 기록 파일에 키가 남지 않습니다(검사 `test_errors_never_carry_the_key`).

## 6. 늘어나는 양

| 무엇 | 하루 | 한 달 |
|---|---|---|
| 수집 파일(gzip) | 약 0.8 MB(한 번에 270 KB 안팎) | 약 25 MB |
| raw(JSONB, 압축 저장) | 약 2.7 MB | 약 80 MB |
| 관측 표(색인 포함 한 줄 약 260바이트) | 약 15만 6천 줄 · 약 40 MB | 약 470만 줄 · 약 1.2 GB |
| 신호 예측(ml, 색인 포함) | 약 1 MB(구간 3개 × 모델 2개, 녹색 시작 약 4천 줄) | 약 30 MB |
| Airflow 기록 | 실행 3번분 | `airflow/logs/`를 가끔 비운다 |

관측 표만 증분이라 하루치를 더하는 시간은 쌓인 양과 상관없이 몇 초입니다. 그 뒤의 구간 · 주기 표는 매번 전체를 다시 만듭니다. 몇 달 치가 쌓여 이 단계가 느려지면 기록 구간 단위 증분으로 바꿉니다(`docs/decisions.md` 7절).

## 7. 알아 둘 것

- 대시보드는 5분 동안 읽은 자료를 다시 씁니다. 방금 끝난 수집이 안 보이면 왼쪽의 "자료 다시 읽기"를 누릅니다.
- 예약 시각부터 30분 동안은 호스트에서 `make build`를 돌리지 않습니다(시각은 `make schedule`). 같은 표를 두 곳에서 다시 만들게 됩니다.
- 서버 한 대에서 도는 구성입니다. 서버가 꺼져 있던 시각의 신호는 남지 않습니다. 받은 것은 매일 밤 프로젝트 밖에 떠 두고(5절), 일주일에 한 번 다른 기계로 가져갑니다.
- 수집 대상은 강남 맵의 교차로 16곳입니다. 목록은 `ingest/collect.py`의 `MAP_ITST_IDS`에 있습니다.
