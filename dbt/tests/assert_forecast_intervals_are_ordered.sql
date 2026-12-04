-- 신뢰구간은 아래 끝이 위 끝보다 작거나 같아야 하고, 날이 모자라 구간을 내지 않은 줄은 두 끝이 모두 비어 있어야 한다.
{{ config(tags=['forecast']) }}

select
    subject,
    metric,
    n_days,
    ci_low,
    ci_high
from {{ ref('mart_forecast_uncertainty') }}
where
    ci_low > ci_high
    or (ci_low is null) <> (ci_high is null)
    or (n_resamples = 0) <> (ci_low is null)
