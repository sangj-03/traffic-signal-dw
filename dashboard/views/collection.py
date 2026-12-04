"""수집 상태: 실시간 신호를 받은 기록 구간마다의 품질."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard import charts, prepare, ui

st.title("수집 상태")
st.write(
    "실시간 신호는 하루 세 번(08시는 매일, 나머지 두 번은 12일 주기로 24시간을 돌며), 15분 동안 3초 간격으로 받습니다. "
    "끊기지 않고 이어진 수집 한 번을 기록 구간이라 하고, 구간마다 제대로 받았는지를 값으로 남깁니다."
)

sessions = prepare.sessions(ui.load("sessions"))
if sessions.empty:
    st.info("받은 실시간 신호가 없습니다.")
    st.stop()

shown = sessions.sort_values("started_at", ascending=False)
shown = shown.assign(started=shown["started_at"].dt.strftime("%Y-%m-%d %H:%M"))
st.subheader("기록 구간")
ui.show_table(
    ui.table(
        shown,
        {
            "started": "시작(한국 시간)",
            "origin_label": "받은 경로",
            "session_minutes": "길이(분)",
            "n_fetches": "호출 수",
            "fetches_vs_plan_pct": "계획 대비 호출(%)",
            "repeat_pct": "다시 받은 메시지(%)",
            "n_incomplete_fetches": "교차로가 빠진 호출",
        },
    )
)
st.caption(
    "계획 대비 호출은 15분 · 3초 간격(300번)을 기준으로 한 값이라, 손으로 짧게 돌린 시험 수집은 낮게 나옵니다. "
    "'이전 녹화'는 수집기를 만들기 전에 남긴 기록입니다(계획이 없어 빈 값). "
    "교차로가 빠진 호출이 구간의 5%를 넘으면 검사가 실패합니다. 지연과 호출 간격은 아래 그림과 그 표에 있습니다."
)

st.subheader("지연")
ui.figure(
    charts.session_series(sessions, {"평균": "avg_delay_s", "최대": "max_delay_s"}, y_title="보낸 뒤 받기까지의 시간(초)"),
    ui.table(
        shown,
        {"started": "시작(한국 시간)", "origin_label": "받은 경로", "avg_delay_s": "지연 평균(초)", "max_delay_s": "지연 최대(초)"},
        digits={"avg_delay_s": 2},
    ),
    "그림 1. 기록 구간별 지연(제어기가 보낸 시각과 받은 시각의 차이). 지연이 길수록 상태가 바뀐 시각의 추정이 거칠어집니다.",
    key="collection_delay",
)

st.subheader("호출 간격")
ui.figure(
    charts.session_series(sessions, {"평균": "avg_gap_s", "최대": "max_gap_s"}, y_title="호출 간격(초)"),
    ui.table(
        shown,
        {"started": "시작(한국 시간)", "origin_label": "받은 경로", "avg_gap_s": "호출 간격 평균(초)", "max_gap_s": "호출 간격 최대(초)"},
        digits={"avg_gap_s": 2, "max_gap_s": 2},
    ),
    "그림 2. 기록 구간별 호출 간격. 평균이 정한 간격(수집기 3초, 이전 녹화 2초)에서 벗어나거나 최대가 크면 "
    "응답이 느렸거나 도중에 끊긴 것입니다.",
    key="collection_gap",
)

st.subheader("알림")
SEVERITY_LABEL = {"error": "실패", "warning": "경고", "info": "알림"}
alerts = ui.load_optional("alerts_recent")
if alerts is None:
    st.caption("알림 표가 아직 없습니다(표 정의 0003 적용과 dbt build 뒤에 생깁니다).")
elif alerts.empty:
    st.write("최근 14일 동안 남은 알림이 없습니다.")
else:
    shown_alerts = alerts.assign(
        last=alerts["last_raised_at"].dt.tz_convert("Asia/Seoul").dt.strftime("%Y-%m-%d %H:%M"),
        level=alerts["severity"].map(SEVERITY_LABEL),
        notified=alerts["was_notified"].map({True: "보냄", False: ""}),
    )
    ui.show_table(
        ui.table(
            shown_alerts,
            {
                "last": "마지막(한국 시간)",
                "level": "심각도",
                "message": "내용",
                "n_times": "14일 동안",
                "source": "낸 곳",
                "notified": "메신저",
            },
        )
    )
st.caption(
    "파이프라인이 스스로 남기는 알림입니다. 작업이 재시도 뒤에도 실패할 때, 늦게 시작해 수집을 건너뛸 때, "
    "dbt 검사가 경고나 실패를 낼 때, 최신성 확인이 경고할 때 한 줄씩 쌓이고, 같은 까닭은 한 줄로 묶어 보여 줍니다. "
    "24시간 안의 실패 · 경고는 모든 화면 맨 위에도 뜹니다. 메신저로 받는 법은 docs/runbook.md 5절에 있습니다."
)

known = ui.load_optional("acknowledged_issues")
if known is not None and not known.empty:
    st.markdown("**확인하고 검사에서 뺀 문제**")
    CHECK_LABEL = {"signal_timing": "신호 시각(주기 · 황색)", "crossroad_coordinates": "교차로 좌표"}
    shown_known = known.assign(
        check=known["check_name"].map(CHECK_LABEL).fillna(known["check_name"]),
        window=[
            f"{a.tz_convert('Asia/Seoul'):%m-%d %H:%M:%S} ~ {b.tz_convert('Asia/Seoul'):%H:%M:%S}" if pd.notna(a) else "늘"
            for a, b in zip(known["starts_at"], known["ends_at"], strict=True)
        ],
    )
    ui.show_table(
        ui.table(
            shown_known,
            {"issue_id": "번호", "check": "검사", "n_intersections": "교차로 수", "window": "구간(한국 시간)", "note": "내용"},
        )
    )
    st.caption(
        "원인을 확인하고 기록한 문제는 dbt/seeds/acknowledged_issues.csv에 적고, 경고 검사가 그 부분만 뺍니다. "
        "같은 경고가 실행마다 떠서 새 경고를 가리지 않게 하려는 것입니다. 장애 기록은 docs/incidents.md에 있습니다."
    )

st.subheader("백업")
backup = ui.load_optional("backup_latest")
if backup is None:
    st.caption("백업 기록 표가 아직 없습니다.")
elif backup.empty:
    st.write("백업 기록이 없습니다. `make backup`으로 한 번 떠 둡니다.")
else:
    last = backup.iloc[0]
    st.write(
        f"마지막 백업 {last['finished_at'].tz_convert('Asia/Seoul'):%Y-%m-%d %H:%M}"
        f"({float(last['hours_ago']):.1f}시간 전) · 수집 파일 {int(last['lake_files'])}개 "
        f"{float(last['lake_bytes']) / 1e6:.1f} MB · DB 덤프 {float(last['dump_bytes']) / 1e6:.1f} MB"
    )
st.caption(
    "실시간 신호 API는 지난 시각의 값을 주지 않으므로, 받은 수집 파일을 매일 밤 프로젝트 폴더 밖에 떠 둡니다. "
    "매월 한 번 덤프를 일회용 DB에 풀어 보는 복원 시험도 합니다(docs/runbook.md 5절)."
)
