"""운영 알림: DB(ops.alert)에 먼저 남기고, 정해 두었으면 메신저(웹훅)로도 보낸다.

    python -m ingest alert --kind task_failed --severity error --source airflow:signal_pipeline.load --message "..."
    python -m ingest alert-dbt --results <dbt target>/run_results.json --source airflow:signal_pipeline.transform

- 알림은 DB가 기준이다. 대시보드가 맨 위에 띄우고, 웹훅은 그 위에 얹는 선택 사항이다.
- 웹훅: .env(또는 환경 변수)에 ALERT_WEBHOOK_URL이 있을 때만 보낸다. ALERT_WEBHOOK_KIND는 slack · discord · generic.
  같은 까닭(fingerprint)의 알림은 24시간에 한 번만 보낸다. 받는 쪽 주소 자체가 비밀이므로 기록에 찍지 않는다.
- 문구에서 계정 이름이 든 경로는 지운다(ingest.scrub와 같은 규칙). 알림을 남기다 실패해도 부른 쪽을 실패시키지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.request
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from .scrub import make_scrubber
from .settings import PROJECT_ROOT, read_env_file

KINDS = ("task_failed", "collect_skipped", "dbt_warning", "dbt_error", "freshness", "test")
SEVERITIES = ("info", "warning", "error")
NOTIFY_EVERY = timedelta(hours=24)
MAX_MESSAGE = 1000

_scrub_text = make_scrubber(Path("/nonexistent-source-root"))


@dataclass(frozen=True)
class Alert:
    kind: str
    severity: str
    source: str
    message: str
    run_id: str | None = None
    fingerprint: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"모르는 알림 종류: {self.kind}")
        if self.severity not in SEVERITIES:
            raise ValueError(f"모르는 심각도: {self.severity}")

    @property
    def key(self) -> str:
        """같은 까닭의 알림을 묶는 값. 정해 주지 않으면 종류와 낸 곳으로 만든다."""
        return self.fingerprint or f"{self.kind}:{self.source}"

    def clean_message(self) -> str:
        text = _scrub_text(" ".join(self.message.split()))
        return text if len(text) <= MAX_MESSAGE else text[: MAX_MESSAGE - 1] + "…"


# ───────────────────────── dbt 결과 읽기 ─────────────────────────


def alerts_from_run_results(results: dict, source: str, run_id: str | None = None) -> list[Alert]:
    """dbt의 run_results.json에서 경고(warn)와 실패(fail · error)를 알림으로 묶는다(종류마다 한 건)."""
    by_status: dict[str, list[dict]] = {"warn": [], "fail": [], "error": []}
    for result in results.get("results", []):
        if result.get("status") in by_status:
            by_status[result["status"]].append(result)
    alerts: list[Alert] = []
    warned = by_status["warn"]
    failed = by_status["fail"] + by_status["error"]
    for kind, severity, items, verb in (("dbt_warning", "warning", warned, "경고"), ("dbt_error", "error", failed, "실패")):
        if not items:
            continue
        names = sorted(_short_name(item["unique_id"]) for item in items)
        listed = ", ".join(names[:5]) + (f" 외 {len(names) - 5}개" if len(names) > 5 else "")
        digest = hashlib.sha1("\n".join(sorted(item["unique_id"] for item in items)).encode()).hexdigest()[:12]
        alerts.append(
            Alert(
                kind=kind,
                severity=severity,
                source=source,
                run_id=run_id,
                fingerprint=f"{kind}:{digest}",
                message=f"dbt {verb} {len(items)}건: {listed}",
                details={
                    "nodes": [
                        {
                            "unique_id": item["unique_id"],
                            "status": item["status"],
                            "failures": item.get("failures"),
                            "message": _scrub_text(str(item.get("message") or ""))[:300],
                        }
                        for item in items
                    ]
                },
            )
        )
    return alerts


def alerts_from_sources(sources: dict, source: str, run_id: str | None = None) -> list[Alert]:
    """dbt source freshness의 sources.json에서 경고 · 실패를 알림으로 만든다(원천 표마다 한 건)."""
    alerts = []
    for result in sources.get("results", []):
        status = result.get("status")
        if status not in ("warn", "error", "runtime error"):
            continue
        hours = (result.get("max_loaded_at_time_ago_in_s") or 0) / 3600
        name = _short_name(result.get("unique_id", "source"))
        alerts.append(
            Alert(
                kind="freshness",
                severity="warning" if status == "warn" else "error",
                source=source,
                run_id=run_id,
                fingerprint=f"freshness:{name}:{status}",
                message=f"마지막으로 받은 신호가 {hours:.1f}시간 전입니다({name}, {status})",
                details={"unique_id": result.get("unique_id"), "status": status, "hours": round(hours, 2)},
            )
        )
    return alerts


def _short_name(unique_id: str) -> str:
    """test.signal_dw.not_null_fct_x_col.abc123 → not_null_fct_x_col"""
    parts = unique_id.split(".")
    if parts[0] == "test" and len(parts) >= 3:
        return parts[2]
    return ".".join(parts[2:]) if len(parts) > 2 else unique_id


# ───────────────────────── 남기기 · 보내기 ─────────────────────────


def webhook_settings(env_file: Path | None = None) -> tuple[str | None, str]:
    values = read_env_file(env_file or PROJECT_ROOT / ".env")
    values.update({k: v for k, v in os.environ.items() if k in ("ALERT_WEBHOOK_URL", "ALERT_WEBHOOK_KIND")})
    url = values.get("ALERT_WEBHOOK_URL") or None
    return url, (values.get("ALERT_WEBHOOK_KIND") or "generic").lower()


def webhook_payload(alert: Alert, kind: str) -> dict[str, Any]:
    icon = {"error": "[실패]", "warning": "[경고]", "info": "[알림]"}[alert.severity]
    text = f"{icon} 교통 신호 창고 · {alert.source}\n{alert.clean_message()}"
    if kind == "slack":
        return {"text": text}
    if kind == "discord":
        return {"content": text[:1900]}
    return {"text": text, "kind": alert.kind, "severity": alert.severity, "source": alert.source, "run_id": alert.run_id}


def send_webhook(url: str, payload: dict[str, Any], timeout_s: float = 10) -> bool:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "signal-dw-alert"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:  # noqa: S310 (주소는 설정 파일에서만 온다)
            return 200 <= response.status < 300
    except Exception:
        return False


def record(conn, alert: Alert, *, notify: bool = True, env_file: Path | None = None) -> int:
    """ops.alert에 한 줄 남기고(돌려주는 값은 alert_id), 웹훅이 있으면 24시간에 한 번 보낸다."""
    row = conn.execute(
        """
        INSERT INTO ops.alert (kind, severity, source, run_id, fingerprint, message, details)
        VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
        RETURNING alert_id
        """,
        (
            alert.kind,
            alert.severity,
            alert.source,
            alert.run_id or None,
            alert.key,
            alert.clean_message(),
            json.dumps(alert.details, ensure_ascii=False),
        ),
    ).fetchone()
    alert_id = row[0]
    url, kind = webhook_settings(env_file)
    if not (notify and url):
        return alert_id
    recently = conn.execute(
        """
        SELECT 1 FROM ops.alert
        WHERE fingerprint = %s AND notified_at > now() - %s AND alert_id <> %s
        LIMIT 1
        """,
        (alert.key, NOTIFY_EVERY, alert_id),
    ).fetchone()
    if recently is None and send_webhook(url, webhook_payload(alert, kind)):
        conn.execute("UPDATE ops.alert SET notified_at = now() WHERE alert_id = %s", (alert_id,))
    return alert_id


def load_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None
