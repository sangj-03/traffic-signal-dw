-- 신호 예측의 두 번째 비교 모델 pooled_plan(여러 날을 모은 계획표)의 채점도 받는다. 모델 설명은 predict/model.py 첫머리.
ALTER TABLE ml.forecast_run DROP CONSTRAINT forecast_run_model_name_check;
ALTER TABLE ml.forecast_run
    ADD CONSTRAINT forecast_run_model_name_check CHECK (model_name IN ('tod_plan', 'last_plan', 'pooled_plan'));
