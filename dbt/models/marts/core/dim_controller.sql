-- 신호 제어 방식 1개 = (계열, 학습한 맵, 결정 간격).
-- 학습 시드와 고른 라운드는 실행마다 다르므로 사실 표에 둔다.

with distinct_controllers as (

    select distinct
        family,
        trained_on_map,
        decision_interval_s
    from {{ ref('int_eval_runs_unioned') }}

),

maps as (

    select map_key, map_label from {{ ref('map_catalog') }}

)

select
    {{ surrogate_key(['controllers.family', 'controllers.trained_on_map', 'controllers.decision_interval_s']) }} as controller_id,
    controllers.family,
    case controllers.family
        when 'fixed_time' then '고정 주기'
        when 'observed_program' then '실제 신호(관측 프로그램)'
        when 'max_pressure' then 'MaxPressure'
        when 'colight' then 'CoLight'
        when 'twohop_colight' then '2-hop CoLight'
    end                                                     as family_label,
    controllers.family in ('colight', 'twohop_colight')     as is_learned,
    controllers.trained_on_map,
    controllers.decision_interval_s,
    case
        when controllers.family = 'fixed_time' then '고정 주기'
        when controllers.family = 'observed_program' then '실제 신호(관측 프로그램)'
        when controllers.family = 'max_pressure' then 'MaxPressure ' || controllers.decision_interval_s || '초'
        when controllers.family = 'colight' then 'CoLight (' || maps.map_label || ' 학습)'
        when controllers.family = 'twohop_colight' then '2-hop CoLight (' || maps.map_label || ' 학습)'
    end                                                     as controller_label
from distinct_controllers as controllers
left join maps on maps.map_key = controllers.trained_on_map
