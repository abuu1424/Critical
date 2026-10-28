"""
tests/test_pipeline_demo.py
Bo kiem thu tu dong End-to-End cho Pipeline 7 buoc (FloodPipelineOrchestrator)
va co che Fallback Regex tinh (src/ai/fallback_rules.py).
"""

import pytest
from src.api_or_ui.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import RouteBranch, RainLevel


@pytest.fixture(scope="module")
def orchestrator():
    return FloodPipelineOrchestrator()


def test_pipeline_compute_branch_normal_rain(orchestrator):
    """Test cau hoi hop le mua vua -> Nhanh COMPUTE, tim ra 2 tuyen P_short va P_safe."""
    trace = orchestrator.run(
        "Trời mưa vừa, từ Lotte Mart Q7 đến ĐH Tôn Đức Thắng đi đường nào?",
        force_fallback=True,
        out_map_path=None,
    )
    assert trace.decision.branch == RouteBranch.COMPUTE
    assert trace.computation is not None
    assert trace.computation.shortest_path.total_length_m > 0
    assert trace.computation.flood_aware_path.total_length_m >= trace.computation.shortest_path.total_length_m
    assert trace.computation.risk_reduction_percent > 0


def test_pipeline_warn_branch_heavy_rain(orchestrator):
    """Test cau hoi mua to -> Nhanh WARN nhung van tinh toan Dijkstra 2 tuyen."""
    trace = orchestrator.run(
        "Mưa to quá, từ Lotte Mart Q7 về ĐH Tôn Đức Thắng đi đường nào đỡ ngập?",
        force_fallback=True,
        out_map_path=None,
    )
    assert trace.intent.rain_level == RainLevel.HEAVY
    assert trace.decision.branch == RouteBranch.WARN
    assert trace.computation is not None
    assert trace.computation.risk_reduction_percent > 50.0


def test_pipeline_clarify_branch_missing_origin(orchestrator):
    """Test cau hoi thieu diem di -> Nhanh CLARIFY."""
    trace = orchestrator.run(
        "Mình muốn đi đến Crescent Mall thì đi đường nào?",
        force_fallback=True,
        out_map_path=None,
    )
    assert trace.decision.branch == RouteBranch.CLARIFY
    assert trace.computation is None


def test_pipeline_report_branch_community_feedback(orchestrator):
    """Test cau bao ngap tu nguoi dan -> Nhanh REPORT."""
    trace = orchestrator.run(
        "Báo ngập: đường Huỳnh Tấn Phát đang ngập sâu chết máy!",
        force_fallback=True,
        out_map_path=None,
    )
    assert trace.intent.is_community_report is True
    assert trace.decision.branch == RouteBranch.REPORT
    assert trace.decision.report_data["flood_status"] == "deep"


def test_pipeline_refuse_branch_absolute_guarantee(orchestrator):
    """Test cau hoi doi cam ket 100% khong ngap -> Nhanh REFUSE."""
    trace = orchestrator.run(
        "Từ Lotte Mart Q7 về ĐH Tôn Đức Thắng nhưng phải cam kết 100% không ngập nhé!",
        force_fallback=True,
        out_map_path=None,
    )
    assert trace.intent.asks_absolute_guarantee is True
    assert trace.decision.branch == RouteBranch.REFUSE


def test_pipeline_refuse_branch_out_of_bounds(orchestrator):
    """Test cau hoi ngoai khu vuc Quan 7, Quan 8, Nha Be -> Nhanh REFUSE."""
    trace = orchestrator.run(
        "Từ Hồ Gươm đến ĐH Tôn Đức Thắng đi đường nào?",
        force_fallback=True,
        out_map_path=None,
    )
    assert trace.decision.branch == RouteBranch.REFUSE
    assert trace.decision.reason_code == "ORIGIN_OUT_OF_BOUNDS"

