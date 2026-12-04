-- 0003_ops_alerts: 운영 알림과 백업 기록
--
-- ops.alert       파이프라인이 스스로 남기는 알림. 작업 실패(Airflow 콜백), 늦어서 건너뛴 수집, dbt 경고 · 실패,
--                 최신성 경고가 여기에 한 줄씩 쌓인다(python -m ingest alert / alert-dbt). 대시보드가 맨 위에 띄운다.
--                 바깥(메신저)으로 보내는 것은 선택이다: ALERT_WEBHOOK_URL이 있을 때만 보내고 그 시각을 notified_at에 적는다.
-- ops.backup_run  tools/backup.py가 백업을 끝낼 때마다 한 줄. 대시보드의 "마지막 백업"이 읽는다.

CREATE TABLE ops.alert (
    alert_id     bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    raised_at    timestamptz NOT NULL DEFAULT now(),
    kind         text        NOT NULL CHECK (kind IN ('task_failed', 'collect_skipped', 'dbt_warning', 'dbt_error', 'freshness', 'test')),
    severity     text        NOT NULL CHECK (severity IN ('info', 'warning', 'error')),
    source       text        NOT NULL,
    run_id       text,
    fingerprint  text        NOT NULL,
    message      text        NOT NULL CHECK (length(message) <= 1000),
    details      jsonb       NOT NULL DEFAULT '{}'::jsonb,
    notified_at  timestamptz
);
COMMENT ON TABLE ops.alert IS '파이프라인이 남긴 알림 1건. 같은 까닭이면 fingerprint가 같다(대시보드는 이것으로 묶어 보여 준다).';
COMMENT ON COLUMN ops.alert.source IS '알림을 낸 곳. 예: airflow:signal_pipeline.transform';
COMMENT ON COLUMN ops.alert.notified_at IS '메신저(웹훅)로 보낸 시각. 웹훅이 없거나 24시간 안에 같은 알림을 보냈으면 비어 있다.';
CREATE INDEX alert_raised_at_idx ON ops.alert (raised_at DESC);
CREATE INDEX alert_fingerprint_idx ON ops.alert (fingerprint, raised_at DESC);

CREATE TABLE ops.backup_run (
    backup_id    bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    finished_at  timestamptz NOT NULL,
    lake_files   integer     NOT NULL CHECK (lake_files >= 0),
    lake_bytes   bigint      NOT NULL CHECK (lake_bytes >= 0),
    dump_bytes   bigint      NOT NULL CHECK (dump_bytes > 0),
    seconds      numeric     NOT NULL CHECK (seconds >= 0)
);
COMMENT ON TABLE ops.backup_run IS '백업 1회(tools/backup.py). 백업 폴더 위치는 적지 않는다(이 컴퓨터의 경로라서).';
