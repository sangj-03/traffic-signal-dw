-- 신호 계획표에서 칸의 계획이 바뀐 때마다 한 줄: 무엇이 얼마나 바뀌었는가.
-- 이력은 스냅숏(snap_signal_plan, SCD2)에서 읽는다. 원본은 채점 때마다 통째로 다시 쓰이기 때문이다.
-- 계획표의 주말 칸은 토요일과 일요일 · 공휴일 가운데 가장 최근 날에서 배우는데, 토요일과 일요일은 계획이 다르다
-- (2026-12-06 08시: 교차로 16곳 모두 주기가 다름). 그래서 판을 배운 날의 요일 갈래(평일 · 토 · 일 · 공휴일)가 같은 판끼리만
-- 견준다. 그러지 않으면 주말마다 토요일 판과 일요일 판이 번갈아 "바뀜"으로 잡힌다.
-- 위상 차이는 주기가 거의 같을 때(1초 미만 차이)만 뜻이 있어서 그때만 계산하고, 원 위의 차이라 −주기/2 ~ +주기/2로 접는다.

with snapshot_rows as (

    select
        model_version,
        day_type,
        {{ forecast_day_group('source_date') }} as day_group,
        hour,
        itst_id,
        direction_code,
        movement_code,
        cycle_s,
        phase_s,
        green_s,
        source_date,
        dbt_valid_from
    from {{ ref('snap_signal_plan') }}

),

versions as (

    select
        model_version,
        day_type,
        day_group,
        hour,
        itst_id,
        direction_code,
        movement_code,
        cycle_s,
        phase_s,
        green_s,
        source_date,
        dbt_valid_from,
        lag(cycle_s) over cell as previous_cycle_s,
        lag(phase_s) over cell as previous_phase_s,
        lag(green_s) over cell as previous_green_s,
        lag(source_date) over cell as previous_source_date
    from snapshot_rows
    window cell as (
        partition by model_version, day_type, day_group, hour, itst_id, direction_code, movement_code
        order by dbt_valid_from
    )

),

changes as (

    select
        *,
        round(cycle_s - previous_cycle_s, 1) as cycle_change_s,
        case
            when abs(cycle_s - previous_cycle_s) < 1
                then round(mod(mod(phase_s - previous_phase_s + cycle_s / 2, cycle_s) + cycle_s, cycle_s) - cycle_s / 2, 1)
        end as phase_shift_s,
        round(green_s - previous_green_s, 1) as green_change_s
    from versions
    where previous_cycle_s is not null

)

select
    {{ surrogate_key(['model_version', 'day_type', 'hour', 'itst_id', 'direction_code', 'movement_code', 'dbt_valid_from']) }}
        as plan_change_id,
    model_version,
    day_type,
    day_group,
    hour,
    itst_id,
    direction_code,
    movement_code,
    dbt_valid_from as changed_at,
    previous_source_date,
    source_date,
    previous_cycle_s,
    cycle_s,
    cycle_change_s,
    phase_shift_s,
    green_change_s,
    -- 예측을 크게 바꿀 만한 바뀜: 주기 2초 이상, 위상 5초 이상(예측 채점의 "빗나간 교차로" 기준과 같다), 녹색 3초 이상
    coalesce(
        abs(cycle_change_s) >= 2
        or abs(phase_shift_s) >= 5
        or abs(green_change_s) >= 3,
        false
    ) as is_material_change
from changes
