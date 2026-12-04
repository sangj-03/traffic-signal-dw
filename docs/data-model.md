# 데이터 모델

표마다 "한 줄이 무엇인가"(알갱이)를 먼저 정하고, 그 정의를 검사로 지킵니다.
열 단위 설명은 dbt 문서(`make docs`)에 있습니다.

## 층

| 스키마 | 만드는 것 | 내용 |
|---|---|---|
| `ops` | 적재 코드 | 적재 실행(`load_batch`), 적재한 파일(`load_file`: 종류 · 상대 경로 · sha256 · 줄 수) |
| `raw` | 적재 코드 | 받은 그대로. 값은 JSONB, 모든 줄이 `file_id`로 자기 파일을 가리킴 |
| `reference` | dbt seed | 사람이 정하는 값: 맵 목록, 평가 폴더 목록, 방법 이름 풀이, t 분포 값, 공휴일 |
| `staging` | dbt 뷰 | 타입 · 이름 · 단위 정리. 원본 하나에 모델 하나 |
| `intermediate` | dbt 뷰 | 두 갈래의 실행 결과를 같은 열로 합친 것 하나 |
| `marts` | dbt 표(30개, 하나는 증분) | 차원(`dim_`) 7 · 사실(`fct_`) 14 · 분석(`mart_`) 9 |
| `ml` | 신호 예측 코드(`python -m predict`) | 채점 기록(`forecast_run` · `forecast_green_error` · `forecast_state_score`)과 지금의 시간대 계획표(`signal_plan`). dbt가 소스로 읽어 마트로 묶는다 |

DB 밖에는 수집기가 쓰는 파일 폴더(`lake/`)가 있습니다. 실시간 신호의 원본은 이 파일이고, raw는 그것을 넣은 것입니다.
대시보드와 분석이 쓰는 읽기 전용 계정은 `marts`와 `reference`만 읽습니다(`ml`은 마트를 거쳐서만 보입니다).

## 실험 쪽: 실행을 가운데 둔 별 모양

```mermaid
erDiagram
    dim_map ||--o{ fct_eval_run : "평가한 맵"
    dim_demand_set ||--o{ fct_eval_run : "쓴 교통량"
    dim_controller ||--o{ fct_eval_run : "제어 방식"
    dim_map ||--o{ dim_demand_set : ""
    dim_map ||--o{ dim_intersection : ""
    dim_map ||--o{ dim_train_run : "학습한 맵"
    dim_train_run ||--o{ fct_train_round : ""
    fct_eval_run ||--o{ fct_vehicle_wait : "차량 한 대씩"
    fct_eval_run ||--o| fct_eval_run_wait_dist : "분포 요약"
    fct_eval_run ||--o{ fct_gangnam_signal_halts : "강남 진단"
    dim_intersection ||--o{ fct_gangnam_signal_halts : ""

    fct_eval_run {
        text eval_run_id PK
        text map_key FK
        text demand_set_id FK
        text controller_id FK
        text uturn_rule "실행 조건"
        int train_seed "실행 조건"
        bool is_unmodified "비교에 쓰는가"
        numeric avg_waiting_time_s
        numeric finished_share
        numeric not_inserted_share
    }
    dim_controller {
        text controller_id PK
        text family
        text trained_on_map FK
        int decision_interval_s
    }
    dim_demand_set {
        text demand_set_id PK
        text map_key FK
        text demand_kind
        text demand_name
        int demand_vehicles
    }
```

| 표 | 한 줄이 무엇인가 | 줄 수 |
|---|---|---:|
| `dim_map` | 맵 | 7 |
| `dim_controller` | 제어 방식 = (계열, 학습한 맵, 결정 간격) | 10 |
| `dim_demand_set` | 교통량 세트 = (맵, 종류, 이름) | 40 |
| `dim_intersection` | 맵의 신호 교차로 | 468 |
| `dim_train_run` | 학습 실행 | 6 |
| `fct_eval_run` | 시뮬레이션 실행 1회(평가 361 + 강남 진단 73) | 434 |
| `fct_vehicle_wait` | 실행 1회 × 차량 1대 | 2,655,979 |
| `fct_eval_run_wait_dist` | 실행 1회의 대기시간 분포 | 361 |
| `fct_train_round` | 학습 실행 × 라운드 | 600 |
| `fct_gangnam_signal_halts` | 진단 실행 × 1분 스냅샷 × 교차로 | 70,352 |
| `fct_gangnam_network_halts` | 진단 실행 × 1분 스냅샷 | 4,397 |
| `fct_gangnam_signal_summary` | 진단 실행 × 교차로 | 1,168 |
| `fct_gangnam_phase_usage` | 진단 실행 × 교차로 × 신호 번호 | 3,498 |
| `fct_gangnam_phase_run` | 같은 신호를 이어서 켠 구간 | 4,597 |

### 왜 이렇게 나눴나

**제어 방식의 알갱이.** 학습 시드와 "몇 번째 라운드의 가중치인가"는 제어 방식의 속성이 아니라 실행의 조건입니다.
차원에 넣으면 시드마다 다른 방식이 되어 "CoLight와 2-hop의 비교"가 시드별로 쪼개집니다.
그래서 차원은 (계열, 학습한 맵, 결정 간격)까지만 두고 시드와 라운드는 사실 표에 둡니다.

**두 갈래의 실행을 한 표에.** 격자 · 공개 맵 평가와 강남 진단은 원본 모양이 전혀 다르지만 둘 다 "조건을 정해 한 시간 돌린 결과"입니다.
한 표에 두고 조건을 열로 두면(유턴 규칙, 입력 상한, 진단용 변경 여부) 조건만 바꿔 비교하는 조회가 조인 없이 됩니다.
진단용으로 입력이나 신호 구성을 바꾼 실행은 `is_unmodified = false`로 표시하고 방식 비교에서 뺍니다.

**교통량 세트가 차원인 이유.** 같은 세트를 쓴 실행끼리 짝지어야 세트마다 다른 혼잡도가 상쇄됩니다.
세트를 식별자로 만들어 두면 짝 비교가 `demand_set_id`로 조인하는 한 줄이 됩니다.
"같은 세트면 전체 차량 수가 같다"를 검사로 걸어, 다른 교통량이 한 세트로 묶이는 일을 막습니다.

**평균 대기시간을 혼자 두지 않기.** 이 지표는 맵에 들어온 차량만 셉니다. 진입로가 막혀 못 들어온 차량이 많으면
평균이 오히려 낮아질 수 있습니다. 그래서 요약 표에는 도착 비율과 못 들어온 비율이 같은 줄에 있습니다.

## 실측 신호 쪽: 점 → 구간 → 주기

```mermaid
flowchart LR
    F["fct_signal_fetch<br/>API 호출 1회"]
    S["dim_signal_session<br/>끊기지 않고 이어진 수집 한 번"]
    O["fct_signal_state_obs<br/>교차로 × 방향 × 동작 × 시각<br/>(증분)"]
    I["fct_signal_interval<br/>같은 상태가 이어진 구간"]
    C["fct_signal_cycle<br/>녹색 한 번과 주기"]
    P["mart_signal_plan<br/>교차로별 주기 · 녹색 시간"]
    M["dim_signal_movement<br/>동작과 맵 연결의 짝"]

    F --> S
    F --> O --> I --> C --> P
    M -.- O
```

줄 수는 2026-12-04 08:15 기준이고, 수집이 돌 때마다 늘어납니다(15분 수집 한 번에 호출 300회 · 관측 약 5만 2천 줄, 하루 약 15만 6천 줄).

| 표 | 한 줄이 무엇인가 | 줄 수 |
|---|---|---:|
| `fct_signal_fetch` | API 호출 1회(기록 구간 번호, 앞 호출과의 간격, 지연) | 1,314 |
| `dim_signal_session` | 기록 구간 = 끊기지 않고 이어진 수집 한 번(호출 수, 계획 대비 비율, 간격, 지연, 빠진 교차로) | 4 |
| `fct_signal_state_obs` | 교차로 × 방향 × 동작 × 제어기가 보낸 시각 | 218,357 |
| `fct_signal_interval` | 한 동작의 신호가 같은 상태로 이어진 구간 | 10,969 |
| `fct_signal_cycle` | 차량 동작의 녹색 한 번 | 2,255 |
| `dim_signal_movement` | (교차로, 방향, 동작) | 187 |
| `mart_signal_plan` | 기록 구간 × 교차로(주기를 한 번 이상 잰 구간만) | 48 |

**관측 표만 증분입니다.** 한 줄마다 자기가 온 호출(`fetch_id`)과 수집 파일(`file_id`)을 가리키고, 아직 처리하지 않은 파일만 펴서 더합니다.
같은 메시지를 다시 받은 것은 빼고, 서로 다른 파일에 걸친 같은 메시지는 먼저 받은 것만 남깁니다.
쌓인 표가 처음부터 다시 만든 것과 같은지는 대조 검사가 봅니다([decisions.md](decisions.md) 7절).

**기록 구간은 수집의 질을 재는 단위입니다.** 앞 호출과 30초 넘게 벌어지면 새 구간으로 봅니다. 구간마다 계획한 호출 수 대비 실제 호출 수,
호출 간격, 지연, 교차로가 빠진 호출 수를 두어 "그 시각의 값을 믿어도 되는가"를 값으로 남깁니다.
수집기가 받은 것과 그전에 남긴 녹화를 `origin`으로 구분합니다.

원본은 한 메시지에 `ntStsgStatNm`, `etLtsgRmdrCs`처럼 방향 · 동작 · 항목이 열 이름에 붙어 있는 넓은 표입니다.
정제 층에서 열 이름을 (방향, 동작) 줄로 풀고, 마트에서 같은 상태가 이어지는 묶음을 구간으로 만듭니다.

**상태가 바뀐 시각은 추정값입니다.** 관측은 2~3초 간격의 점이라 바뀐 순간을 직접 보지 못합니다.
- `announced`: 앞 구간의 마지막 관측이 알려 준 "남은 시간"으로 계산한 시각. 그 값이 두 관측 사이에 들어올 때만 씁니다.
- `midpoint`: 그렇지 않으면 두 관측의 가운데. 오차는 최대 `start_window_s`의 절반입니다.

어느 방법으로 추정했는지(`start_source`, `end_source`)와 관측 사이 시간(`start_window_s`, `end_window_s`)을 열로 남겨서,
정밀도가 필요한 분석은 창이 좁은 구간만 골라 쓸 수 있습니다. 기록 구간의 처음과 끝에 걸친 구간은 `is_complete = false`입니다.

## 신호 예측 쪽: 채점 기록 → 성적

```mermaid
flowchart LR
    I["fct_signal_interval<br/>녹색 · 황색 구간"]
    PY["python -m predict score<br/>계획표 맞추기 · 채점"]
    R["ml.forecast_run<br/>구간 × 모델의 채점 1번"]
    E["ml.forecast_green_error<br/>녹색 시작 1번의 오차"]
    SS["ml.forecast_state_score<br/>동작별 색 맞힘 수"]
    SP["ml.signal_plan<br/>지금의 시간대 계획표"]
    G["fct_forecast_green"]
    MS["mart_forecast_session"]
    MI["mart_forecast_itst"]
    HC["mart_signal_hour_coverage"]

    I --> PY
    PY --> R
    PY --> E
    PY --> SS
    PY --> SP
    R --> G
    E --> G
    G --> MS
    SS --> MS
    G --> MI
    SP --> HC
```

`ml` 스키마는 dbt가 아니라 채점 코드가 씁니다(표 정의는 `sql/migrations/0002_predict.sql`). 줄 수는 2026-12-04 14:40 기준이고
(기록 구간 5개 × 모델 2개), 수집이 돌 때마다 구간 하나 × 모델 2개만큼 늘어납니다.

| 표 | 한 줄이 무엇인가 | 줄 수 |
|---|---|---:|
| `ml.forecast_run` | 기록 구간 1개를 모델 1개로 채점한 것(모델 이름 · 판 · 코드 해시 · 매개변수 · 맞출 때 쓴 자료의 마지막 시각) | 10 |
| `ml.forecast_green_error` | 채점한 구간의 녹색 시작 1번 × 그 채점(예측에 쓴 계획과 오차. 예측이 없으면 오차가 빈 값) | 5,726 |
| `ml.forecast_state_score` | 채점 × 동작 × 예측 근거(관측 수와 색을 맞힌 수) | 1,220 |
| `ml.signal_plan` | 판 × 요일 종류 × 시 × (교차로, 방향, 동작): 지금까지의 자료로 맞춘 계획(주기 · 위상 · 녹색 · 황색) | 360 |
| `fct_forecast_green` | 지금 판으로 채점한 녹색 시작 1번 × 모델(기록 구간 · 요일 종류 · 예측에 쓴 계획의 날짜를 붙임) | 5,726 |
| `mart_forecast_session` | 기록 구간 × 모델 — 범위, 오차의 중앙값 · 90번째 백분위수, 2초 안의 비율, 색 맞힘, 빗나간 교차로 수 | 10 |
| `mart_forecast_itst` | 모델 × 교차로 — 지금까지의 오차와 마지막 구간의 오차 | 32 |
| `mart_signal_hour_coverage` | 요일 종류 × 시(0~23) — 신호를 받은 날 수, 받은 시간, 계획표가 있는 교차로 수(빈 시간대도 0으로 한 줄) | 48 |

**채점은 앞선 자료로만 합니다.** `forecast_run`의 CHECK(`train_until < test_session_start`)가 채점한 구간보다 늦게 끝난 자료로 맞춘 채점을 받지 않고,
dbt 검사 `assert_forecast_saw_only_the_past`가 예측에 쓴 계획의 날짜까지 한 번 더 봅니다. 구간은 번호가 아니라 시작 시각으로 맞춥니다.

**판이 기록의 일부입니다.** 같은 구간을 같은 판으로 다시 채점하면 앞의 것을 바꾸고(모델 · 판 · 구간 시작 시각이 유일),
판을 올리면 새 줄이 생겨 옛 판의 기록이 남습니다. 마트는 dbt 변수 `forecast_model_version`의 판만 읽습니다.

**요일 종류는 한 곳에서 정합니다.** 토 · 일과 `reference.public_holidays`의 날은 주말입니다. 채점 코드와 dbt 매크로(`forecast_day_type`)가
같은 공휴일 표를 읽습니다.

## 분석 표

| 표 | 한 줄이 무엇인가 | 줄 수 |
|---|---|---:|
| `mart_controller_by_demand` | (교통량 세트, 유턴 규칙) × 제어 방식 — 반복 실행을 평균 낸 비교의 기본 단위 | 259 |
| `mart_controller_summary` | 맵 × 교통량 종류 × 유턴 규칙 × 제어 방식 | 57 |
| `mart_paired_comparison` | 같은 조건의 제어 방식 쌍(A, B) — 세트별 차이의 평균과 95% 신뢰 구간 | 260 |
| `mart_signal_plan` | 기록 구간 × 교차로의 실제 신호 계획 | 32 |
| `mart_wait_histogram` | 맵 × 교통량 종류 × 유턴 규칙 × 제어 방식 × 대기시간 20초 구간 — 차량 수와 "이보다 오래 기다린 비율" | 1,333 |
| `mart_load_inventory` | 원본 종류 — 파일 수, 줄 수, 크기, 마지막 적재 시각 | 11 |

**표본은 실행이 아니라 교통량 세트입니다.** 고정 주기는 세트마다 3번(오프셋 시드), 뉴욕에서 학습한 모델은 2번(학습 시드) 돌렸습니다.
실행을 그대로 표본으로 세면 많이 돌린 방식의 표본 수가 부풀려지고 구간이 좁아집니다.
그래서 `mart_controller_by_demand`에서 세트 안의 반복을 먼저 평균 내고, 그 위에서 통계를 냅니다.

**화면이 필요로 하는 집계도 마트로 둡니다.** `mart_wait_histogram`은 차량 266만 대를 20초 구간으로 미리 센 것이고(마지막 구간은 600초 이상),
구간의 차량 수 합이 사실 표의 차량 수와 같은지를 검사로 겁니다. 차량이 없는 구간도 0으로 두어(묶음마다 31줄),
줄이 없는 것과 "그만큼 기다린 차량이 없다"가 섞이지 않게 했습니다. `mart_load_inventory`는 적재 이력(`ops`)에서 종류별 합계만 꺼낸 것이라,
읽기 전용 계정에 `ops`를 열지 않고도 화면에서 적재 현황을 볼 수 있고 파일 경로는 밖으로 나가지 않습니다.

## 식별자

대체 키는 자연 키를 이어 붙여 md5로 만든 값입니다(`macros/surrogate_key.sql`).
순번 대신 이렇게 하면 표를 통째로 다시 만들어도 같은 줄이 같은 키를 갖고,
서로 다른 원본(실행 결과표와 차량별 대기시간 파일)에서 같은 규칙으로 키를 만들어 맞출 수 있습니다.
