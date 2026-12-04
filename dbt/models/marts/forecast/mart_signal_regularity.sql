-- 분석 표: 신호가 하루 안에서 얼마나 규칙적으로 도는가(칸 = 교차로 × 방향 × 동작 × 날 × 시).
-- 주기와 녹색 시간의 사분위 범위(IQR, 가운데 절반이 퍼진 폭)를 본다. 정해진 계획으로 도는 신호는 IQR이 0에 가깝고,
-- 차량을 감지해 바뀌는 신호는 넓다. 시간대 계획표 모델은 앞의 경우에만 잘 맞을 수 있으므로, 예측 오차를 읽을 때 함께 본다.
-- 날을 칸에 넣는 까닭: 날이 바뀌며 계획이 바뀐 것(예: 12/4 13시의 네 곳, 160초 → 약 147초)을 "불규칙"으로 세지 않기 위해서다.
-- 날 사이의 바뀜은 mart_signal_plan_changes와 mart_forecast_cell의 부호 있는 오차가 본다.
-- 녹색 시작은 몇 초 간격의 관측으로 추정한 값이라 간격 하나에 ±2~3초 흔들림이 있다. 그래서 IQR 2초까지는 고정 계획으로 본다.

with cycles as (

    select
        itst_id,
        direction_code,
        movement_code,
        (green_start_at at time zone 'Asia/Seoul')::date as green_date,
        extract(hour from green_start_at at time zone 'Asia/Seoul')::integer as hour,
        cycle_s,
        green_s
    from {{ ref('fct_signal_cycle') }}
    where cycle_s between 40 and 300

),

cells as (

    select
        itst_id,
        direction_code,
        movement_code,
        green_date,
        hour,
        count(*) as n_cycles,
        percentile_cont(0.5) within group (order by cycle_s) as median_cycle_s,
        percentile_cont(0.75) within group (order by cycle_s)
        - percentile_cont(0.25) within group (order by cycle_s) as cycle_iqr_s,
        percentile_cont(0.5) within group (order by green_s) as median_green_s,
        percentile_cont(0.75) within group (order by green_s)
        - percentile_cont(0.25) within group (order by green_s) as green_iqr_s
    from cycles
    group by itst_id, direction_code, movement_code, green_date, hour

)

select
    {{ surrogate_key(['itst_id', 'direction_code', 'movement_code', 'green_date', 'hour']) }} as regularity_cell_id,
    itst_id,
    direction_code,
    movement_code,
    green_date,
    {{ forecast_day_type('green_date') }} as day_type,
    hour,
    n_cycles,
    round(median_cycle_s::numeric, 1) as median_cycle_s,
    round(cycle_iqr_s::numeric, 1) as cycle_iqr_s,
    round(median_green_s::numeric, 1) as median_green_s,
    round(green_iqr_s::numeric, 1) as green_iqr_s,
    coalesce(cycle_iqr_s <= 2 and n_cycles >= 5, false) as is_fixed_time
from cells
