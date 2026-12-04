-- 질문 1. 두 칸 떨어진 이웃 정보(2-hop)를 더하면 대기시간이 줄어드는가?
--
-- 같은 맵에서 학습한 2-hop CoLight와 CoLight를, 같은 교통량 세트끼리 짝지어 비교한다.
-- 평균 차이만 보면 세트마다 다른 혼잡도에 묻히므로, 세트별 차이의 95% 신뢰 구간을 함께 본다.
-- 구간이 0을 포함하면 "차이가 있다"고 말하기 어렵다.

select
    maps.map_label                                          as "평가 맵",
    comparison.demand_kind                                  as "교통량",
    trained.map_label                                       as "학습 맵",
    comparison.n_demand_sets                                as "세트 수",
    comparison.mean_waiting_b_s                             as "CoLight(초)",
    comparison.mean_waiting_a_s                             as "2-hop(초)",
    comparison.mean_diff_s                                  as "차이(초)",
    comparison.ci95_low_s                                   as "95% 아래",
    comparison.ci95_high_s                                  as "95% 위",
    case
        when comparison.ci95_low_s is null then '세트 1개: 판단 보류'
        when comparison.ci95_low_s > 0 then '2-hop이 더 김'
        when comparison.ci95_high_s < 0 then '2-hop이 더 짧음'
        else '구간이 0을 포함'
    end                                                     as "읽는 법"
from {{ ref('mart_paired_comparison') }} as comparison
inner join {{ ref('dim_controller') }} as a on a.controller_id = comparison.controller_a_id
inner join {{ ref('dim_controller') }} as b on b.controller_id = comparison.controller_b_id
inner join {{ ref('dim_map') }} as maps on maps.map_key = comparison.map_key
inner join {{ ref('dim_map') }} as trained on trained.map_key = a.trained_on_map
where a.family = 'twohop_colight'
  and b.family = 'colight'
  and a.trained_on_map = b.trained_on_map
  and comparison.uturn_rule in ('none', 'always')
order by comparison.n_demand_sets desc, maps.map_label, trained.map_label
