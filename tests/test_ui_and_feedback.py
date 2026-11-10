"""
tests/test_ui_and_feedback.py
Kiểm thử tích hợp cho kiến trúc mới sau khi tái cấu trúc:
1. Tầng giao diện `src/ui/` (Charts, Chat Assistant, Theme, Maps).
2. Tầng điều phối `src/orchestrator/pipeline_orchestrator.py`.
3. Ghi nhận trực tiếp phản hồi cộng đồng vào bảng `user_feedback` SQLite & Đồng thuận Cộng đồng (Consensus >= 3).
4. Tối ưu hóa Dijkstra (chỉ mục nút giao _intersection_nodes_index & cập nhật EWMA).
5. Benchmark 100 truy vấn tự động (`evaluation/benchmark_runner.py`).
"""

import os
import tempfile

from src.database.db_manager import DatabaseManager
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import RainLevel, RouteBranch
from evaluation.benchmark_runner import run_100_query_benchmark


def test_user_feedback_sqlite_insertion_and_consensus():
    """Kiểm tra ghi trực tiếp vào bảng user_feedback và cơ chế đồng thuận >= 3 báo cáo."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = os.path.join(tmpdir, "test_feedback.db")
        db = DatabaseManager(db_path=db_file)
        db.init_db(drop_existing=True)

        # Thêm 1 tuyến đường mẫu và 1 phân đoạn để kiểm tra cập nhật risk_score khi đạt đồng thuận
        road_map = db.insert_road_master_batch(
            [{"osmid": "1001", "name": "Đường Huỳnh Tấn Phát", "type": "primary", "maxspeed": 50, "oneway": 0}]
        )
        parent_id = list(road_map.values())[0]
        db.insert_routing_edges_batch(
            [
                {
                    "sub_edge_id": "1001_0_0",
                    "parent_road_id": parent_id,
                    "u": "N1",
                    "v": "N2",
                    "key_id": "0",
                    "seg_idx": 0,
                    "length": 80.0,
                    "elevation": 1.2,
                    "z_min": 1.1,
                    "z_max": 1.3,
                    "sink_depth": 0.35,
                    "risk_score": 0.20,
                    "geom": "LINESTRING (106.72 10.73, 106.73 10.74)",
                }
            ]
        )

        # Báo cáo lần 1 & 2: chưa đủ ngưỡng đồng thuận (consensus_threshold = 3)
        r1 = db.insert_user_feedback("Huỳnh Tấn Phát", "deep", water_depth_cm=45.0)
        assert r1["consensus_reached"] is False
        assert r1["recent_matching_reports"] == 1

        r2 = db.insert_user_feedback("Huỳnh Tấn Phát", "deep", water_depth_cm=50.0)
        assert r2["consensus_reached"] is False
        assert r2["recent_matching_reports"] == 2

        # Báo cáo lần 3: đạt ngưỡng đồng thuận >= 3 -> tự động nâng risk_score trong routing_edges
        r3 = db.insert_user_feedback("Huỳnh Tấn Phát", "deep", water_depth_cm=55.0)
        assert r3["consensus_reached"] is True
        assert r3["recent_matching_reports"] == 3
        assert r3["updated_routing_edges"] >= 1

        recent = db.get_recent_user_feedback(limit=5)
        assert len(recent) == 3
        assert recent[0]["water_depth_cm"] == 55.0

        stats = db.get_db_stats()
        assert stats["total_user_feedback"] == 3


def test_orchestrator_report_branch_writes_to_user_feedback():
    """Kiểm tra khi người dùng báo ngập qua câu hỏi tiếng Việt (nhánh REPORT) -> lưu thẳng vào user_feedback."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = os.path.join(tmpdir, "test_orch.db")
        orch = FloodPipelineOrchestrator(db_path=db_file)

        trace = orch.run(
            "Báo ngập: đường Huỳnh Tấn Phát đang ngập sâu 45cm chết máy!",
            force_fallback=True,
            out_map_path=None,
        )
        assert trace.decision.branch == RouteBranch.REPORT
        assert trace.decision.report_data is not None
        assert trace.decision.report_data.get("feedback_id") is not None

        recent = orch.db_manager.get_recent_user_feedback(limit=5)
        assert len(recent) == 1
        assert recent[0]["reported_status"] == "deep"


def test_pathfinder_ewma_dynamic_feedback_update():
    """Kiểm tra cập nhật trọng số ngập trực tiếp trên đồ thị trong bộ nhớ theo công thức EWMA."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = os.path.join(tmpdir, "test_ewma.db")
        orch = FloodPipelineOrchestrator(db_path=db_file)
        updated = orch.pathfinder.apply_community_feedback_to_graph(
            location_or_road_name="Nguyễn Thị Thập",
            reported_status="deep",
            water_depth_cm=50.0,
            alpha_ewma=0.5,
        )
        assert updated > 0


def test_benchmark_runner_100_queries_sla():
    """Kiểm tra benchmark_runner chạy 100 truy vấn đạt SLA < 50ms."""
    with tempfile.TemporaryDirectory() as tmpdir:
        out_json = os.path.join(tmpdir, "bench.json")
        summary = run_100_query_benchmark(output_json_path=out_json)
        assert summary["total_queries"] == 100
        assert summary["avg_latency_ms"] < 50.0
        assert os.path.exists(out_json)


def test_single_report_does_not_change_in_memory_graph_until_consensus():
    """Một báo cáo lẻ không được làm đổi đồ thị RAM; đủ 3 báo cáo trùng khớp mới cập nhật."""
    with tempfile.TemporaryDirectory() as tmpdir:
        orch = FloodPipelineOrchestrator(db_path=os.path.join(tmpdir, "gate.db"))

        r1 = orch.record_community_feedback("Nguyễn Thị Thập", "deep", 50.0)
        r2 = orch.record_community_feedback("Nguyễn Thị Thập", "deep", 50.0)
        assert r1["consensus_reached"] is False and r1["in_memory_edges_updated"] == 0
        assert r2["consensus_reached"] is False and r2["in_memory_edges_updated"] == 0

        r3 = orch.record_community_feedback("Nguyễn Thị Thập", "deep", 50.0)
        assert r3["consensus_reached"] is True
        assert r3["in_memory_edges_updated"] > 0


def test_alpha_sensitivity_is_deterministic_math():
    """Độ nhạy alpha là tính toán tất định: nền 5 cm, báo 40 cm, alpha=0.35 -> 17.25 cm sau báo cáo đầu."""
    from evaluation.parameter_study import run_alpha_sensitivity

    rows = {r["alpha"]: r for r in run_alpha_sensitivity()}
    assert rows[0.35]["after_1_report_cm"] == 17.25
    assert rows[0.125]["after_1_report_cm"] == 9.38
    assert rows[1.0]["single_false_report_exceeds_motorbike"] is True


def test_google_maps_style_address_autocomplete_and_parameter_charts(tmp_path):
    """Kiểm tra gợi ý địa chỉ tự động kiểu Google Maps ('15 trần xuân' -> '15 Đường Trần Xuân Soạn, Quận 7') và biểu đồ tham số."""
    import sqlite3
    from src.ui.address_autocomplete import AddressAutocompleteService
    from src.ui.charts import build_alpha_ewma_sensitivity_chart, build_beta_pareto_sweep_chart
    from evaluation.parameter_study import run_alpha_sensitivity

    # An explicit synthetic catalog tests DB loading without a developer's DB.
    db_path = tmp_path / "autocomplete.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE road_master (road_id INTEGER, name TEXT)")
        conn.execute("CREATE TABLE routing_edges (parent_road_id INTEGER, geom TEXT)")
        conn.executemany(
            "INSERT INTO road_master VALUES (?, ?)",
            [(i, f"Đường kiểm thử {i}") for i in range(2000)],
        )
        conn.executemany(
            "INSERT INTO routing_edges VALUES (?, ?)",
            [(i, "LINESTRING (106.70 10.74, 106.71 10.75)") for i in range(2000)],
        )
    ac_svc = AddressAutocompleteService(str(db_path))
    assert len(ac_svc._street_catalog) >= 2000
    assert any(item.primary_label == "Đường kiểm thử 1999" for item in ac_svc.suggest("kiểm thử 1999"))

    sugs_txs = ac_svc.suggest("15 trần xuân", limit=4)
    assert len(sugs_txs) >= 2
    assert sugs_txs[0].display_text == "15 Đường Trần Xuân Soạn, Quận 7"
    assert "Trần Xuân Soạn" in sugs_txs[1].display_text

    sugs_pth = ac_svc.suggest("28 phạm thế", limit=4)
    assert len(sugs_pth) >= 1
    assert sugs_pth[0].display_text == "28 Đường Phạm Thế Hiển, Quận 8"

    alpha_rows = run_alpha_sensitivity()
    fig_alpha = build_alpha_ewma_sensitivity_chart(alpha_rows)
    assert len(fig_alpha.data) == 5

    beta_sample = [
        {"beta": 0.0, "avg_risk_reduction_percent": 26.22, "avg_detour_overhead_percent": 35.73, "route_differs_from_shortest_percent": 32.0},
        {"beta": 4.5, "avg_risk_reduction_percent": 40.79, "avg_detour_overhead_percent": 53.37, "route_differs_from_shortest_percent": 50.7},
    ]
    fig_beta = build_beta_pareto_sweep_chart(beta_sample)
    assert len(fig_beta.data) == 3


def test_stage1_unified_theme_css_design_system():
    """Kiểm tra Giai đoạn 1: File assets/theme.css tồn tại và chứa đầy đủ CSS Variables, Dark Mode & Classes chuẩn."""
    from src.ui.liquid_glass_theme import load_theme_css_text

    css = load_theme_css_text()
    assert len(css) > 1000
    for token in [
        "--primary: #0F766E",
        "--primary-soft: #CCFBF1",
        "--accent: #0EA5E9",
        "--risk-safe: #2563EB",
        "--risk-low: #EAB308",
        "--risk-mid: #F97316",
        "--risk-high: #DC2626",
        "--bg-main: #F4F7FA",
        "--surface: #FFFFFF",
        "--heading: #0F172A",
        "--muted-text: #64748B",
        "--border-color: #E2E8F0",
        ".card",
        ".chip",
        ".btn-primary",
        ".btn-ghost",
        ".stat-card",
        ".badge-risk-safe",
        ".badge-risk-low",
        ".badge-risk-mid",
        ".badge-risk-high",
        "prefers-color-scheme: dark",
    ]:
        assert token in css, f"Missing design system token: {token}"


def test_stage2_animations_and_plotly_transitions():
    """Kiểm tra Giai đoạn 2: Animation 60fps (transform/opacity), prefers-reduced-motion và Plotly transition 400ms."""
    from src.ui.liquid_glass_theme import load_theme_css_text
    from src.ui.charts import build_flood_hub_forecast_chart
    from src.schemas.pipeline_schemas import RainLevel

    css = load_theme_css_text()
    for anim_token in [
        "cubic-bezier(.22, .61, .36, 1)",
        "@media (prefers-reduced-motion: reduce)",
        ".tab-view-enter",
        ".skeleton-shimmer",
        ".stagger-1",
        ".stagger-2",
        "scale(0.98)",
    ]:
        assert anim_token in css, f"Missing Stage 2 animation token: {anim_token}"

    fig = build_flood_hub_forecast_chart(RainLevel.HEAVY)
    assert fig.layout.transition.duration == 400
    assert fig.layout.transition.easing == "cubic-in-out"


def test_stage3_tabs_and_community_timeline_fix():
    """Verify Stage 3 chart layout fixes, 3D camera eye, and community report timeline helpers."""
    from datetime import datetime, timedelta
    import app
    from src.ui.charts import (
        _build_3d_terrain_surface_figure,
        build_alpha_ewma_sensitivity_chart,
        build_beta_pareto_sweep_chart,
        build_flood_hub_forecast_chart,
    )

    # 1. Verify community report road name & relative time formatting fix
    five_mins_ago = (datetime.now() - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
    rel_str = app._format_relative_time_vn(five_mins_ago)
    assert "phút trước" in rel_str or "Vừa xong" in rel_str

    sample_row = {
        "feedback_id": 1,
        "edge_sub_id": "Đường Trần Xuân Soạn",
        "reported_status": "SEVERE",
        "water_depth_cm": 35.0,
        "timestamp": five_mins_ago,
    }
    assert app._resolve_display_road_name(sample_row) == "Đường Trần Xuân Soạn"

    # 2. Verify Plotly chart margins, legend placement, and empty internal title
    sample_beta_rows = [
        {"beta": 0.0, "avg_risk_reduction_percent": 0.0, "avg_detour_percent": 0.0, "route_differs_from_shortest_percent": 0.0},
        {"beta": 4.5, "avg_risk_reduction_percent": 40.79, "avg_detour_percent": 48.47, "route_differs_from_shortest_percent": 82.0},
    ]
    sample_alpha_rows = [
        {"alpha": 0.35, "after_1_report_cm": 15.5, "after_2_reports_cm": 22.3, "after_3_reports_cm": 35.0},
    ]
    for fig in (
        build_flood_hub_forecast_chart(RainLevel.HEAVY),
        build_beta_pareto_sweep_chart(sample_beta_rows),
        build_alpha_ewma_sensitivity_chart(sample_alpha_rows),
    ):
        assert fig.layout.title.text == ""
        assert fig.layout.legend.orientation == "h"
        assert fig.layout.legend.y == -0.25
        assert fig.layout.margin.b == 90
        assert fig.layout.margin.l == 60

    # 3. Verify 3D terrain camera eye distance using orchestrator computation
    orchestrator = FloodPipelineOrchestrator()
    trace = orchestrator.run(
        "Mưa to quá, từ Lotte Mart Q7 về ĐH Tôn Đức Thắng đi đường nào đỡ ngập?",
        force_fallback=True,
        out_map_path=None,
    )
    fig_3d = _build_3d_terrain_surface_figure(
        computation=trace.computation,
        origin_name="Lotte Mart Q7",
        dest_name="ĐH Tôn Đức Thắng",
    )
    assert fig_3d.layout.scene.camera.eye.x == 1.6
    assert fig_3d.layout.scene.camera.eye.y == 1.6
    assert fig_3d.layout.scene.camera.eye.z == 0.9


def test_stage4_sticky_header_and_pill_tabs():
    """Verify Stage 4 sticky glass header and pill-style touch-friendly tab bar (>=40px)."""
    import inspect
    from src.ui.liquid_glass_theme import load_theme_css_text, render_hero_header

    css = load_theme_css_text()
    for token in (
        "position: sticky",
        "backdrop-filter: blur(12px)",
        ".st-key-ui_top_page_nav div[role=\"radiogroup\"]",
        "min-height: 40px !important",
        "border-radius: var(--radius-chip) !important",
    ):
        assert token in css, f"Missing Stage 4 CSS token: {token}"

    header_src = inspect.getsource(render_hero_header)
    assert "fa-header-right" in header_src
    assert "Quận 7, Quận 8 &amp; Nhà Bè (2.256 tuyến)" in header_src


def test_fix_dark_mode_header_contrast_and_pipeline_stepper_attributes():
    """Verify clean white SaaS header, white route compare cards with dark text, and Tab 4 attribute access."""
    from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
    from src.ui.liquid_glass_theme import load_theme_css_text

    # 1. Check clean white SaaS header and card text styles
    css = load_theme_css_text()
    assert ".fa-header" in css
    assert ".route-compact-box" in css
    assert ".route-distance-big" in css
    assert "#0F766E" in css

    # 2. Check Tab 4 Stepper details formatting with real pipeline trace
    orch = FloodPipelineOrchestrator()
    trace = orch.run(
        "Mưa to quá, từ Lotte Mart Q7 về ĐH Tôn Đức Thắng đi đường nào đỡ ngập?",
        force_fallback=True,
        out_map_path=None,
    )
    assert trace is not None

    # Simulate what _render_page_verification_and_parameters does for all 7 steps
    t_ms = trace.final_response.execution_time_ms
    c = trace.computation
    raw_q = getattr(trace.request, "raw_query", "") if hasattr(trace, "request") else ""
    clean_q = raw_q.strip()

    v_notes = "Đã kiểm chứng"
    if trace.verification:
        if trace.verification.is_valid:
            passed_str = ", ".join(trace.verification.passed_checks) if trace.verification.passed_checks else "Tất cả hợp lệ"
            v_notes = f"Hợp lệ (Đạt: {passed_str})"
        else:
            failed_str = ", ".join(trace.verification.failed_checks) if trace.verification.failed_checks else "Phát hiện vi phạm"
            v_notes = f"Cảnh báo vi phạm ({failed_str})"

    step_details = {
        1: (f"{t_ms.get('1_request_ms', 0.1):.2f} ms", f"Câu truy vấn thô: \"{raw_q}\"", f"Chuỗi chuẩn hóa: \"{clean_q}\""),
        2: (f"{t_ms.get('2_understand_ms', 0.0):.2f} ms", f"Chuỗi đầu vào: \"{clean_q}\"", f"ExtractedIntent: Điểm đi='{trace.intent.origin}'"),
        3: (f"{t_ms.get('3_route_ms', 0.5):.2f} ms", f"Điểm đi='{trace.intent.origin}'", f"Nhánh: {trace.decision.branch.value.upper()}"),
        4: (f"{t_ms.get('4_5_compute_reason_ms', 6.8):.2f} ms", "Đồ thị hành lang", f"P_short = {c.shortest_path.total_length_m:.0f}m" if c else ""),
        5: (f"{t_ms.get('4_5_compute_reason_ms', 6.8):.2f} ms", "So sánh", f"Đi vòng +{c.distance_overhead_m:.0f}m" if c else ""),
        6: (f"{t_ms.get('6_verify_ms', 0.1):.2f} ms", "Ràng buộc cứng", f"Hợp lệ ({trace.verification.is_valid}) • {v_notes}" if trace.verification else ""),
        7: (f"{t_ms.get('7_respond_ms', 0.1):.2f} ms", "Kết quả", f"Câu trả lời: {trace.final_response.natural_language_answer[:50]}"),
    }
    for step_idx in range(1, 8):
        s_time, s_in, s_out = step_details[step_idx]
        assert s_time and s_in and s_out


def test_stage5_responsive_breakpoints_and_wcag_accessibility():
    """Verify Stage 5 responsive breakpoints (>=1200, 768-1199, <768), focus rings, 40px touch targets, and icon+label risk badges."""
    import inspect
    from src.ui.liquid_glass_theme import load_theme_css_text, render_flood_risk_legend_card

    css = load_theme_css_text()
    for token in (
        "@media (min-width: 1200px)",
        "@media (min-width: 768px) and (max-width: 1199px)",
        "@media (max-width: 767px)",
        ":focus-visible",
        "outline: 2.5px solid var(--primary) !important",
        "min-height: 40px !important",
        "-webkit-overflow-scrolling: touch",
    ):
        assert token in css, f"Missing Stage 5 CSS token: {token}"

    legend_src = inspect.getsource(render_flood_risk_legend_card)
    for badge_label in ("⚠️ Nguy hiểm", "⚡ Cảnh báo", "💧 Nhẹ", "🛡️ An toàn"):
        assert badge_label in legend_src, f"Missing icon+label risk badge: {badge_label}"




