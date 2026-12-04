-- 최근 14일의 알림을 까닭(fingerprint)마다 한 줄로: 가장 최근 문구 · 심각도와 난 횟수.
-- 뷰라서 조회하는 순간의 now()로 계산한다.
with recent as (
    select *
    from {{ source('ops', 'alert') }}
    where raised_at >= now() - interval '14 days'
),

ranked as (
    select
        *,
        row_number() over (partition by fingerprint order by raised_at desc, alert_id desc) as recency_rank,
        count(*) over (partition by fingerprint) as n_times,
        min(raised_at) over (partition by fingerprint) as first_raised_at
    from recent
)

select
    fingerprint,
    kind,
    severity,
    source,
    message,
    run_id,
    first_raised_at,
    raised_at as last_raised_at,
    n_times,
    raised_at >= now() - interval '24 hours' as is_last_24h,
    notified_at is not null as was_notified
from ranked
where recency_rank = 1
