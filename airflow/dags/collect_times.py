"""실시간 신호를 받는 시각표(한국 시간).

- 08시는 매일 받는다. 날마다 같은 시각을 받아야 "어제의 신호로 오늘을 맞히는가"를 매일 채점할 수 있다.
- 나머지 두 번은 12일 주기로 하루 24시간을 돈다. 그날이 주기의 몇째 날인지는 날짜(일)로 정한다:
  1 · 13 · 25일이 첫째 날, 2 · 14 · 26일이 둘째 날, … 12 · 24일이 열두째 날.
  첫째 날 00 · 12시, 둘째 날 01 · 13시처럼 날마다 한 시간씩 늦어지고, 08시가 겹치는 아홉째 날만 퇴근 시간대(18시)를 한 번 더 받는다.
- 하루에 세 번 × 300회 = 900회로, API 한도(하루 1,000회) 안이다.

시간대마다 신호 계획(주기 · 녹색 시간)이 바뀌므로, 고정된 세 시각만 받으면 나머지 시간대의 신호는 끝내 모른다.
이 표대로 받으면 12일마다 24시간이 한 번씩 채워지고, 주기가 12일이라 같은 시각이 다음 번에는 다른 요일에 걸린다.

이 파일은 수집 일정(signal_pipeline.py)과 검사(tests/test_predict.py)가 함께 읽는다.
앞으로 7일의 시각 보기: python airflow/dags/collect_times.py (또는 make schedule)
"""

from __future__ import annotations

from datetime import date

FIXED_HOURS: tuple[int, ...] = (8,)
CYCLE_DAYS = 12

# 주기의 몇째 날 → 그날 더 받는 두 시각
ROTATING_HOURS: dict[int, tuple[int, int]] = {
    1: (0, 12),
    2: (1, 13),
    3: (2, 14),
    4: (3, 15),
    5: (4, 16),
    6: (5, 17),
    7: (6, 18),
    8: (7, 19),
    9: (18, 20),  # 08시는 매일 받으므로 대신 퇴근 시간대를 한 번 더
    10: (9, 21),
    11: (10, 22),
    12: (11, 23),
}


def cycle_day(day: date) -> int:
    """그날이 12일 주기의 몇째 날인가(1~12)."""
    return (day.day - 1) % CYCLE_DAYS + 1


def hours_on(day: date) -> tuple[int, ...]:
    """그날 받는 시각들(오름차순)."""
    return tuple(sorted(set(FIXED_HOURS) | set(ROTATING_HOURS[cycle_day(day)])))


def cron_expressions() -> list[str]:
    """시각표를 cron 식으로. 첫째는 매일 받는 시각, 나머지는 주기의 날마다 하나씩."""
    fixed = ",".join(str(h) for h in FIXED_HOURS)
    crons = [f"0 {fixed} * * *"]
    for k, hours in sorted(ROTATING_HOURS.items()):
        days = ",".join(str(d) for d in range(k, 32, CYCLE_DAYS))
        crons.append(f"0 {','.join(str(h) for h in sorted(hours))} {days} * *")
    return crons


if __name__ == "__main__":
    from datetime import datetime, timedelta, timezone

    today = datetime.now(timezone(timedelta(hours=9))).date()
    for offset in range(7):
        day = today + timedelta(days=offset)
        hours = " · ".join(f"{hour:02d}:00" for hour in hours_on(day))
        print(f"{day:%m-%d}({'월화수목금토일'[day.weekday()]})  주기의 {cycle_day(day):2d}째 날  {hours}")
