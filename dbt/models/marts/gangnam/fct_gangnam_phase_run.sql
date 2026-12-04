-- 사실 표: 학습 모델이 같은 신호를 이어서 켠 구간 1개(강남 진단 실행 중 신호 기록을 남긴 실행).
-- 5초마다 고른 신호 번호가 줄지어 있는 기록에서, 같은 번호가 이어지는 묶음을 구간으로 만든다
-- (gaps and islands: 값이 바뀌는 자리마다 1을 찍고 누적합으로 묶음 번호를 만든다).

with decisions as (

    select * from {{ ref('stg_gangnam__phase_decisions') }}

),

marked as (

    select
        *,
        case
            when phase_no is distinct from lag(phase_no) over (partition by eval_run_id, tl_id order by step_no)
                then 1
            else 0
        end as is_switch
    from decisions

),

numbered as (

    select
        *,
        sum(is_switch) over (partition by eval_run_id, tl_id order by step_no) as run_no
    from marked

),

runs as (

    select
        eval_run_id,
        tl_id,
        run_no::integer         as run_no,
        phase_no,
        min(decided_at_s)       as start_s,
        max(decided_at_s) + 5   as end_s,
        (count(*) * 5)::integer as hold_s
    from numbered
    group by eval_run_id, tl_id, run_no, phase_no

)

select
    eval_run_id,
    {{ surrogate_key(["'realmap_fix'", 'tl_id']) }} as intersection_id,
    run_no,
    phase_no,
    start_s,
    end_s,
    hold_s,
    -- 같은 신호가 다시 켜질 때까지 걸린 시간(이번 시작 − 같은 신호의 직전 시작)
    start_s - lag(start_s) over (partition by eval_run_id, tl_id, phase_no order by run_no) as return_s
from runs
