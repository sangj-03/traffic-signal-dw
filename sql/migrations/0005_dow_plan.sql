-- 신호 예측의 세 번째 비교 모델 dow_plan(요일을 평일 · 토요일 · 일요일 세 갈래로 나눈 계획표)의 채점도 받는다.
-- 모델 설명은 predict/model.py 첫머리, 더한 까닭과 채점을 시작하는 시각은 docs/decisions.md 23절.
ALTER TABLE ml.forecast_run DROP CONSTRAINT forecast_run_model_name_check;
ALTER TABLE ml.forecast_run
    ADD CONSTRAINT forecast_run_model_name_check CHECK (model_name IN ('tod_plan', 'last_plan', 'pooled_plan', 'dow_plan'));
