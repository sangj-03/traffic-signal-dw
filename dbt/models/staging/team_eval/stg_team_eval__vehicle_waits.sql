-- 차량별 대기시간 파일 1개 = 실행 1회. 파일 이름에서 실행을 가리키는 값을 꺼낸다.
--   team_eval/<평가 묶음>/waiting/<방식>/<교통량>.npy                      MaxPressure 등
--   team_eval/<평가 묶음>/waiting/<방식>/<교통량>_offset<k>.npy            고정 주기(오프셋 시드)
--   team_eval/<평가 묶음>/waiting/<방식>/<교통량>_train<s>_round<r>.npy    학습 모델

with source as (

    select
        waits.file_id,
        waits.n_vehicles,
        waits.waits,
        files.rel_path,
        regexp_match(
            files.rel_path,
            '^team_eval/(.+)/waiting/([^/]+)/(seed_[0-9]+)(_offset([0-9]+)|_train([0-9]+)_round([0-9]+))?\.npy$'
        ) as parts
    from {{ source('raw', 'team_eval_vehicle_waits') }} as waits
    inner join {{ source('ops', 'load_file') }} as files using (file_id)

),

renamed as (

    select
        file_id,
        rel_path,
        parts[1]            as eval_set_key,
        parts[2]            as method_key,
        parts[3]            as demand_name,
        parts[6]::integer   as train_seed,
        parts[7]::integer   as train_round,
        parts[5]::integer   as offset_seed,
        n_vehicles,
        waits
    from source

)

select
    {{ surrogate_key(["'team_eval'", 'eval_set_key', 'method_key', 'demand_name', 'train_seed', 'train_round', 'offset_seed']) }} as eval_run_id,
    *
from renamed
