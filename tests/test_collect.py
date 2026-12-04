"""수집기 검사. 실제 API는 부르지 않는다(가짜 응답 · 가짜 시계)."""

from __future__ import annotations

import gzip
import json
import urllib.error
from datetime import datetime
from pathlib import Path

import pytest

from ingest.collect import (
    KST,
    DailyQuota,
    FetchResult,
    RateLimited,
    collect_window,
    finalize_part,
    make_fetcher,
    redact,
)

KEY = "s3cret/key+with=odd&chars"
T0 = datetime(2026, 12, 4, 8, 0, 0, tzinfo=KST).timestamp()  # 한국 시간 12/4 08:00:00


class FakeClock:
    """sleep을 부르면 시간이 그만큼 흐르는 시계."""

    def __init__(self, start: float = T0) -> None:
        self.now = start
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def read_lines(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def ok_fetch(rows=None, remaining=None):
    def fetch() -> FetchResult:
        return FetchResult(rows=rows if rows is not None else [{"itstId": "2212"}], n_received=294, remaining=remaining)

    return fetch


@pytest.fixture
def out_root(tmp_path: Path) -> Path:
    return tmp_path / "lake" / "tdata_signal"


def quota_for(out_root: Path, clock: FakeClock, max_calls: int = 950) -> DailyQuota:
    return DailyQuota(out_root / "_quota", max_calls=max_calls, clock=clock)


# ───────── 키 가리기 ─────────


def test_redact_removes_the_key_in_plain_and_url_forms():
    import urllib.parse

    text = f"GET https://x/api?apikey={urllib.parse.quote_plus(KEY)} failed; raw={KEY}; q={urllib.parse.quote(KEY, safe='')}"
    cleaned = redact(text, KEY)
    assert KEY not in cleaned
    assert urllib.parse.quote_plus(KEY) not in cleaned
    assert cleaned.count("<KEY>") == 3


# ───────── API 호출 ─────────


class FakeResponse:
    def __init__(self, body: bytes, headers: dict | None = None) -> None:
        self.body, self.headers = body, headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self) -> bytes:
        return self.body


def opener_returning(body, headers=None):
    seen = {}

    def opener(request, timeout):
        seen["url"] = request.full_url
        seen["agent"] = request.get_header("User-agent")
        return FakeResponse(body if isinstance(body, bytes) else json.dumps(body).encode(), headers)

    opener.seen = seen
    return opener


def opener_raising(make_exc):
    def opener(request, timeout):
        raise make_exc(request.full_url)

    return opener


def test_fetch_keeps_only_map_intersections_and_drops_empty_fields():
    received = [
        {"itstId": "2212", "itstNm": "선릉역", "ntStsgStatNm": "stop-And-Remain", "ntPdsgStatNm": None},
        {"itstId": "9999", "itstNm": "맵에 없는 곳"},
        "목록에 섞인 이상한 값",
    ]
    opener = opener_returning(received, {"X-RateLimit-Remaining": "941"})
    result = make_fetcher(KEY, opener=opener)()

    assert result.rows == [{"itstId": "2212", "itstNm": "선릉역", "ntStsgStatNm": "stop-And-Remain"}]
    assert result.n_received == 3
    assert result.remaining == 941
    assert "sggCd=11230" in opener.seen["url"] and "numOfRows=1000" in opener.seen["url"]
    assert opener.seen["agent"] == "signal-collector"  # 사람이나 프로젝트를 알 수 있는 값을 보내지 않는다


def test_fetch_can_keep_every_intersection():
    opener = opener_returning([{"itstId": "2212"}, {"itstId": "9999"}])
    result = make_fetcher(KEY, itst_ids=None, opener=opener)()
    assert [row["itstId"] for row in result.rows] == ["2212", "9999"]
    assert result.remaining is None  # 머리글이 없으면 모름


def test_http_429_means_rate_limited():
    opener = opener_raising(lambda url: urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None))
    with pytest.raises(RateLimited):
        make_fetcher(KEY, opener=opener)()


@pytest.mark.parametrize(
    "make_exc",
    [
        lambda url: urllib.error.HTTPError(url, 500, "Server Error", {}, None),
        lambda url: urllib.error.URLError(f"cannot reach {url}"),
        lambda url: TimeoutError(f"timed out: {url}"),
    ],
)
def test_errors_never_carry_the_key(make_exc):
    with pytest.raises(RuntimeError) as raised:
        make_fetcher(KEY, opener=opener_raising(make_exc))()
    text = (
        str(raised.value) + repr(raised.value.__cause__) + repr(raised.value.__context__ if not raised.value.__suppress_context__ else None)
    )
    assert KEY not in text and "apikey=s3cret" not in text


@pytest.mark.parametrize("body", [b"<html>gateway error</html>", json.dumps({"error": "bad", "apikey": KEY}).encode()])
def test_unexpected_bodies_are_errors_without_the_key(body):
    with pytest.raises(RuntimeError) as raised:
        make_fetcher(KEY, opener=opener_returning(body))()
    assert KEY not in str(raised.value)


# ───────── 하루 호출 수 ─────────


def test_quota_counts_up_to_the_limit_and_survives_restart(out_root: Path):
    clock = FakeClock()
    quota = quota_for(out_root, clock, max_calls=3)
    assert [quota.try_reserve() for _ in range(4)] == [True, True, True, False]
    assert quota_for(out_root, clock, max_calls=3).calls == 3  # 새로 떠도 이어진다
    assert quota_for(out_root, clock, max_calls=3).try_reserve() is False


def test_quota_starts_over_on_the_next_korean_day(out_root: Path):
    clock = FakeClock(datetime(2026, 12, 4, 23, 59, 50, tzinfo=KST).timestamp())
    quota = quota_for(out_root, clock, max_calls=1)
    assert quota.try_reserve() is True and quota.try_reserve() is False
    clock.sleep(20)  # 자정을 넘김
    assert quota.try_reserve() is True
    assert sorted(p.name for p in (out_root / "_quota").glob("*.json")) == ["2026-12-04.json", "2026-12-05.json"]


def test_quota_closes_the_day_when_the_api_says_little_is_left(out_root: Path):
    quota = DailyQuota(out_root / "_quota", max_calls=950, remaining_floor=30, clock=FakeClock())
    assert quota.note_remaining(31) is True
    assert quota.note_remaining(30) is False
    assert quota.try_reserve() is False


def test_quota_cannot_be_set_above_the_api_limit(out_root: Path):
    with pytest.raises(ValueError):
        DailyQuota(out_root / "_quota", max_calls=1001)


# ───────── 수집 ─────────


def test_window_calls_on_schedule_and_writes_one_gzip_file(out_root: Path):
    clock = FakeClock()
    result = collect_window(
        fetch=ok_fetch(), out_root=out_root, quota=quota_for(out_root, clock), duration_s=15, interval_s=3, clock=clock, sleep=clock.sleep
    )

    assert (result.calls, result.saved, result.errors, result.stop_reason) == (5, 5, 0, "duration")
    assert result.path == out_root / "dt=2026-12-04" / "rec_080000.jsonl.gz"  # 한국 시간으로 이름을 붙인다
    lines = read_lines(result.path)
    assert [line["fetch_ms"] for line in lines] == [int((T0 + 3 * i) * 1000) for i in range(5)]
    assert lines[0]["rows"] == [{"itstId": "2212"}]
    assert not list(out_root.glob("dt=*/*.part"))
    assert result.calls_today == 5


def test_slow_responses_do_not_cause_a_burst(out_root: Path):
    clock = FakeClock()

    def slow_fetch() -> FetchResult:
        clock.now += 7  # 응답이 간격(3초)보다 오래 걸림
        return FetchResult(rows=[], n_received=0, remaining=None)

    result = collect_window(
        fetch=slow_fetch, out_root=out_root, quota=quota_for(out_root, clock), duration_s=21, interval_s=3, clock=clock, sleep=clock.sleep
    )
    assert result.calls == 3  # 0초, 7초, 14초 — 밀린 만큼 몰아서 부르지 않는다
    assert clock.slept == []


def test_window_stops_at_the_daily_quota_and_the_next_window_calls_nothing(out_root: Path):
    clock = FakeClock()
    first = collect_window(
        fetch=ok_fetch(),
        out_root=out_root,
        quota=quota_for(out_root, clock, max_calls=3),
        duration_s=60,
        interval_s=3,
        clock=clock,
        sleep=clock.sleep,
    )
    assert (first.calls, first.saved, first.stop_reason) == (3, 3, "quota")

    clock.sleep(3600)
    calls = []
    second = collect_window(
        fetch=lambda: calls.append(1),
        out_root=out_root,
        quota=quota_for(out_root, clock, max_calls=3),
        duration_s=60,
        interval_s=3,
        clock=clock,
        sleep=clock.sleep,
    )
    assert (second.calls, second.saved, second.stop_reason, second.path) == (0, 0, "quota", None)
    assert calls == []
    assert not list(out_root.glob("dt=*/*.part"))  # 빈 파일을 남기지 않는다


def test_rate_limit_answer_stops_the_window_and_closes_the_day(out_root: Path):
    clock = FakeClock()
    answers = iter([FetchResult([{"itstId": "2212"}], 1, None), RateLimited()])

    def fetch():
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    quota = quota_for(out_root, clock)
    result = collect_window(fetch=fetch, out_root=out_root, quota=quota, duration_s=60, interval_s=3, clock=clock, sleep=clock.sleep)
    assert (result.calls, result.saved, result.stop_reason) == (2, 1, "rate_limited")
    assert len(read_lines(result.path)) == 1
    assert quota.try_reserve() is False


def test_window_stops_when_the_api_reports_few_calls_left(out_root: Path):
    clock = FakeClock()
    result = collect_window(
        fetch=ok_fetch(remaining=12),
        out_root=out_root,
        quota=quota_for(out_root, clock),
        duration_s=60,
        interval_s=3,
        clock=clock,
        sleep=clock.sleep,
    )
    assert (result.calls, result.saved, result.stop_reason, result.last_remaining) == (1, 1, "quota", 12)


def test_scattered_errors_are_skipped_but_a_run_of_errors_stops(out_root: Path):
    clock = FakeClock()
    outcomes = iter([True, False, True, False, False, False, True, True])

    def flaky() -> FetchResult:
        if next(outcomes):
            return FetchResult([{"itstId": "2212"}], 1, None)
        raise RuntimeError("HTTP 502")

    result = collect_window(
        fetch=flaky,
        out_root=out_root,
        quota=quota_for(out_root, clock),
        duration_s=600,
        interval_s=3,
        max_consecutive_errors=3,
        clock=clock,
        sleep=clock.sleep,
    )
    assert (result.calls, result.saved, result.errors, result.stop_reason) == (6, 2, 4, "errors")
    assert len(result.messages) == 4 and all("HTTP 502" in message for message in result.messages)
    assert len(read_lines(result.path)) == 2  # 받은 것은 남는다


def test_max_calls_limits_a_test_window(out_root: Path):
    clock = FakeClock()
    result = collect_window(
        fetch=ok_fetch(),
        out_root=out_root,
        quota=quota_for(out_root, clock),
        duration_s=600,
        interval_s=3,
        max_calls=2,
        clock=clock,
        sleep=clock.sleep,
    )
    assert (result.calls, result.stop_reason) == (2, "max_calls")


# ───────── 도중에 꺼졌을 때 ─────────


def test_leftover_part_file_is_finished_by_the_next_window(out_root: Path):
    day = out_root / "dt=2026-12-03"
    day.mkdir(parents=True)
    (day / "rec_180000.jsonl.part").write_text(
        '{"fetch_ms": 1, "rows": []}\n{"fetch_ms": 2, "rows": []}\n{"fetch_ms": 3, "ro',
        encoding="utf-8",  # 쓰다 꺼짐
    )
    (day / "rec_130000.jsonl.part").write_text("", encoding="utf-8")

    clock = FakeClock()
    result = collect_window(
        fetch=ok_fetch(), out_root=out_root, quota=quota_for(out_root, clock), duration_s=3, interval_s=3, clock=clock, sleep=clock.sleep
    )

    assert result.recovered == [day / "rec_180000.jsonl.gz"]
    assert [line["fetch_ms"] for line in read_lines(day / "rec_180000.jsonl.gz")] == [1, 2]  # 잘린 줄만 버린다
    assert not list(out_root.glob("dt=*/*.part"))


def test_finalize_is_byte_stable(tmp_path: Path):
    """같은 내용이면 압축 결과도 같다(적재기는 파일 해시로 같은 파일인지 판단한다)."""
    outputs = []
    for name in ("a", "b"):
        part = tmp_path / name / "rec_1.jsonl.part"
        part.parent.mkdir()
        part.write_text('{"fetch_ms": 1, "rows": []}\n', encoding="utf-8")
        outputs.append(finalize_part(part).read_bytes())
    assert outputs[0] == outputs[1]


def test_only_one_window_runs_at_a_time(out_root: Path):
    clock = FakeClock()

    def fetch_that_starts_another() -> FetchResult:
        with pytest.raises(RuntimeError, match="다른 수집"):
            collect_window(
                fetch=ok_fetch(),
                out_root=out_root,
                quota=quota_for(out_root, clock),
                duration_s=3,
                interval_s=3,
                clock=clock,
                sleep=clock.sleep,
            )
        return FetchResult([], 0, None)

    result = collect_window(
        fetch=fetch_that_starts_another,
        out_root=out_root,
        quota=quota_for(out_root, clock),
        duration_s=3,
        interval_s=3,
        clock=clock,
        sleep=clock.sleep,
    )
    assert result.calls == 1


# ───────── 수집한 파일이 적재되는가 ─────────


@pytest.mark.db
def test_collected_files_load_into_raw_like_the_old_recordings(conn, source_root: Path, tmp_path: Path):
    from ingest.audit import missing_files
    from ingest.load import run_load

    lake = tmp_path / "lake"
    clock = FakeClock()
    rows = [{"itstId": "2212", "ntStsgStatNm": "stop-And-Remain"}, {"itstId": "2214"}]
    window = collect_window(
        fetch=ok_fetch(rows),
        out_root=lake / "tdata_signal",
        quota=quota_for(lake / "tdata_signal", clock),
        duration_s=9,
        interval_s=3,
        clock=clock,
        sleep=clock.sleep,
    )
    roots = {"source": source_root, "lake": lake}

    first = run_load(conn, roots, only={"tdata_signal_fetches"})
    assert (first.loaded, first.failed) == (2, 0)  # 옛 기록 1개 + 수집한 파일 1개
    rel_path, n_rows = conn.execute("SELECT rel_path, n_rows FROM ops.load_file WHERE rel_path LIKE 'lake/%'").fetchone()
    assert rel_path == "lake/tdata_signal/dt=2026-12-04/rec_080000.jsonl.gz" and n_rows == 3
    fetch_ms, n_messages = conn.execute(
        """
        SELECT f.fetch_ms, f.n_rows FROM raw.tdata_signal_fetches f JOIN ops.load_file l USING (file_id)
         WHERE l.rel_path LIKE 'lake/%%' ORDER BY f.line_no LIMIT 1
        """
    ).fetchone()
    assert (fetch_ms, n_messages) == (int(T0 * 1000), 2)

    again = run_load(conn, roots, only={"tdata_signal_fetches"})
    assert (again.loaded, again.skipped) == (0, 2)

    assert missing_files(conn, roots) == []
    window.path.unlink()
    assert missing_files(conn, roots) == [("tdata_signal_fetches", rel_path)]
