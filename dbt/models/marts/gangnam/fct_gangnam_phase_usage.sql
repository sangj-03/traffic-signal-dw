-- 사실 표: 강남 진단 실행 1회 × 신호 교차로 1곳 × 신호 번호 1개의 사용 비중.
-- 원본은 교차로마다 {"0": 0.43, "1": 0.21, ...} 꼴의 객체다.

with signals as (

    select * from {{ ref('stg_gangnam__diag_signals') }}

)

select
    signals.eval_run_id,
    {{ surrogate_key(["'realmap_fix'", 'signals.tl_id']) }} as intersection_id,
    share.key::integer                                      as phase_no,
    split_part(signals.phase_names, ',', share.key::integer + 1) as phase_name,
    (share.value #>> '{}')::numeric                         as time_share
from signals
cross join lateral jsonb_each(signals.phase_share) as share (key, value)
