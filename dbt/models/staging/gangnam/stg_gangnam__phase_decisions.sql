-- 진단 실행 1회 × 결정 시각 × 신호 교차로 1곳: 학습 모델이 5초마다 고른 신호 번호.
-- 신호 기록(phase_log)을 남긴 실행에만 있다.
-- 환경은 시작할 때 1초를 먼저 돌리고 그 뒤 5초마다 결정하므로, n번째 결정 시각은 1 + 5(n − 1)초다.

with source as (

    select
        regexp_replace(files.rel_path, '^.*/diag_(.+)\.json$', '\1') as run_tag,
        details.payload
    from {{ source('raw', 'gangnam_diag_details') }} as details
    inner join {{ source('ops', 'load_file') }} as files using (file_id)
    where details.payload ? 'phase_log'

),

steps as (

    select
        source.run_tag,
        step.ordinality::integer as step_no,
        step.value               as phase_by_signal,
        source.payload
    from source
    cross join lateral jsonb_array_elements(source.payload -> 'phase_log') with ordinality as step (value, ordinality)

)

select
    {{ surrogate_key(["'gangnam_diag'", 'steps.run_tag']) }}          as eval_run_id,
    steps.run_tag,
    steps.step_no,
    1 + (steps.step_no - 1) * 5                                       as decided_at_s,
    chosen.ordinality::integer                                        as signal_no,
    steps.payload -> 'lights' ->> (chosen.ordinality::integer - 1)    as tl_id,
    (chosen.value #>> '{}')::integer                                  as phase_no
from steps
cross join lateral jsonb_array_elements(steps.phase_by_signal) with ordinality as chosen (value, ordinality)
