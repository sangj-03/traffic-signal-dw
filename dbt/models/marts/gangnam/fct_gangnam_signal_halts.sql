-- 사실 표: 강남 진단 실행 1회 × 1분 스냅샷 × 신호 교차로 1곳의 정지 차량 수.
-- 어느 교차로에서 언제부터 막히는지 본다.
--
-- 스냅샷 시각은 원본에 없어서 진단 코드의 규칙으로 계산한다. 환경은 시작할 때 1초를 먼저 돌린다.
--   MaxPressure   그 1초부터 60초마다 찍는다        → 1 + 60(n − 1)초, 61번
--   학습 모델      첫 결정 구간(5초)이 끝난 뒤부터 찍는다 → 6 + 60(n − 1)초, 60번

{{ config(indexes=[{'columns': ['eval_run_id']}]) }}

with halts as (

    select * from {{ ref('stg_gangnam__diag_halts') }}

),

runs as (

    select
        eval_run_id,
        family
    from {{ ref('stg_gangnam__diag_runs') }}

)

select
    halts.eval_run_id,
    {{ surrogate_key(["'realmap_fix'", 'halts.tl_id']) }} as intersection_id,
    halts.snapshot_no,
    case
        when runs.family = 'max_pressure' then 1
        else 6
    end + (halts.snapshot_no - 1) * 60 as sim_time_s,
    halts.halted_vehicles
from halts
inner join runs using (eval_run_id)
