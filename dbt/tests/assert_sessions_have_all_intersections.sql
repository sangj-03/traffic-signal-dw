-- 실시간 신호 API는 호출마다 강남 16개 교차로의 메시지를 돌려줘야 한다.
-- 제어기 하나가 잠깐 응답하지 않는 일은 있을 수 있으므로 한두 번은 넘어가고,
-- 한 기록 구간에서 호출의 5%를 넘게 빠지면 그 구간의 주기 계산을 믿기 어려우므로 실패로 본다.
-- (빠진 횟수 자체는 dim_signal_session.n_incomplete_fetches에 남는다.)

select
    session_no,
    started_at,
    n_fetches,
    n_incomplete_fetches
from {{ ref('dim_signal_session') }}
where n_incomplete_fetches > 0.05 * n_fetches
