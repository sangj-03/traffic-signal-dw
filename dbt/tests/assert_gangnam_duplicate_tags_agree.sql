-- 강남 진단 결과표 두 곳에 같은 실행(tag)이 적힌 경우가 있다. 정제 층은 그중 하나만 남기므로,
-- 버린 줄과 남긴 줄의 결과가 같은지 확인한다. 다르면 어느 쪽이 맞는지 사람이 정해야 한다.

with copies as (

    select
        payload ->> 'tag'                           as run_tag,
        (payload ->> 'waiting')::numeric            as avg_waiting_time_s,
        (payload ->> 'vehicles')::integer           as vehicles_inserted,
        (payload ->> 'finished')::integer           as vehicles_finished
    from {{ source('raw', 'gangnam_diag_runs') }}

)

select
    run_tag,
    count(*)                                as n_copies,
    min(avg_waiting_time_s)                 as min_waiting_s,
    max(avg_waiting_time_s)                 as max_waiting_s
from copies
group by run_tag
having count(*) > 1
   and (
       max(avg_waiting_time_s) - min(avg_waiting_time_s) > 0.001
       or min(vehicles_inserted) <> max(vehicles_inserted)
       or min(vehicles_finished) <> max(vehicles_finished)
   )
