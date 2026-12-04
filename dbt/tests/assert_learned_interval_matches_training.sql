-- 학습 모델의 결정 간격은 합치는 모델(int_eval_runs_unioned)에 5초로 적혀 있다.
-- 학습 설정에 적힌 값과 다르면 그 상수가 틀린 것이다.

select distinct
    runs.checkpoint_path,
    controllers.decision_interval_s     as interval_in_dimension,
    train_runs.decision_interval_s      as interval_in_training
from {{ ref('fct_eval_run') }} as runs
inner join {{ ref('dim_controller') }} as controllers using (controller_id)
inner join {{ ref('dim_train_run') }} as train_runs
    on runs.checkpoint_path = train_runs.weights_dir || '/best.pt'
where controllers.decision_interval_s is distinct from train_runs.decision_interval_s
