-- 질문 2. 평균이 낮은 방식은 오래 기다리는 차량도 적은가?
--
-- 차량별 대기시간(약 266만 건)에서 실행마다 분포를 내고, 방식별로 평균과 상위 5% 지점을 나란히 둔다.
-- 평균 순위와 상위 5% 순위가 같은지, "p95 ÷ 평균"(꼬리가 얼마나 긴가)이 방식마다 다른지 본다.

select
    maps.map_label                                                  as "맵",
    summary.controller_label                                        as "제어 방식",
    summary.mean_waiting_time_s                                     as "평균(초)",
    summary.mean_p95_waiting_s                                      as "상위 5%(초)",
    round(summary.mean_p95_waiting_s / nullif(summary.mean_waiting_time_s, 0), 1) as "p95 ÷ 평균",
    round(100 * summary.mean_finished_share, 1)                     as "도착(%)",
    rank() over (partition by summary.map_key order by summary.mean_waiting_time_s) as "평균 순위",
    rank() over (partition by summary.map_key order by summary.mean_p95_waiting_s)  as "p95 순위"
from {{ ref('mart_controller_summary') }} as summary
inner join {{ ref('dim_map') }} as maps using (map_key)
where summary.demand_kind = 'random'
  and summary.mean_p95_waiting_s is not null
order by maps.map_label, summary.mean_waiting_time_s
