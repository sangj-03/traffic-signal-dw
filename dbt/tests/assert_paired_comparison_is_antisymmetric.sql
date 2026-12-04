-- 짝 비교 표의 자기 점검: (A, B)의 차이와 (B, A)의 차이는 부호만 달라야 한다.

select
    forward.map_key,
    forward.demand_kind,
    forward.uturn_rule,
    forward.controller_a_label,
    forward.controller_b_label,
    forward.mean_diff_s             as a_minus_b,
    backward.mean_diff_s            as b_minus_a
from {{ ref('mart_paired_comparison') }} as forward
left join {{ ref('mart_paired_comparison') }} as backward
    on backward.map_key = forward.map_key
    and backward.demand_kind = forward.demand_kind
    and backward.uturn_rule = forward.uturn_rule
    and backward.controller_a_id = forward.controller_b_id
    and backward.controller_b_id = forward.controller_a_id
where backward.map_key is null
   or abs(forward.mean_diff_s + backward.mean_diff_s) > 0.011
   or forward.n_demand_sets <> backward.n_demand_sets
