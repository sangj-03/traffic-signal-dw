-- 서로 다른 원본 두 개를 맞대는 검사.
-- 평가 결과표에 적힌 "평가에 쓴 라운드"가, 학습 기록에서 검증 대기시간이 가장 낮은 라운드와 같아야 한다.
-- 다르면 가중치 파일(best.pt)이 학습 기록과 다른 실행에서 왔거나, 고르는 기준이 바뀐 것이다.

select distinct
    runs.checkpoint_path,
    runs.train_round            as evaluated_round,
    train_runs.selected_round   as selected_round
from {{ ref('fct_eval_run') }} as runs
inner join {{ ref('dim_train_run') }} as train_runs
    on runs.checkpoint_path = train_runs.weights_dir || '/best.pt'
where runs.train_round is not null
  and runs.train_round <> train_runs.selected_round
