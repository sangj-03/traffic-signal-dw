-- 사실 표: 신호 상태 관측 1건 = 교차로 × 방향 × 동작 × 제어기가 보낸 시각.
--
-- 이 프로젝트에서 하나뿐인 증분 모델이다. 수집이 돌면 날마다 약 15만 줄씩 늘고,
-- 넓은 JSON을 긴 꼴로 펴는 일(stg_tdata__signal_states)이 전체 빌드에서 가장 무겁기 때문이다.
--
--   단위    파일. 적재기가 파일 단위로 넣고 바꾸므로 이 표도 "아직 없는 파일"만 펴서 넣는다.
--   다시 돌려도 같다   같은 file_id가 다시 오면 그 파일의 줄을 지우고 넣는다(delete+insert).
--   사라진 파일   내용이 바뀌어 다시 적재된 파일의 옛 줄은 먼저 지운다(pre_hook).
--   중복    같은 파일 안에서 다시 받은 메시지는 정제 층이 표시한다(is_repeat).
--           서로 다른 파일에 걸친 같은 메시지는 여기서 먼저 받은 것만 남긴다.
--   확인    전체를 다시 만든 것과 같은지는 tests/audit/assert_signal_obs_equals_full_rebuild.sql이 본다.
--
-- 전체를 다시 만들려면: dbt build --select fct_signal_state_obs+ --full-refresh

-- depends_on: {{ source('ops', 'load_file') }}

{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='file_id',
    on_schema_change='fail',
    pre_hook="{% if is_incremental() %}delete from {{ this }} as obs where not exists (select 1 from {{ source('ops', 'load_file') }} as load_file where load_file.file_id = obs.file_id){% endif %}",
    indexes=[
        {'columns': ['itst_id', 'direction_code', 'movement_code', 'transmitted_at']},
        {'columns': ['file_id']},
        {'columns': ['fetch_id']},
    ]
) }}

with states as (

    select *
    from {{ ref('stg_tdata__signal_states') }}
    where
        not is_repeat
        {% if is_incremental() %}
            and file_id in ({{ signal_files_to_process() }})
        {% endif %}

),

first_seen as (

    select
        *,
        row_number() over (
            partition by itst_id, direction_code, movement_code, transmitted_at
            order by fetched_at, file_id
        ) as seen_no
    from states

)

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
from first_seen
where
    seen_no = 1
    {% if is_incremental() %}
        -- 앞서 넣은 파일에서 이미 본 메시지는 넣지 않는다
        and not exists (
            select 1
            from {{ this }} as earlier
            where
                earlier.itst_id = first_seen.itst_id
                and earlier.direction_code = first_seen.direction_code
                and earlier.movement_code = first_seen.movement_code
                and earlier.transmitted_at = first_seen.transmitted_at
        )
    {% endif %}
