{#
    dow_plan의 요일 갈래: 일요일 · 공휴일(참조 표 public_holidays)은 sunday_holiday, 토요일은 saturday, 나머지는 weekday.
    신호 예측 코드(predict/model.py의 day_group)와 같은 규칙이다. 토요일인 공휴일은 공휴일로 센다.
#}
{% macro forecast_day_group(date_expr) -%}
case
    when extract(isodow from {{ date_expr }}) = 7
      or {{ date_expr }} in (select holiday_date from {{ ref('public_holidays') }})
        then 'sunday_holiday'
    when extract(isodow from {{ date_expr }}) = 6
        then 'saturday'
    else 'weekday'
end
{%- endmacro %}
