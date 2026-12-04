-- 차량 수는 음수가 아니고, 도착한 차량이 들어온 차량보다 많을 수 없다.

select
    eval_run_id,
    vehicles_inserted,
    vehicles_finished,
    vehicles_not_inserted
from {{ ref('fct_eval_run') }}
where
    vehicles_inserted < 0
    or vehicles_finished < 0
    or vehicles_not_inserted < 0
    or vehicles_finished > vehicles_inserted
