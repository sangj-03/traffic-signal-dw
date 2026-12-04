"""운영 알림: dbt 결과 읽기, 문구 다듬기, 웹훅 모양, DB에 남기기와 24시간에 한 번만 보내기."""

from __future__ import annotations

import pytest

from ingest import alerts
from ingest.alerts import Alert, alerts_from_run_results, alerts_from_sources, record, webhook_payload


def _result(unique_id: str, status: str, failures: int | None = None, message: str = "") -> dict:
    return {"unique_id": unique_id, "status": status, "failures": failures, "message": message}


def test_run_results_become_one_warning_and_one_error_alert():
    results = {
        "results": [
            _result("model.signal_dw.fct_signal_cycle", "success"),
            _result("test.signal_dw.assert_signal_timing_is_plausible", "warn", 3, "Got 3 results"),
            _result("test.signal_dw.not_null_fct_signal_fetch_fetch_id.ab12", "fail", 1),
            _result("test.signal_dw.unique_fct_signal_fetch_fetch_id.cd34", "error", None, "relation does not exist"),
        ]
    }

    found = alerts_from_run_results(results, "airflow:signal_pipeline.transform", "run-1")

    assert [(a.kind, a.severity) for a in found] == [("dbt_warning", "warning"), ("dbt_error", "error")]
    assert found[0].message == "dbt 경고 1건: assert_signal_timing_is_plausible"
    assert found[1].message.startswith("dbt 실패 2건: not_null_fct_signal_fetch_fetch_id")
    assert found[0].run_id == "run-1"
    assert {node["status"] for node in found[1].details["nodes"]} == {"fail", "error"}


def test_same_failing_tests_give_the_same_fingerprint_in_any_order():
    a = _result("test.signal_dw.t1.x", "warn")
    b = _result("test.signal_dw.t2.y", "warn")
    first = alerts_from_run_results({"results": [a, b]}, "s")[0]
    second = alerts_from_run_results({"results": [b, a]}, "s")[0]
    other = alerts_from_run_results({"results": [a]}, "s")[0]
    assert first.key == second.key != other.key


def test_long_lists_are_shortened():
    results = {"results": [_result(f"test.signal_dw.t{i}.x", "warn") for i in range(8)]}
    assert alerts_from_run_results(results, "s")[0].message.endswith("외 3개")


def test_clean_run_gives_no_alert():
    assert alerts_from_run_results({"results": [_result("model.signal_dw.m", "success")]}, "s") == []
    assert alerts_from_run_results({}, "s") == []


def test_freshness_warn_and_error():
    sources = {
        "results": [
            {"unique_id": "source.signal_dw.raw.tdata_signal_fetches", "status": "warn", "max_loaded_at_time_ago_in_s": 16 * 3600},
            {"unique_id": "source.signal_dw.raw.other", "status": "pass", "max_loaded_at_time_ago_in_s": 60},
        ]
    }
    found = alerts_from_sources(sources, "airflow:signal_pipeline.check_freshness")
    assert len(found) == 1
    assert found[0].kind == "freshness" and found[0].severity == "warning"
    assert "16.0시간 전" in found[0].message
    error = alerts_from_sources(
        {"results": [{"unique_id": "source.x.raw.y", "status": "error", "max_loaded_at_time_ago_in_s": 40 * 3600}]}, "s"
    )
    assert error[0].severity == "error"


def test_unknown_kind_or_severity_is_refused():
    with pytest.raises(ValueError):
        Alert(kind="oops", severity="error", source="s", message="m")
    with pytest.raises(ValueError):
        Alert(kind="test", severity="fatal", source="s", message="m")


def test_message_drops_home_paths_and_is_capped():
    alert = Alert(kind="test", severity="info", source="s", message="파일 /home/someone/project/lake/x.gz 를 못 읽음\n" + "가" * 2000)
    text = alert.clean_message()
    assert "/home/someone" not in text and "~/project/lake/x.gz" in text
    assert len(text) == alerts.MAX_MESSAGE and text.endswith("…")


def test_webhook_payload_shapes():
    alert = Alert(kind="task_failed", severity="error", source="airflow:signal_pipeline.load", message="load 실패")
    assert webhook_payload(alert, "slack") == {"text": "[실패] 교통 신호 창고 · airflow:signal_pipeline.load\nload 실패"}
    assert set(webhook_payload(alert, "discord")) == {"content"}
    assert webhook_payload(alert, "generic")["kind"] == "task_failed"


def test_record_keeps_every_alert_but_notifies_once_a_day(conn, monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("ALERT_WEBHOOK_URL=https://example.com/hook\nALERT_WEBHOOK_KIND=slack\n", encoding="utf-8")
    sent: list[dict] = []
    monkeypatch.setattr(alerts, "send_webhook", lambda url, payload: sent.append(payload) or True)
    monkeypatch.delenv("ALERT_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("ALERT_WEBHOOK_KIND", raising=False)
    conn.execute("TRUNCATE ops.alert")

    alert = Alert(kind="task_failed", severity="error", source="airflow:signal_pipeline.load", message="load 실패")
    first = record(conn, alert, env_file=env_file)
    second = record(conn, alert, env_file=env_file)
    other = record(conn, Alert(kind="collect_skipped", severity="warning", source="s", message="건너뜀"), env_file=env_file)

    rows = conn.execute("SELECT alert_id, fingerprint, notified_at IS NOT NULL FROM ops.alert ORDER BY alert_id").fetchall()
    assert [row[0] for row in rows] == [first, second, other]
    assert [row[2] for row in rows] == [True, False, True]  # 같은 까닭은 24시간에 한 번만 보낸다
    assert len(sent) == 2


def test_record_without_webhook_only_writes(conn, monkeypatch, tmp_path):
    monkeypatch.delenv("ALERT_WEBHOOK_URL", raising=False)
    monkeypatch.setattr(alerts, "send_webhook", lambda url, payload: pytest.fail("보내면 안 된다"))
    conn.execute("TRUNCATE ops.alert")
    record(conn, Alert(kind="test", severity="info", source="s", message="m"), env_file=tmp_path / "none.env")
    assert conn.execute("SELECT count(*), bool_and(notified_at IS NULL) FROM ops.alert").fetchone() == (1, True)
