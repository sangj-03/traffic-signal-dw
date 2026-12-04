-- 증분 모델이 파일을 빠뜨리지 않았는가.
-- 새 메시지가 하나라도 있는 수집 파일은 관측 표에 줄이 있어야 한다. 값이 싸서 매번 돈다.

select file_id
from {{ ref('fct_signal_fetch') }}
group by file_id
having sum(n_new_messages) > 0

except

select distinct file_id
from {{ ref('fct_signal_state_obs') }}
