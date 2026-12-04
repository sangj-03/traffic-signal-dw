-- 가중치 파일로 돌린 실행(평가 · 강남 진단)은 그 가중치의 학습 기록(dim_train_run)이 있어야 한다.
-- 없으면 "이 결과가 어느 학습에서 나왔나"를 추적할 수 없다.

select distinct runs.checkpoint_path
from {{ ref('fct_eval_run') }} as runs
left join {{ ref('dim_train_run') }} as train_runs
    on runs.checkpoint_path = train_runs.weights_dir || '/best.pt'
where
    runs.checkpoint_path is not null
    and train_runs.train_run_id is null
