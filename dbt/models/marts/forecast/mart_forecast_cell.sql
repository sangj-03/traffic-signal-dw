-- 분석 표: 칸(모델 × 교차로 × 요일 종류 × 시) 하나의 성적. 칸마다 자료가 얼마나 쌓였고, 예측한 녹색을 얼마나 맞혔는지.
-- 시는 녹색이 켜진 시각(한국 시간)의 시다. 오차는 예측이 있었던 녹색만 센다(범위 밖이면 오차가 비어 있다).
-- 전체 중앙값 하나로는 안 보이는 것을 본다: 어느 칸이 아직 한 번밖에 안 맞혀 봤는지, 어느 칸이 늘 한쪽으로 치우치는지.

with greens as (

    select
        model_name,
        itst_id,
        day_type,
        extract(hour from green_start_at at time zone 'Asia/Seoul')::integer as hour,
        session_no,
        session_date,
        is_predicted,
        error_s,
        abs_error_s
    from {{ ref('fct_forecast_green') }}

),

cells as (

    select
        model_name,
        itst_id,
        day_type,
        hour,
        count(distinct session_no) as n_sessions,
        count(distinct session_date) filter (where is_predicted) as n_days_predicted,
        count(*) as n_greens,
        count(*) filter (where is_predicted) as n_predicted,
        percentile_cont(0.5) within group (order by abs_error_s) as median_abs_error_s,
        percentile_cont(0.9) within group (order by abs_error_s) as p90_abs_error_s,
        avg((abs_error_s <= 2)::integer) as within_2s_share,
        percentile_cont(0.5) within group (order by error_s) as median_signed_error_s,
        max(session_date) as last_session_date
    from greens
    group by model_name, itst_id, day_type, hour

)

select
    {{ surrogate_key(['cells.model_name', 'cells.itst_id', 'cells.day_type', 'cells.hour']) }} as forecast_cell_id,
    cells.model_name,
    cells.itst_id,
    intersections.itst_name,
    cells.day_type,
    cells.hour,
    cells.n_sessions,
    cells.n_days_predicted,
    cells.n_greens,
    cells.n_predicted,
    round(100.0 * cells.n_predicted / cells.n_greens, 1) as coverage_pct,
    round(cells.median_abs_error_s::numeric, 2) as median_abs_error_s,
    round(cells.p90_abs_error_s::numeric, 2) as p90_abs_error_s,
    round(100 * cells.within_2s_share, 1) as within_2s_pct,
    round(cells.median_signed_error_s::numeric, 2) as median_signed_error_s,
    cells.last_session_date
from cells
left join {{ ref('dim_intersection') }} as intersections
    on
        intersections.map_key = 'realmap_fix'
        and cells.itst_id = intersections.itst_id
