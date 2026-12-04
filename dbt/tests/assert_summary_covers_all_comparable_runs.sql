-- 요약 표에 들어간 실행 수의 합은, 비교에 쓰는 실행(평가 · 진단 중 변경 없는 것) 수와 같아야 한다.
-- 차원을 붙이는 동안 줄이 빠지거나 두 번 세어지면 여기서 걸린다.

with expected as (

    select count(*) as n_runs
    from {{ ref('fct_eval_run') }}
    where
        run_purpose in ('evaluation', 'diagnostic')
        and is_unmodified

),

summarized as (

    select sum(n_runs) as n_runs
    from {{ ref('mart_controller_summary') }}

)

select
    expected.n_runs as expected_runs,
    summarized.n_runs as summarized_runs
from expected
cross join summarized
where expected.n_runs <> summarized.n_runs
