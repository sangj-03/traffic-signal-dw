-- 진단 실행 1회 × 1분 × 신호 교차로 1곳: 그 시각에 멈춰 있던 차량 수.
-- 원본은 60초마다 찍은 값의 2차원 배열(시각 × 교차로)이다.
-- 첫 스냅샷의 시각이 제어 방식에 따라 달라서(마트 fct_gangnam_signal_halts 참고) 여기서는 순번만 둔다.

with source as (

    select
        regexp_replace(files.rel_path, '^.*/diag_(.+)\.json$', '\1') as run_tag,
        details.payload
    from {{ source('raw', 'gangnam_diag_details') }} as details
    inner join {{ source('ops', 'load_file') }} as files using (file_id)

),

snapshots as (

    select
        source.run_tag,
        snapshot.ordinality::integer as snapshot_no,
        snapshot.value               as halted_by_signal,
        source.payload
    from source
    cross join lateral jsonb_array_elements(source.payload -> 'halt_by_light') with ordinality as snapshot (value, ordinality)

)

select
    {{ surrogate_key(["'gangnam_diag'", 'snapshots.run_tag']) }}     as eval_run_id,
    snapshots.run_tag,
    snapshots.snapshot_no,
    halted.ordinality::integer                                        as signal_no,
    snapshots.payload -> 'lights' ->> (halted.ordinality::integer - 1) as tl_id,
    (halted.value #>> '{}')::integer                                  as halted_vehicles,
    (snapshots.payload -> 'halt_uturn_lanes' ->> (snapshots.snapshot_no - 1))::integer as halted_on_uturn_lanes
from snapshots
cross join lateral jsonb_array_elements(snapshots.halted_by_signal) with ordinality as halted (value, ordinality)
