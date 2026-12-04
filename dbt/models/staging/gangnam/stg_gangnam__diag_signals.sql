-- 진단 실행 1회 × 신호 교차로 1곳: 신호 구성, 가장 길게 유지한 시간, 신호 번호별 사용 비중.
-- 원본 json은 교차로 순서가 같은 배열 여러 개라서, 순번(ordinality)으로 맞춰 한 줄로 합친다.

with source as (

    select
        regexp_replace(files.rel_path, '^.*/diag_(.+)\.json$', '\1') as run_tag,
        details.payload
    from {{ source('raw', 'gangnam_diag_details') }} as details
    inner join {{ source('ops', 'load_file') }} as files using (file_id)

),

lights as (

    select
        source.run_tag,
        light.ordinality::integer   as signal_no,
        light.value #>> '{}'        as tl_id,
        source.payload
    from source
    cross join lateral jsonb_array_elements(source.payload -> 'lights') with ordinality as light (value, ordinality)

)

select
    {{ surrogate_key(["'gangnam_diag'", 'run_tag']) }}              as eval_run_id,
    run_tag,
    signal_no,
    tl_id,
    payload -> 'phase_names' ->> (signal_no - 1)                     as phase_names,
    (payload -> 'longest_hold_s' ->> (signal_no - 1))::numeric       as longest_hold_s,
    payload -> 'phase_share' -> (signal_no - 1)                      as phase_share
from lights
