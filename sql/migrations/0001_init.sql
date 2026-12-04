-- 0001_init: 운영(ops)·원본(raw) 스키마
--
-- 층 구조
--   raw      받은 그대로. 한 줄 = 원본 파일의 한 줄(또는 파일 하나). 값은 JSONB로 보관하고 해석하지 않는다.
--   staging  dbt 뷰. 타입·단위·이름을 정리한다.
--   marts    dbt 표. 분석에 쓰는 차원·사실 표.
--   ops      적재 이력. 어떤 파일을 언제 몇 줄 넣었는지 남긴다.
--
-- raw 표는 모두 ops.load_file을 참조한다(ON DELETE CASCADE).
-- 원본 파일 내용이 바뀌면 load_file 행을 지우고 다시 넣으므로, 그 파일에서 온 줄이 함께 교체된다.

CREATE SCHEMA IF NOT EXISTS ops;
CREATE SCHEMA IF NOT EXISTS raw;

-- ───────────────────────── ops: 적재 이력 ─────────────────────────

CREATE TABLE ops.load_batch (
    batch_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz,
    status        text NOT NULL DEFAULT 'running'
                  CHECK (status IN ('running', 'success', 'failed')),
    files_seen    integer NOT NULL DEFAULT 0,
    files_loaded  integer NOT NULL DEFAULT 0,
    files_skipped integer NOT NULL DEFAULT 0,
    files_failed  integer NOT NULL DEFAULT 0,
    rows_loaded   bigint  NOT NULL DEFAULT 0,
    message       text
);
COMMENT ON TABLE ops.load_batch IS '적재 실행 1회. 본 파일·넣은 파일·건너뛴 파일 수와 줄 수를 남긴다.';

CREATE TABLE ops.load_file (
    file_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_kind text   NOT NULL,
    rel_path    text   NOT NULL,
    sha256      char(64) NOT NULL,
    size_bytes  bigint NOT NULL,
    n_rows      bigint NOT NULL DEFAULT 0,
    file_mtime  timestamptz,
    batch_id    bigint NOT NULL REFERENCES ops.load_batch,
    loaded_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_kind, rel_path)
);
COMMENT ON TABLE ops.load_file IS '적재한 원본 파일 1개. (종류, 상대 경로)가 같고 sha256이 같으면 다시 넣지 않는다.';
COMMENT ON COLUMN ops.load_file.rel_path IS '원본 폴더(SOURCE_ROOT) 기준 상대 경로. 절대 경로는 저장하지 않는다.';

-- ───────────────────────── raw: 시뮬레이션 평가 ─────────────────────────

CREATE TABLE raw.team_eval_runs (
    file_id bigint  NOT NULL REFERENCES ops.load_file ON DELETE CASCADE,
    row_no  integer NOT NULL,
    payload jsonb   NOT NULL,
    PRIMARY KEY (file_id, row_no)
);
COMMENT ON TABLE raw.team_eval_runs IS '평가 결과표(runs.csv)의 한 줄 = 시뮬레이션 실행 1회.';

CREATE TABLE raw.team_eval_summaries (
    file_id bigint PRIMARY KEY REFERENCES ops.load_file ON DELETE CASCADE,
    payload jsonb NOT NULL
);
COMMENT ON TABLE raw.team_eval_summaries IS '평가 코드가 함께 쓴 요약(summary.json). 마트 집계가 이 값과 맞는지 대조하는 데 쓴다.';

CREATE TABLE raw.team_eval_vehicle_waits (
    file_id    bigint PRIMARY KEY REFERENCES ops.load_file ON DELETE CASCADE,
    n_vehicles integer NOT NULL CHECK (n_vehicles >= 0),
    waits      real[]  NOT NULL,
    CHECK (cardinality(waits) = n_vehicles)
);
COMMENT ON TABLE raw.team_eval_vehicle_waits IS '실행 1회의 차량별 대기시간(초) 배열. 원본은 .npy 파일 하나.';

CREATE TABLE raw.gangnam_diag_runs (
    file_id bigint  NOT NULL REFERENCES ops.load_file ON DELETE CASCADE,
    row_no  integer NOT NULL,
    payload jsonb   NOT NULL,
    PRIMARY KEY (file_id, row_no)
);
COMMENT ON TABLE raw.gangnam_diag_runs IS '강남 맵 진단 실행 결과표의 한 줄. 유턴 규칙·결정 간격 같은 조건이 함께 있다.';

CREATE TABLE raw.gangnam_diag_details (
    file_id bigint PRIMARY KEY REFERENCES ops.load_file ON DELETE CASCADE,
    payload jsonb NOT NULL
);
COMMENT ON TABLE raw.gangnam_diag_details IS '강남 맵 진단 실행 1회의 상세(json): 교차로별 신호 비중, 분당 정지 차량, 5초마다 고른 신호.';

-- ───────────────────────── raw: 학습 ─────────────────────────

CREATE TABLE raw.train_runs (
    file_id bigint PRIMARY KEY REFERENCES ops.load_file ON DELETE CASCADE,
    payload jsonb NOT NULL
);
COMMENT ON TABLE raw.train_runs IS '학습 실행 1회의 설정(run.json).';

CREATE TABLE raw.train_rounds (
    file_id bigint  NOT NULL REFERENCES ops.load_file ON DELETE CASCADE,
    row_no  integer NOT NULL,
    payload jsonb   NOT NULL,
    PRIMARY KEY (file_id, row_no)
);
COMMENT ON TABLE raw.train_rounds IS '학습 기록(log.json)의 항목 1개 = 라운드 1개.';

-- ───────────────────────── raw: 실측 신호(T-Data) ─────────────────────────

CREATE TABLE raw.tdata_signal_fetches (
    file_id  bigint  NOT NULL REFERENCES ops.load_file ON DELETE CASCADE,
    line_no  integer NOT NULL,
    fetch_ms bigint  NOT NULL,
    n_rows   integer NOT NULL,
    payload  jsonb   NOT NULL,
    PRIMARY KEY (file_id, line_no)
);
COMMENT ON TABLE raw.tdata_signal_fetches IS '실시간 신호 API 호출 1회. payload는 교차로별 메시지 배열(받은 그대로).';
COMMENT ON COLUMN raw.tdata_signal_fetches.fetch_ms IS '응답을 받은 시각(유닉스 밀리초).';

CREATE TABLE raw.tdata_crossroads (
    file_id bigint  NOT NULL REFERENCES ops.load_file ON DELETE CASCADE,
    row_no  integer NOT NULL,
    payload jsonb   NOT NULL,
    PRIMARY KEY (file_id, row_no)
);
COMMENT ON TABLE raw.tdata_crossroads IS '교차로 위치 API의 교차로 1곳(서울 전체).';

CREATE TABLE raw.gangnam_tl_links (
    file_id bigint  NOT NULL REFERENCES ops.load_file ON DELETE CASCADE,
    row_no  integer NOT NULL,
    payload jsonb   NOT NULL,
    PRIMARY KEY (file_id, row_no)
);
COMMENT ON TABLE raw.gangnam_tl_links IS '강남 맵 신호의 (진입로, 동작) 1개와 API 칸 이름의 짝.';

-- ───────────────────────── raw: 도로망 ─────────────────────────

CREATE TABLE raw.map_stats (
    file_id bigint PRIMARY KEY REFERENCES ops.load_file ON DELETE CASCADE,
    payload jsonb NOT NULL
);
COMMENT ON TABLE raw.map_stats IS '도로망 파일(net.xml) 하나에서 센 값: 신호 교차로·도로·차로 수와 신호 교차로별 진입 차로 수.';
