-- 분석 표: 모델 성적의 95% 신뢰구간과, 두 모델을 같은 녹색 시작에서 견준 차이.
--
-- 녹색 시작들은 서로 독립이 아니다. 한 기록 구간 안에서는 같은 계획을 나눠 쓰고, 같은 날에는 제어기의 상태를 나눠 쓴다.
-- 녹색 하나하나를 다시 뽑으면 구간이 실제보다 좁게 나오므로 날을 단위로 다시 뽑는다(날 블록 붓스트랩, 2,000번).
--   mae_s          평균 절대 오차(초) = 뽑힌 날들의 |오차| 합 ÷ 예측한 녹색 시작 수.
--                  중앙값을 날 단위로 다시 뽑으려면 녹색 시작을 모두 펼쳐야 해서 무겁기 때문에 평균을 쓴다.
--   within_2s_pct  2초 안에 맞힌 비율(%). 같은 방식.
--   mae_diff_s     두 모델이 모두 예측한 녹색 시작만 써서 (기준 − 비교)의 평균 절대 오차 차이. 양수면 비교 모델이 더 정확하다.
--                  두 모델을 같은 날로 함께 다시 뽑는다(짝 비교).
-- 뽑는 날은 md5로 정해 두어 같은 자료면 매번 같은 값이 나온다.
-- 날이 5일보다 적으면 구간을 내지 않는다(note에 까닭). 날이 적을 때 붓스트랩 구간은 실제보다 좁게 나오기 때문이다.

{% set n_resamples = 2000 %}
{% set min_days = 5 %}
{% set comparisons = [
    {'baseline': 'last_plan', 'candidate': 'tod_plan'},
    {'baseline': 'tod_plan', 'candidate': 'pooled_plan'},
    {'baseline': 'tod_plan', 'candidate': 'dow_plan'},
] %}

with predicted as (

    select
        model_name,
        session_date,
        session_no,
        itst_id,
        direction_code,
        movement_code,
        green_start_at,
        abs_error_s
    from {{ ref('fct_forecast_green') }}
    where is_predicted

),

-- 모델마다 · 날마다 합
model_days as (

    select
        model_name as subject,
        session_date,
        count(*) as n_greens,
        sum(abs_error_s) as sum_abs_error_s,
        count(*) filter (where abs_error_s <= 2) as n_within_2s
    from predicted
    group by model_name, session_date

),

-- 짝 비교마다 · 날마다 합(두 모델이 모두 예측한 녹색 시작만)
pair_days as (

    {% for comparison in comparisons %}
        select
            '{{ comparison.baseline }} − {{ comparison.candidate }}' as subject,
            baseline.session_date,
            count(*) as n_greens,
            sum(baseline.abs_error_s) as sum_baseline_s,
            sum(candidate.abs_error_s) as sum_candidate_s
        from predicted as baseline
        inner join predicted as candidate
            on
                baseline.session_no = candidate.session_no
                and baseline.itst_id = candidate.itst_id
                and baseline.direction_code = candidate.direction_code
                and baseline.movement_code = candidate.movement_code
                and baseline.green_start_at = candidate.green_start_at
        where
            baseline.model_name = '{{ comparison.baseline }}'
            and candidate.model_name = '{{ comparison.candidate }}'
        group by baseline.session_date
        {% if not loop.last %}union all{% endif %}
    {% endfor %}

),

subject_days as (

    select
        subject,
        session_date
    from model_days

    union all

    select
        subject,
        session_date
    from pair_days

),

numbered as (

    select
        subject,
        session_date,
        row_number() over (partition by subject order by session_date) as day_no,
        count(*) over (partition by subject) as n_days
    from subject_days

),

subjects as (

    select distinct
        subject,
        n_days
    from numbered

),

-- 다시 뽑기 한 번 = 날이 n일이면 n번 뽑는다(같은 날이 여러 번 뽑힐 수 있다)
draws as (

    select
        subjects.subject,
        resamples.resample_no,
        1 + mod(
            ('x' || substr(md5(subjects.subject || ':' || resamples.resample_no || ':' || picks.pick_no), 1, 8))::bit(32)::bigint,
            subjects.n_days
        ) as day_no
    from subjects
    cross join generate_series(1, {{ n_resamples }}) as resamples (resample_no)
    cross join lateral generate_series(1, subjects.n_days) as picks (pick_no)
    where subjects.n_days >= {{ min_days }}

),

drawn as (

    select
        draws.subject,
        draws.resample_no,
        numbered.session_date
    from draws
    inner join numbered
        on
            draws.subject = numbered.subject
            and draws.day_no = numbered.day_no

),

resampled as (

    select
        drawn.subject,
        'mae_s' as metric,
        drawn.resample_no,
        sum(model_days.sum_abs_error_s) / sum(model_days.n_greens) as value
    from drawn
    inner join model_days
        on
            drawn.subject = model_days.subject
            and drawn.session_date = model_days.session_date
    group by drawn.subject, drawn.resample_no

    union all

    select
        drawn.subject,
        'within_2s_pct' as metric,
        drawn.resample_no,
        100.0 * sum(model_days.n_within_2s) / sum(model_days.n_greens) as value
    from drawn
    inner join model_days
        on
            drawn.subject = model_days.subject
            and drawn.session_date = model_days.session_date
    group by drawn.subject, drawn.resample_no

    union all

    select
        drawn.subject,
        'mae_diff_s' as metric,
        drawn.resample_no,
        (sum(pair_days.sum_baseline_s) - sum(pair_days.sum_candidate_s)) / sum(pair_days.n_greens) as value
    from drawn
    inner join pair_days
        on
            drawn.subject = pair_days.subject
            and drawn.session_date = pair_days.session_date
    group by drawn.subject, drawn.resample_no

),

intervals as (

    select
        subject,
        metric,
        count(*) as n_resamples,
        percentile_cont(0.025) within group (order by value) as ci_low,
        percentile_cont(0.975) within group (order by value) as ci_high
    from resampled
    group by subject, metric

),

-- 다시 뽑지 않은 원래 자료의 값
estimates as (

    select
        subject,
        'mae_s' as metric,
        count(*) as n_days,
        sum(n_greens) as n_greens,
        sum(sum_abs_error_s) / sum(n_greens) as estimate
    from model_days
    group by subject

    union all

    select
        subject,
        'within_2s_pct' as metric,
        count(*) as n_days,
        sum(n_greens) as n_greens,
        100.0 * sum(n_within_2s) / sum(n_greens) as estimate
    from model_days
    group by subject

    union all

    select
        subject,
        'mae_diff_s' as metric,
        count(*) as n_days,
        sum(n_greens) as n_greens,
        (sum(sum_baseline_s) - sum(sum_candidate_s)) / sum(n_greens) as estimate
    from pair_days
    group by subject

)

select
    {{ surrogate_key(['estimates.subject', 'estimates.metric']) }} as uncertainty_id,
    estimates.subject,
    estimates.metric,
    estimates.n_days,
    estimates.n_greens,
    round(estimates.estimate::numeric, 2) as estimate,
    round(intervals.ci_low::numeric, 2) as ci_low,
    round(intervals.ci_high::numeric, 2) as ci_high,
    coalesce(intervals.n_resamples, 0) as n_resamples,
    case
        when estimates.n_days < {{ min_days }}
            then '날 ' || estimates.n_days || '일 — {{ min_days }}일이 쌓이면 신뢰구간을 낸다'
        else '95% 구간(날 블록 붓스트랩 {{ n_resamples }}번)'
    end as note
from estimates
left join intervals
    on
        estimates.subject = intervals.subject
        and estimates.metric = intervals.metric
