"""대시보드가 읽는 자료 묶음. 이름 하나가 조회 하나다.

화면(DB에서 바로 읽기)과 내보내기(`python -m dashboard.export`)가 같은 조회를 쓴다.
그래서 내보낸 파일로 띄운 대시보드도 DB로 띄운 것과 같은 것을 보여 준다.

조회는 마트(marts)만 읽는다. 차량 한 대의 값이나 적재 이력의 파일 경로는 여기에 없다.
"""

from __future__ import annotations

DATASETS: dict[str, str] = {
    # ───────── 개요 ─────────
    "table_counts": """
        select 'fct_eval_run' as table_name, '시뮬레이션 실행 1회' as grain, count(*) as n_rows from marts.fct_eval_run
        union all select 'fct_vehicle_wait', '실행 1회 안의 차량 1대', count(*) from marts.fct_vehicle_wait
        union all select 'fct_train_round', '학습 실행 1회의 라운드 1개', count(*) from marts.fct_train_round
        union all select 'fct_gangnam_signal_halts', '진단 실행 × 1분 스냅샷 × 교차로', count(*) from marts.fct_gangnam_signal_halts
        union all select 'fct_signal_fetch', '실시간 신호 API 호출 1회', count(*) from marts.fct_signal_fetch
        union all select 'fct_signal_state_obs', '교차로 × 방향 × 동작의 신호 상태 관측 1건', count(*) from marts.fct_signal_state_obs
        union all select 'fct_signal_interval', '같은 신호 상태가 이어진 구간 1개', count(*) from marts.fct_signal_interval
        union all select 'fct_signal_cycle', '녹색 한 번(주기)', count(*) from marts.fct_signal_cycle
        union all select 'dim_controller', '제어 방식 1개', count(*) from marts.dim_controller
        union all select 'dim_map', '맵 1개', count(*) from marts.dim_map
        union all select 'dim_demand_set', '교통량 세트 1개', count(*) from marts.dim_demand_set
        union all select 'dim_intersection', '맵의 신호 교차로 1곳', count(*) from marts.dim_intersection
        union all select 'dim_signal_session', '끊기지 않고 이어진 수집 한 번', count(*) from marts.dim_signal_session
        union all select 'fct_forecast_green', '신호 예측으로 채점한 녹색 시작 1번(모델별)', count(*) from marts.fct_forecast_green
    """,
    "load_inventory": """
        select source_label, n_files, n_rows, size_mb, last_loaded_at
        from marts.mart_load_inventory
        order by n_rows desc
    """,
    # ───────── 제어 방식(그림의 색 · 선 모양을 정하는 데 쓴다) ─────────
    "controllers": """
        select controller_id, controller_label, family, family_label, is_learned, trained_on_map, decision_interval_s
        from marts.dim_controller
        order by family, trained_on_map nulls first, decision_interval_s
    """,
    # ───────── 제어 방식 비교 ─────────
    "controller_summary": """
        with kinds as (
            select distinct demand_kind, demand_kind_label from marts.dim_demand_set
        )
        select
            s.map_key, m.map_label, m.n_signals,
            s.demand_kind, k.demand_kind_label,
            s.uturn_rule,
            s.controller_id, c.family, c.family_label, s.controller_label,
            c.is_learned, c.trained_on_map, c.decision_interval_s,
            s.n_demand_sets, s.n_runs,
            s.mean_waiting_time_s, s.sd_waiting_time_s, s.min_waiting_time_s, s.max_waiting_time_s,
            -- 교통량 세트 사이 변동으로 낸 평균의 95% 신뢰 구간(세트가 2개 이상일 때)
            round(s.mean_waiting_time_s - t.t_975::numeric * s.sd_waiting_time_s / sqrt(s.n_demand_sets::numeric), 2) as ci95_low_s,
            round(s.mean_waiting_time_s + t.t_975::numeric * s.sd_waiting_time_s / sqrt(s.n_demand_sets::numeric), 2) as ci95_high_s,
            s.mean_p95_waiting_s, s.mean_travel_speed_kmh, s.mean_finished_share, s.mean_not_inserted_share
        from marts.mart_controller_summary as s
        inner join marts.dim_map as m using (map_key)
        inner join marts.dim_controller as c using (controller_id)
        inner join kinds as k using (demand_kind)
        left join reference.t_critical_95 as t on t.df = s.n_demand_sets - 1
        order by s.map_key, s.demand_kind, s.uturn_rule, s.mean_waiting_time_s
    """,
    "controller_by_demand": """
        select
            b.map_key, d.demand_kind, b.uturn_rule, d.demand_name, d.demand_vehicles,
            b.controller_id, c.family, c.controller_label,
            b.n_runs, b.mean_waiting_time_s
        from marts.mart_controller_by_demand as b
        inner join marts.dim_demand_set as d using (demand_set_id)
        inner join marts.dim_controller as c using (controller_id)
        order by b.map_key, d.demand_kind, b.uturn_rule, d.demand_name
    """,
    "paired_comparison": """
        select
            p.map_key, p.demand_kind, p.uturn_rule,
            p.controller_a_id, p.controller_a_label, a.family as family_a,
            p.controller_b_id, p.controller_b_label,
            p.n_demand_sets, p.mean_waiting_a_s, p.mean_waiting_b_s,
            p.mean_diff_s, p.diff_pct_of_b, p.ci95_low_s, p.ci95_high_s,
            p.n_sets_a_longer, p.n_sets_a_shorter
        from marts.mart_paired_comparison as p
        inner join marts.dim_controller as a on a.controller_id = p.controller_a_id
        order by p.map_key, p.demand_kind, p.uturn_rule, p.controller_b_label, p.mean_diff_s
    """,
    # ───────── 대기시간 분포 ─────────
    "wait_histogram": """
        select
            h.map_key, h.demand_kind, h.uturn_rule,
            h.controller_id, c.family, c.controller_label,
            h.n_runs, h.bucket_start_s, h.bucket_end_s, h.n_vehicles, h.vehicle_share, h.share_waiting_longer
        from marts.mart_wait_histogram as h
        inner join marts.dim_controller as c using (controller_id)
        order by h.map_key, h.demand_kind, h.uturn_rule, c.controller_label, h.bucket_start_s
    """,
    # ───────── 강남 진단 ─────────
    "gangnam_halts": """
        select
            c.controller_id, c.family, c.controller_label,
            r.uturn_rule,
            h.snapshot_no - 1                       as minute_no,
            count(*)::integer                       as n_runs,
            round(avg(h.halted_vehicles), 1)        as halted_vehicles,
            round(avg(h.halted_on_uturn_lanes), 1)  as halted_on_uturn_lanes
        from marts.fct_gangnam_network_halts as h
        inner join marts.fct_eval_run as r using (eval_run_id)
        inner join marts.dim_controller as c using (controller_id)
        where r.run_purpose = 'diagnostic'
          and r.is_unmodified
        group by c.controller_id, c.family, c.controller_label, r.uturn_rule, h.snapshot_no
        order by c.controller_label, r.uturn_rule, h.snapshot_no
    """,
    # ───────── 실측 신호 ─────────
    "sessions": """
        select
            session_no, started_at, ended_at, session_date, start_hour, session_minutes, origin,
            n_fetches, fetches_vs_plan_pct, avg_gap_s, max_gap_s, repeat_pct,
            n_incomplete_fetches, avg_delay_s, max_delay_s
        from marts.dim_signal_session
        order by session_no
    """,
    "signal_plan": """
        select
            p.session_no, s.started_at, s.start_hour, s.session_minutes, s.origin,
            p.itst_id, p.itst_name, p.n_cycles, p.n_movements,
            p.median_cycle_s, p.p10_cycle_s, p.p90_cycle_s,
            p.median_through_green_s, p.median_left_green_s
        from marts.mart_signal_plan as p
        inner join marts.dim_signal_session as s using (session_no)
        order by p.session_no, p.itst_name
    """,
    # 신호 흐름 그림용 구간. 최근 기록 구간 8개만 낸다(차량 동작만).
    "signal_intervals": """
        with recent as (
            select session_no from marts.dim_signal_session order by session_no desc limit 8
        )
        select
            i.session_no, i.itst_id, x.itst_name,
            m.direction_label, m.movement_label, i.direction_code, i.movement_code,
            i.interval_no, i.signal_state,
            coalesce(i.start_at, i.first_seen_at)   as shown_start_at,
            coalesce(i.end_at, i.last_seen_at)      as shown_end_at,
            i.duration_s, i.is_complete, i.start_source
        from marts.fct_signal_interval as i
        inner join recent using (session_no)
        inner join marts.dim_signal_movement as m using (itst_id, direction_code, movement_code)
        left join marts.dim_intersection as x on x.map_key = 'realmap_fix' and x.itst_id = i.itst_id
        where m.is_vehicle_movement
        order by i.session_no, i.itst_id, i.direction_code, i.movement_code, i.interval_no
    """,
    # ───────── 학습 ─────────
    # ───────── 신호 예측 ─────────
    "forecast_sessions": """
        select
            run_id, model_name, session_no, session_start_at, session_date, start_hour, day_type, origin, session_minutes,
            n_train_sessions, n_greens, n_greens_predicted, coverage_pct, median_abs_error_s, p90_abs_error_s,
            within_2s_pct, median_plan_age_days, n_obs, n_obs_predicted, state_match_pct, n_itst_predicted, n_itst_off
        from marts.mart_forecast_session
        order by session_start_at, model_name
    """,
    # 모델들을 같은 녹색 시작에서 견준다(시간대 계획표가 예측한 녹색 시작만 — 비교 기준은 거의 모든 구간을 예측하므로).
    # 여러 날 모은 계획표는 시간대 계획표와 같은 칸을 쓰므로 같은 녹색 시작을 예측한다.
    # 요일 세 갈래 계획표(dow_plan)는 12/6 15시 뒤에 시작한 구간만 채점하므로 여기 넣으면 다른 녹색들과 견주게 된다.
    # 그래서 이 표에는 넣지 않고, 같은 녹색끼리 견준 차이는 불확실성 표(mart_forecast_uncertainty)에서 본다.
    "forecast_overall": """
        with tod as (
            select session_no, itst_id, direction_code, movement_code, green_start_at, is_predicted, abs_error_s
            from marts.fct_forecast_green where model_name = 'tod_plan'
        ),
        last as (
            select session_no, itst_id, direction_code, movement_code, green_start_at, abs_error_s
            from marts.fct_forecast_green where model_name = 'last_plan' and is_predicted
        ),
        pooled as (
            select session_no, itst_id, direction_code, movement_code, green_start_at, abs_error_s
            from marts.fct_forecast_green where model_name = 'pooled_plan' and is_predicted
        ),
        paired as (
            select tod.session_no, tod.abs_error_s as tod_error_s, last.abs_error_s as last_error_s,
                   pooled.abs_error_s as pooled_error_s
            from tod
            inner join last using (session_no, itst_id, direction_code, movement_code, green_start_at)
            left join pooled using (session_no, itst_id, direction_code, movement_code, green_start_at)
            where tod.is_predicted
        )
        select
            (select count(*) from tod)                                                      as n_greens,
            (select count(*) from tod where is_predicted)                                   as n_greens_predicted,
            count(distinct session_no)                                                      as n_sessions_paired,
            count(*)                                                                        as n_greens_paired,
            round((percentile_cont(0.5) within group (order by tod_error_s))::numeric, 2)   as tod_median_s,
            round((percentile_cont(0.9) within group (order by tod_error_s))::numeric, 2)   as tod_p90_s,
            round(100.0 * avg((tod_error_s <= 2)::int), 1)                                  as tod_within_2s_pct,
            round((percentile_cont(0.5) within group (order by last_error_s))::numeric, 2)  as last_median_s,
            round((percentile_cont(0.9) within group (order by last_error_s))::numeric, 2)  as last_p90_s,
            round(100.0 * avg((last_error_s <= 2)::int), 1)                                 as last_within_2s_pct,
            round((percentile_cont(0.5) within group (order by pooled_error_s))::numeric, 2) as pooled_median_s,
            round((percentile_cont(0.9) within group (order by pooled_error_s))::numeric, 2) as pooled_p90_s,
            round(100.0 * avg((pooled_error_s <= 2)::int), 1)                               as pooled_within_2s_pct
        from paired
    """,
    # 모델 성적의 95% 신뢰구간(날 블록 붓스트랩)과, 두 모델이 모두 예측한 녹색 시작에서의 차이
    "forecast_uncertainty": """
        select subject, metric, n_days, n_greens, estimate, ci_low, ci_high, n_resamples, note
        from marts.mart_forecast_uncertainty
        order by subject, metric
    """,
    # 칸(교차로 × 요일 종류 × 시)별 성적 — 시간대 계획표가 예측한 칸만, 많이 틀린 칸부터
    "forecast_cells": """
        select itst_id, itst_name, day_type, hour, n_days_predicted, n_predicted, coverage_pct,
               median_abs_error_s, p90_abs_error_s, within_2s_pct, median_signed_error_s, last_session_date
        from marts.mart_forecast_cell
        where model_name = 'tod_plan' and n_predicted > 0
        order by median_abs_error_s desc, itst_id, day_type, hour
    """,
    # 교차로별 신호 규칙성 — 주기를 5번 넘게 본 칸(교차로 × 방향 × 동작 × 날 × 시)만 센다
    "signal_regularity": """
        select r.itst_id, x.itst_name,
               count(*)                                                                          as n_cells,
               count(*) filter (where r.is_fixed_time)                                           as n_fixed_cells,
               round(100.0 * count(*) filter (where r.is_fixed_time) / count(*), 1)              as fixed_pct,
               max(r.cycle_iqr_s)                                                                as worst_cycle_iqr_s,
               round(avg(r.green_iqr_s), 1)                                                      as avg_green_iqr_s
        from marts.mart_signal_regularity as r
        left join marts.dim_intersection as x on x.map_key = 'realmap_fix' and x.itst_id = r.itst_id
        where r.n_cycles >= 5
        group by r.itst_id, x.itst_name
        order by fixed_pct, r.itst_id
    """,
    "forecast_itst": """
        select
            model_name, itst_id, itst_name, n_sessions, n_greens_predicted, median_abs_error_s, p90_abs_error_s,
            within_2s_pct, state_match_pct, last_session_no, last_median_abs_error_s
        from marts.mart_forecast_itst
        order by model_name, median_abs_error_s desc
    """,
    "hour_coverage": """
        select day_type, hour, n_days, observed_minutes, first_date, last_date, n_plan_movements, n_plan_intersections
        from marts.mart_signal_hour_coverage
        order by day_type, hour
    """,
    "train_rounds": """
        select
            t.train_run_id, t.family, t.trained_on_map, m.map_label as trained_on_label, t.train_seed,
            t.selected_round, t.best_valid_waiting_time_s,
            r.round_no, r.is_selected_round, r.elapsed_hours,
            r.valid_avg_waiting_time_s, r.best_valid_waiting_so_far_s
        from marts.fct_train_round as r
        inner join marts.dim_train_run as t using (train_run_id)
        inner join marts.dim_map as m on m.map_key = t.trained_on_map
        order by t.trained_on_map, t.family, t.train_seed, r.round_no
    """,
    # ───────── 운영(경고 띠 · 수집 상태) ─────────
    "alerts_recent": """
        select fingerprint, kind, severity, source, message, first_raised_at, last_raised_at, n_times, is_last_24h, was_notified
        from marts.mart_alert_recent
        order by last_raised_at desc
    """,
    "backup_latest": """
        select finished_at, lake_files, lake_bytes, dump_bytes, seconds, hours_ago
        from marts.mart_backup_latest
    """,
    "acknowledged_issues": """
        select
            issue_id, check_name, count(*) as n_intersections,
            min(starts_at) as starts_at, max(ends_at) as ends_at, min(acknowledged_on) as acknowledged_on, min(note) as note
        from reference.acknowledged_issues
        group by issue_id, check_name
        order by issue_id
    """,
    "freshness": """
        select
            max(fetched_at) as last_fetched_at,
            round((extract(epoch from now() - max(fetched_at)) / 3600.0)::numeric, 1) as hours_ago
        from marts.fct_signal_fetch
    """,
}
