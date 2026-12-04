{#
    여러 열을 묶은 값이 한 번씩만 나오는지 본다(표의 알갱이 확인).
    쓰는 법(모델 단위):
        data_tests:
          - unique_combination:
              arguments:
                columns: [train_run_id, round_no]
#}
{% test unique_combination(model, columns) %}

select
    {{ columns | join(', ') }},
    count(*) as n_rows
from {{ model }}
group by {{ columns | join(', ') }}
having count(*) > 1

{% endtest %}
