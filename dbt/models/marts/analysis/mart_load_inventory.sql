-- 원본 종류별 적재 현황: 파일 수 · 줄 수 · 크기 · 마지막으로 넣은 때.
-- 적재 이력(ops)은 경로가 들어 있어 읽기 전용 계정에 열지 않는다. 대시보드에는 이 집계만 보여 준다.

select
    source_kind,
    case source_kind
        when 'team_eval_runs'           then '평가 결과표'
        when 'team_eval_summaries'      then '평가 요약'
        when 'team_eval_vehicle_waits'  then '차량별 대기시간'
        when 'gangnam_diag_runs'        then '강남 진단 결과표'
        when 'gangnam_diag_details'     then '강남 진단 상세'
        when 'train_runs'               then '학습 설정'
        when 'train_rounds'             then '학습 기록'
        when 'tdata_signal_fetches'     then '실시간 신호'
        when 'tdata_crossroads'         then '교차로 위치'
        when 'gangnam_tl_links'         then '강남 맵 신호 연결'
        when 'map_stats'                then '도로망'
        else source_kind
    end                                         as source_label,
    count(*)::integer                           as n_files,
    sum(n_rows)::bigint                         as n_rows,
    round(sum(size_bytes) / 1e6, 1)             as size_mb,
    min(loaded_at)                              as first_loaded_at,
    max(loaded_at)                              as last_loaded_at
from {{ source('ops', 'load_file') }}
group by source_kind
