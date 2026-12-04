-- 신호 구간은 시간이 거꾸로 가면 안 된다: 끝이 시작보다 앞서거나 길이가 음수인 구간이 없어야 한다.
-- 추정한 시작 시각은 앞 구간의 마지막 관측과 이 구간의 첫 관측 사이에 있어야 한다.

select
    signal_interval_id,
    start_at,
    end_at,
    first_seen_at,
    last_seen_at
from {{ ref('fct_signal_interval') }}
where
    (is_complete and (end_at < start_at or duration_s < 0))
    or start_at > first_seen_at
    or end_at < last_seen_at
