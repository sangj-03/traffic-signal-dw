-- 질문 5. 실제 강남 교차로의 신호는 어떻게 돌아가는가? (시뮬레이션의 고정 주기 80초와 비교할 기준)
--
-- 몇 초 간격의 "지금 상태" 관측을 → 같은 상태가 이어진 구간 → 녹색 주기로 바꾼 표에서 읽는다.
-- 녹색 비율 = 직진 녹색 ÷ 주기.

select
    to_char(plan.session_start_at at time zone 'Asia/Seoul', 'MM-DD HH24:MI')   as "기록 시작",
    plan.session_minutes                                                        as "길이(분)",
    plan.itst_name                                                              as "교차로",
    plan.n_cycles                                                               as "주기 표본",
    plan.median_cycle_s                                                         as "주기(초)",
    plan.median_through_green_s                                                 as "직진 녹색(초)",
    plan.median_left_green_s                                                    as "좌회전 녹색(초)",
    round(100 * plan.median_through_green_s / nullif(plan.median_cycle_s, 0))   as "직진 녹색 비율(%)"
from {{ ref('mart_signal_plan') }} as plan
where plan.n_cycles >= 20
order by plan.median_through_green_s desc
