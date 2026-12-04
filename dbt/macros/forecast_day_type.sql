{#
    요일 종류: 토 · 일 · 공휴일(참조 표 public_holidays)은 weekend, 나머지는 weekday.
    신호 예측 코드(predict/model.py의 day_type)와 같은 규칙이다.
#}
{% macro forecast_day_type(date_expr) -%}
case
    when extract(isodow from {{ date_expr }}) in (6, 7)
      or {{ date_expr }} in (select holiday_date from {{ ref('public_holidays') }})
        then 'weekend'
    else 'weekday'
end
{%- endmacro %}
