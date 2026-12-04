-- 0002_predict: 신호 예측(ml) 스키마
--
-- python -m predict score가 쓰는 표. 기록 구간 하나를 모델 하나로 채점한 것이 forecast_run 한 줄이고,
-- 녹색 시작마다의 오차와 동작마다의 색 맞힘 수가 그 아래에 달린다. dbt는 이 표들을 소스로 읽어 마트를 만든다.
--
-- 채점에 쓴 모델은 채점 대상 구간이 시작되기 전에 끝난 자료만 봐야 한다. forecast_run의 CHECK가 그것을 막는다.

CREATE SCHEMA IF NOT EXISTS ml;

CREATE TABLE ml.forecast_run (
    run_id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    model_name         text        NOT NULL CHECK (model_name IN ('tod_plan', 'last_plan')),
    model_version      text        NOT NULL,
    code_sha           text        NOT NULL,
    test_session_start timestamptz NOT NULL,
    test_session_end   timestamptz NOT NULL,
    test_session_no    integer     NOT NULL,
    train_until        timestamptz,
    n_train_sessions   integer     NOT NULL CHECK (n_train_sessions >= 0),
    n_plan_entries     integer     NOT NULL CHECK (n_plan_entries >= 0),
    params             jsonb       NOT NULL,
    scored_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (model_name, model_version, test_session_start),
    CHECK (test_session_end >= test_session_start),
    CHECK (train_until IS NULL OR train_until < test_session_start),
    CHECK ((train_until IS NULL) = (n_train_sessions = 0))
);
COMMENT ON TABLE ml.forecast_run IS '기록 구간 1개를 모델 1개로 채점한 것. 모델은 그 구간이 시작되기 전에 끝난 자료로만 맞춘다.';
COMMENT ON COLUMN ml.forecast_run.test_session_no IS '채점할 때의 기록 구간 번호(참고용). 구간은 시작 시각으로 가린다.';
COMMENT ON COLUMN ml.forecast_run.train_until IS '모델을 맞출 때 쓴 자료의 마지막 시각. 처음 구간처럼 쓸 자료가 없으면 비어 있다.';
COMMENT ON COLUMN ml.forecast_run.code_sha IS 'predict/model.py 내용의 해시 앞 12자리. 같은 판에서 코드가 바뀌었는지 알 수 있다.';

CREATE TABLE ml.forecast_green_error (
    run_id           bigint      NOT NULL REFERENCES ml.forecast_run ON DELETE CASCADE,
    itst_id          integer     NOT NULL,
    direction_code   text        NOT NULL,
    movement_code    text        NOT NULL,
    green_start_at   timestamptz NOT NULL,
    start_source     text,
    basis            text        NOT NULL
                     CHECK (basis IN ('same_day_type', 'other_day_type', 'latest_session', 'none')),
    plan_cycle_s     numeric,
    plan_phase_s     numeric,
    plan_source_date date,
    error_s          numeric,
    PRIMARY KEY (run_id, itst_id, direction_code, movement_code, green_start_at),
    CHECK ((basis = 'none') = (error_s IS NULL)),
    CHECK (error_s IS NULL OR abs(error_s) <= plan_cycle_s / 2 + 0.001)
);
COMMENT ON TABLE ml.forecast_green_error IS '채점한 구간의 녹색 시작 1번. 예측이 없으면(basis = none) 오차가 비어 있다.';
COMMENT ON COLUMN ml.forecast_green_error.error_s IS '실제 녹색 시작 − 가장 가까운 예측(초). 양수면 실제가 늦었다.';
COMMENT ON COLUMN ml.forecast_green_error.basis IS 'same_day_type · other_day_type: 시간대 계획표의 어느 칸을 썼나. latest_session: 직전 구간의 계획. none: 예측 없음.';

CREATE TABLE ml.forecast_state_score (
    run_id         bigint  NOT NULL REFERENCES ml.forecast_run ON DELETE CASCADE,
    itst_id        integer NOT NULL,
    direction_code text    NOT NULL,
    movement_code  text    NOT NULL,
    basis          text    NOT NULL
                   CHECK (basis IN ('same_day_type', 'other_day_type', 'latest_session', 'none')),
    n_obs          integer NOT NULL CHECK (n_obs > 0),
    n_correct      integer NOT NULL,
    PRIMARY KEY (run_id, itst_id, direction_code, movement_code, basis),
    CHECK (n_correct BETWEEN 0 AND n_obs),
    CHECK (basis <> 'none' OR n_correct = 0)
);
COMMENT ON TABLE ml.forecast_state_score IS '채점한 구간에서 동작 1개의 관측 수와, 예측한 색이 맞은 수. basis = none은 색을 예측하지 못한 관측.';

CREATE TABLE ml.signal_plan (
    model_version        text        NOT NULL,
    fitted_at            timestamptz NOT NULL DEFAULT now(),
    train_until          timestamptz NOT NULL,
    day_type             text        NOT NULL CHECK (day_type IN ('weekday', 'weekend')),
    hour                 smallint    NOT NULL CHECK (hour BETWEEN 0 AND 23),
    itst_id              integer     NOT NULL,
    direction_code       text        NOT NULL,
    movement_code        text        NOT NULL,
    cycle_s              numeric     NOT NULL CHECK (cycle_s > 0),
    phase_s              numeric     NOT NULL,
    green_s              numeric,
    yellow_s             numeric     NOT NULL,
    n_greens             integer     NOT NULL,
    spread               numeric     NOT NULL CHECK (spread BETWEEN 0 AND 1),
    source_date          date        NOT NULL,
    source_session_start timestamptz NOT NULL,
    PRIMARY KEY (model_version, day_type, hour, itst_id, direction_code, movement_code),
    CHECK (phase_s >= 0 AND phase_s < cycle_s)
);
COMMENT ON TABLE ml.signal_plan IS '지금까지의 자료로 맞춘 시간대 계획표(예측에 쓰는 표). 판마다 가장 최근 것 하나만 둔다.';
COMMENT ON COLUMN ml.signal_plan.phase_s IS '녹색 시작 시각(한국 시간 자정부터 초)을 주기로 나눈 나머지.';
COMMENT ON COLUMN ml.signal_plan.spread IS '녹색 시작 위상의 흩어짐(1 − 평균 벡터 길이). 0이면 매번 같은 위상.';
