-- 질문 4. 강남 맵에서 대기시간이 1,000초를 넘은 것은 제어 방식 때문인가, 실험 조건 때문인가?
--
-- 유턴 연결을 다루는 규칙만 바꿔 가며 같은 방식을 다시 돌린 진단 실행을 방식(줄) × 규칙(칸)으로 편다.
-- env는 팀 환경 그대로(유턴 연결이 어느 신호에도 없어 항상 적색)다.

select
    summary.controller_label                                                                as "제어 방식",
    max(summary.mean_waiting_time_s) filter (where summary.uturn_rule = 'env')              as "env: 항상 적색",
    max(summary.mean_waiting_time_s) filter (where summary.uturn_rule = 'left')             as "left: 좌회전 때",
    max(summary.mean_waiting_time_s) filter (where summary.uturn_rule = 'follow')           as "follow: 직진 따라",
    max(summary.mean_waiting_time_s) filter (where summary.uturn_rule = 'always')           as "always: 항상 진행",
    max(round(100 * summary.mean_finished_share, 1)) filter (where summary.uturn_rule = 'env')    as "도착 % (env)",
    max(round(100 * summary.mean_finished_share, 1)) filter (where summary.uturn_rule = 'always') as "도착 % (always)"
from {{ ref('mart_controller_summary') }} as summary
where summary.map_key = 'realmap_fix'
  and summary.uturn_rule in ('env', 'left', 'follow', 'always')
group by summary.controller_label
order by 5 nulls last
