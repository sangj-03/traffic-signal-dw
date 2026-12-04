"""신호 예측: 시간대별 신호 계획표를 자료로 되살려, API를 부르지 않은 시각의 신호를 맞힌다.

    python -m predict score      아직 채점하지 않은 기록 구간을 채점하고, 지금까지의 자료로 계획표를 다시 만든다
    python -m predict status     채점 현황

- `model.py`  모델과 채점(순수 함수. DB를 모른다)
- `store.py`  마트에서 읽고 ml 스키마에 쓴다
"""

# 모델의 계산 방법을 바꾸면 올린다. 판이 바뀌면 모든 기록 구간을 새 판으로 다시 채점한다(옛 판의 결과는 남는다).
# dbt_project.yml의 vars.forecast_model_version과 같아야 한다(tests/test_predict.py가 확인한다).
MODEL_VERSION = "v1"
