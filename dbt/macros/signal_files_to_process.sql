{#
    관측 표(fct_signal_state_obs)에 아직 없는 수집 파일의 file_id를 "5, 6" 꼴의 글로 돌려준다. 없으면 "null".

    - 적재 이력(ops.load_file)과 관측 표의 차집합이라서, 파일이 어떤 순서로 들어와도 빠뜨리지 않는다.
    - 내용이 바뀌어 다시 적재된 파일은 file_id가 새로 붙으므로 여기서 새 파일로 잡힌다.
    - 조회 결과를 값으로 적어 넣는 까닭: `file_id in (하위 조회)`는 뷰 안쪽으로 내려가지 못하지만
      `file_id in (5, 6)`은 원본 표의 기본 키 색인까지 내려간다.
#}
{% macro signal_files_to_process() %}
    {% if not execute %}
        {{ return('null') }}
    {% endif %}
    {% set query %}
        select load_file.file_id
        from {{ source('ops', 'load_file') }} as load_file
        where load_file.source_kind = 'tdata_signal_fetches'
          and not exists (
              select 1 from {{ this }} as done where done.file_id = load_file.file_id
          )
        order by load_file.file_id
    {% endset %}
    {% set file_ids = run_query(query).columns[0].values() %}
    {{ return(file_ids | join(', ') if file_ids else 'null') }}
{% endmacro %}
