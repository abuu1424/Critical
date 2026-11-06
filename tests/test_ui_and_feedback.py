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
import pytest

from src.database.db_manager import DatabaseManager
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import RainLevel, RouteBranch, VehicleType
from src.ui import (
    ChatMessage,
    build_flood_hub_forecast_chart,
    build_ors_elevation_chart,
    process_user_chat_turn,
)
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
