"""실시간 신호 수집: T-Data API를 일정 간격으로 불러 lake에 파일로 남긴다.

    lake/tdata_signal/dt=YYYY-MM-DD/rec_HHMMSS.jsonl.gz      한 줄 = 호출 1회 {"fetch_ms": …, "rows": [교차로별 메시지]}
    lake/tdata_signal/_quota/YYYY-MM-DD.json                 그날 쓴 호출 수

지키는 것
  - API 키는 파일에서 읽기만 한다. 요청 주소에 키가 들어가므로 오류 문구는 키를 지운 뒤에만 밖으로 내보낸다.
  - 하루 호출 한도(1,000회)를 넘기지 않는다. 호출하기 전에 그날의 횟수를 파일에 먼저 적고,
    응답이 알려 주는 남은 횟수가 바닥에 가까우면 멈춘다. 중간에 죽었다 다시 떠도 횟수는 이어진다.
  - 수집하는 동안은 .part 파일에 한 줄씩 쓰고, 끝나면 압축해 이름을 바꾼다. 적재기는 끝난 파일만 본다.
    도중에 꺼져 남은 .part 파일은 다음 실행이 마무리한다(받은 것을 버리지 않는다).
  - 한 번에 한 수집만 돈다(파일 잠금).

DB에는 붙지 않는다. DB가 내려가 있어도 수집은 계속되고, 적재는 나중에 한꺼번에 하면 된다.
"""
from __future__ import annotations

import fcntl
import gzip
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable
from zoneinfo import ZoneInfo

ENDPOINT = "https://t-data.seoul.go.kr/apig/apiman-gateway/tapi/v2xSignalPhaseTimingFusionCurrentInfo/1.0"
GANGNAM_SGG_CD = "11230"          # 강남구(옛 행정 코드). 한 번 부르면 구 전체 교차로가 온다
# 시뮬레이션 맵에 있는 16개 교차로. 구 전체(약 290곳)를 남기면 하루 300 MB씩 늘어나므로 이 16곳만 남긴다.
MAP_ITST_IDS = frozenset({
    "2212", "2214", "2217", "2219", "2946", "2967", "2984", "3002",
    "3009", "3019", "3021", "3022", "3048", "3049", "3199", "3211",
})
KST = ZoneInfo("Asia/Seoul")
DAILY_API_LIMIT = 1000


class RateLimited(Exception):
    """API가 한도를 넘었다고 답했다(HTTP 429)."""


# ───────────────────────── 키 ─────────────────────────

def read_key(path: Path) -> str:
    key = path.expanduser().read_text(encoding="utf-8").strip()
    if not key:
        raise ValueError("API 키 파일이 비어 있습니다")
    return key


def redact(text: str, key: str) -> str:
    """글에서 키를 지운다(주소에 들어갈 때 바뀐 꼴도 함께)."""
    for secret in {key, urllib.parse.quote(key, safe=""), urllib.parse.quote_plus(key)}:
        if secret:
            text = text.replace(secret, "<KEY>")
    return text


# ───────────────────────── API 호출 ─────────────────────────

@dataclass(frozen=True)
class FetchResult:
    rows: list[dict]                # 남길 교차로의 메시지(빈 값인 칸은 뺀다)
    n_received: int                 # 응답에 들어 있던 교차로 수
    remaining: int | None           # 응답이 알려 준 오늘 남은 호출 수(없으면 None)


def _header_int(headers, name: str) -> int | None:
    value = headers.get(name) if headers is not None else None
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def make_fetcher(key: str, *, sgg_cd: str = GANGNAM_SGG_CD, itst_ids: Iterable[str] | None = MAP_ITST_IDS,
                 timeout_s: float = 10.0, opener: Callable = urllib.request.urlopen) -> Callable[[], FetchResult]:
    """API를 한 번 부르는 함수를 만든다. `itst_ids`가 None이면 받은 교차로를 모두 남긴다."""
    keep = None if itst_ids is None else frozenset(itst_ids)
    url = ENDPOINT + "?" + urllib.parse.urlencode(
        {"sggCd": sgg_cd, "type": "json", "pageNo": 1, "numOfRows": 1000, "apikey": key}
    )

    def fetch() -> FetchResult:
        request = urllib.request.Request(url, headers={"User-Agent": "signal-collector"})
        try:
            with opener(request, timeout=timeout_s) as response:
                body = response.read()
                remaining = _header_int(response.headers, "X-RateLimit-Remaining")
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise RateLimited("HTTP 429") from None
            raise RuntimeError(f"HTTP {exc.code}") from None        # 원래 예외에는 주소(키)가 들어 있다
        except Exception as exc:
            raise RuntimeError(redact(f"{type(exc).__name__}: {exc}", key)) from None
        try:
            received = json.loads(body)
        except ValueError:
            raise RuntimeError("응답이 JSON이 아닙니다: " + redact(body[:200].decode("utf-8", "replace"), key)) from None
        if not isinstance(received, list):
            raise RuntimeError("응답이 목록이 아닙니다: " + redact(json.dumps(received, ensure_ascii=False)[:200], key))
        rows = [
            {name: value for name, value in row.items() if value is not None}
            for row in received
            if isinstance(row, dict) and (keep is None or row.get("itstId") in keep)
        ]
        return FetchResult(rows=rows, n_received=len(received), remaining=remaining)

    return fetch


# ───────────────────────── 하루 호출 수 ─────────────────────────

class DailyQuota:
    """그날(한국 시간) 쓴 호출 수를 파일로 센다. 호출하기 전에 먼저 적는다(실패한 호출도 한도에 들어갈 수 있다)."""

    def __init__(self, directory: Path, *, max_calls: int, remaining_floor: int = 30,
                 clock: Callable[[], float] = time.time) -> None:
        if max_calls > DAILY_API_LIMIT:
            raise ValueError(f"하루 호출 수는 API 한도({DAILY_API_LIMIT})를 넘을 수 없습니다")
        self.directory = directory
        self.max_calls = max_calls
        self.remaining_floor = remaining_floor
        self.clock = clock

    def _path(self) -> Path:
        day = datetime.fromtimestamp(self.clock(), tz=KST).strftime("%Y-%m-%d")
        return self.directory / f"{day}.json"

    def _read(self) -> dict:
        try:
            return json.loads(self._path().read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return {"calls": 0, "exhausted": False, "last_remaining": None}

    def _write(self, state: dict) -> None:
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(state), encoding="utf-8")
        os.replace(temp, path)

    @property
    def calls(self) -> int:
        return int(self._read()["calls"])

    def try_reserve(self) -> bool:
        """호출 하나를 써도 되면 횟수를 올리고 True를 돌려준다."""
        state = self._read()
        if state.get("exhausted") or state["calls"] >= self.max_calls:
            return False
        state["calls"] += 1
        self._write(state)
        return True

    def note_remaining(self, remaining: int) -> bool:
        """응답이 알려 준 남은 횟수를 적는다. 바닥에 닿았으면 그날은 닫고 False를 돌려준다."""
        state = self._read()
        state["last_remaining"] = remaining
        if remaining <= self.remaining_floor:
            state["exhausted"] = True
        self._write(state)
        return not state["exhausted"]

    def mark_exhausted(self) -> None:
        state = self._read()
        state["exhausted"] = True
        self._write(state)


# ───────────────────────── 파일 ─────────────────────────

def finalize_part(part: Path) -> Path | None:
    """.part 파일을 .jsonl.gz로 바꾼다. 온전한 줄만 옮기고, 한 줄도 없으면 지우고 None을 돌려준다."""
    lines: list[bytes] = []
    for line in part.read_bytes().split(b"\n"):
        if not line.strip():
            continue
        try:
            json.loads(line)
        except ValueError:
            continue                    # 쓰다가 꺼져 잘린 마지막 줄
        lines.append(line)
    if not lines:
        part.unlink()
        return None
    final = part.with_name(part.name[: -len(".part")] + ".gz")
    temp = final.with_name(final.name + ".tmp")
    with temp.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as packed:
        packed.write(b"\n".join(lines) + b"\n")
    os.replace(temp, final)
    part.unlink()
    return final


def finalize_orphans(out_root: Path) -> list[Path]:
    """앞선 수집이 도중에 꺼져 남긴 .part 파일을 마무리한다. 수집 잠금을 잡은 뒤에만 부른다."""
    finished = []
    for part in sorted(out_root.glob("dt=*/rec_*.jsonl.part")):
        final = finalize_part(part)
        if final is not None:
            finished.append(final)
    return finished


# ───────────────────────── 수집 ─────────────────────────

@dataclass
class WindowResult:
    path: Path | None = None            # 만든 파일(한 줄도 못 받았으면 None)
    calls: int = 0                      # 시도한 호출
    saved: int = 0                      # 받아서 남긴 호출
    errors: int = 0
    stop_reason: str = "duration"       # duration · max_calls · quota · rate_limited · errors
    calls_today: int = 0
    last_remaining: int | None = None
    recovered: list[Path] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)   # 오류 문구(키는 지워져 있다)


def collect_window(*, fetch: Callable[[], FetchResult], out_root: Path, quota: DailyQuota,
                   duration_s: float, interval_s: float, max_calls: int | None = None,
                   max_consecutive_errors: int = 10, clock: Callable[[], float] = time.time,
                   sleep: Callable[[float], None] = time.sleep) -> WindowResult:
    """`duration_s` 동안 `interval_s` 간격으로 불러 파일 하나로 남긴다."""
    if interval_s <= 0 or duration_s <= 0:
        raise ValueError("간격과 길이는 0보다 커야 합니다")
    out_root.mkdir(parents=True, exist_ok=True)
    result = WindowResult()
    with (out_root / ".collect.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("다른 수집이 돌고 있습니다") from None
        result.recovered = finalize_orphans(out_root)

        started = clock()
        started_kst = datetime.fromtimestamp(started, tz=KST)
        day_dir = out_root / f"dt={started_kst:%Y-%m-%d}"
        day_dir.mkdir(parents=True, exist_ok=True)
        part = day_dir / f"rec_{started_kst:%H%M%S}.jsonl.part"
        deadline = started + duration_s
        consecutive_errors = 0

        with part.open("a", encoding="utf-8") as out:
            next_call = started
            while True:
                now = clock()
                if now < next_call:
                    sleep(next_call - now)
                    now = clock()
                if now >= deadline:
                    result.stop_reason = "duration"
                    break
                if max_calls is not None and result.calls >= max_calls:
                    result.stop_reason = "max_calls"
                    break
                if not quota.try_reserve():
                    result.stop_reason = "quota"
                    break
                result.calls += 1
                next_call = now + interval_s
                try:
                    fetched = fetch()
                except RateLimited:
                    quota.mark_exhausted()
                    result.stop_reason = "rate_limited"
                    break
                except Exception as exc:                     # fetch가 이미 키를 지운 문구로 바꿔 던진다
                    result.errors += 1
                    consecutive_errors += 1
                    if len(result.messages) < 20:
                        result.messages.append(f"{datetime.fromtimestamp(now, tz=KST):%H:%M:%S} {exc}")
                    if consecutive_errors >= max_consecutive_errors:
                        result.stop_reason = "errors"
                        break
                    continue
                consecutive_errors = 0
                out.write(json.dumps({"fetch_ms": int(now * 1000), "rows": fetched.rows}, ensure_ascii=False) + "\n")
                out.flush()
                result.saved += 1
                if fetched.remaining is not None:
                    result.last_remaining = fetched.remaining
                    if not quota.note_remaining(fetched.remaining):
                        result.stop_reason = "quota"
                        break

        result.path = finalize_part(part)
        result.calls_today = quota.calls
    return result
