-- 차량별 대기시간 배열은 실행 결과표와 맞아야 한다.
--   배열 길이 = 맵에 들어온 차량 수
--   배열 평균 = 결과표의 평균 대기시간(반올림 차이 0.01초까지)
-- 격자 · 공개 맵 평가 실행은 모두 차량별 기록이 있어야 한다.

select
    runs.eval_run_id,
    runs.eval_set_key,
    runs.vehicles_inserted,
    distributions.n_vehicles,
    runs.avg_waiting_time_s,
    distributions.mean_waiting_s
from {{ ref('fct_eval_run') }} as runs
left join {{ ref('fct_eval_run_wait_dist') }} as distributions using (eval_run_id)
where
    runs.suite = 'team_eval'
    and (
        distributions.eval_run_id is null
        or distributions.n_vehicles <> runs.vehicles_inserted
        or abs(distributions.mean_waiting_s - runs.avg_waiting_time_s) > 0.01
    )
