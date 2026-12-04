-- 증분으로 쌓은 관측 표가, 원본에서 처음부터 다시 만든 것과 한 줄도 다르지 않은가.
--
-- 원본 전체를 다시 펴므로 값이 비싸다. 정해진 시각의 수집 파이프라인에서는 빼고(tag:audit),
-- `make verify-incremental`이나 전체 빌드(`make build`)에서 돈다.

{{ config(tags=['audit']) }}

with rebuilt as (

    select
        state_obs_id,
        fetch_id,
        file_id,
        itst_id,
        direction_code,
        movement_code,
        transmitted_at,
        fetched_at,
        signal_state,
        status_name,
        remaining_s,
        is_remaining_unknown
    from (
        select
            *,
            row_number() over (
                partition by itst_id, direction_code, movement_code, transmitted_at
                order by fetched_at, file_id
            ) as seen_no
        from {{ ref('stg_tdata__signal_states') }}
        where not is_repeat
    ) as states
    where seen_no = 1

),

stored as (

    select
        state_obs_id,
        fetch_id,
        file_id,
        itst_id,
        direction_code,
        movement_code,
        transmitted_at,
        fetched_at,
        signal_state,
        status_name,
        remaining_s,
        is_remaining_unknown
    from {{ ref('fct_signal_state_obs') }}

)

(
    select
        'rebuilt_only' as side,
        *
    from (
        select * from rebuilt
        except
        select * from stored
    ) as missing
)
union all
(
    select
        'stored_only' as side,
        *
    from (
        select * from stored
        except
        select * from rebuilt
    ) as extra
)
