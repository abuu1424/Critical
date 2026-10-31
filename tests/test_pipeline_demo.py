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


def test_visual_charts_ors_and_flood_hub(orchestrator):
    """Kiem tra 2 ham dung bieu do OpenRouteService 3D Profile va Google Flood Hub Forecast."""
    from app import build_ors_elevation_chart, build_flood_hub_forecast_chart
    from src.schemas.pipeline_schemas import VehicleType

    trace = orchestrator.run(
        "Mưa to quá, từ Lotte Mart Q7 về ĐH Tôn Đức Thắng đi đường nào đỡ ngập?",
        force_fallback=True,
        out_map_path=None,
    )
    assert trace.computation is not None

    ors_fig = build_ors_elevation_chart(trace.computation, vehicle_type=VehicleType.SCOOTER)
    assert len(ors_fig.data) >= 3

    hub_fig = build_flood_hub_forecast_chart(rain_level=RainLevel.HEAVY)
    assert len(hub_fig.data) == 5
    assert "Google Flood Hub" not in hub_fig.layout.title.text


def test_screenshot_1_house_number_addresses_pham_the_hien_to_le_van_linh(orchestrator):
    """Test dia chi co so nha ('28 duong pham the hien toi 14 le van linh') -> Nhanh WARN (khong bi CLARIFY)."""
    trace = orchestrator.run(
        "Mưa to quá, làm sao để đi từ 28 đường phạm thế hiển tới 14 lê văn linh",
        force_fallback=True,
        out_map_path=None,
    )
    assert trace.decision.branch == RouteBranch.WARN
    assert trace.computation is not None
    assert trace.computation.risk_reduction_percent > 0.0


def test_screenshot_2_vision_scooter_avoid_stall_not_report(orchestrator):
    """Test cau hoi tim duong co tu 'ngap nang', 'chet may' -> Nhanh WARN (khong bi nham sang REPORT)."""
    from src.schemas.pipeline_schemas import VehicleType

    trace = orchestrator.run(
        "Mưa lớn ngập nặng rồi, mình đi xe tay ga Vision từ Lotte Mart Quận 7 về ĐH Tôn Đức Thắng thì đi ngả nào không bị chết máy?",
        force_fallback=True,
        out_map_path=None,
    )
    assert trace.intent.is_community_report is False
    assert trace.intent.vehicle_type == VehicleType.SCOOTER
    assert trace.decision.branch == RouteBranch.WARN
    assert trace.computation is not None
    assert trace.computation.risk_reduction_percent > 0.0


def test_screenshot_3_crescent_mall_di_cau_phu_my_car(orchestrator):
    """Test cau truc 'tu Crescent Mall di cau Phu My' voi xe o to -> Nhanh COMPUTE (khong bi CLARIFY)."""
    from src.schemas.pipeline_schemas import VehicleType

    trace = orchestrator.run(
        "Trời đang mưa vừa, mình lái ô tô từ Crescent Mall đi cầu Phú Mỹ thì chọn lộ trình nào?",
        force_fallback=True,
        out_map_path=None,
    )
    assert trace.intent.vehicle_type == VehicleType.CAR
    assert trace.decision.branch == RouteBranch.COMPUTE
    assert trace.computation is not None
    assert trace.computation.risk_reduction_percent > 0.0


def test_screenshot_4_nha_be_le_van_luong_to_huynh_tan_phat_avoid_deep_flood(orchestrator):
    """Test cau hoi 'chi duong ... tranh doan ngap sau' -> Nhanh WARN (khong bi nham sang REPORT)."""
    trace = orchestrator.run(
        "Mưa bão lớn quá, chỉ đường từ đường Lê Văn Lương Nhà Bè đến đường Huỳnh Tấn Phát tránh đoạn ngập sâu giúp mình",
        force_fallback=True,
        out_map_path=None,
    )
    assert trace.intent.is_community_report is False
    assert trace.decision.branch == RouteBranch.WARN
    assert trace.computation is not None
    assert trace.computation.risk_reduction_percent > 0.0


def test_chat_assistant_greetings_and_today_status(orchestrator):
    """Test khung chat hoi thoai tu nhien voi 'xin chao' va 'hom nay ntn'."""
    from src.api_or_ui.chat_assistant import (
        is_conversational_greeting_or_status,
        process_user_chat_turn,
    )

    assert is_conversational_greeting_or_status("xin chào") is True
    assert is_conversational_greeting_or_status("hôm nay ntn") is True
    assert is_conversational_greeting_or_status("Xin chào, từ Lotte Mart Q7 đến ĐH Tôn Đức Thắng đi đường nào?") is False

    msg_hello, trace_hello = process_user_chat_turn("xin chào", orchestrator, force_fallback=True)
    assert trace_hello is None
    assert msg_hello.branch_code == "CHAT"
    assert "Flood-Aware Route Assistant" in msg_hello.content

    msg_status, trace_status = process_user_chat_turn("hôm nay ntn", orchestrator, force_fallback=True)
    assert trace_status is None
    assert msg_status.branch_code == "CHAT"
    assert "Phú An" in msg_status.content

    msg_route, trace_route = process_user_chat_turn(
        "Mưa vừa đi từ Lotte Mart Q7 đến ĐH Tôn Đức Thắng",
        orchestrator,
        force_fallback=True,
    )
    assert trace_route is not None
    assert trace_route.computation is not None
    assert msg_route.route_summary is not None


def test_kenh_te_to_rmit_road_hugging_and_turn_by_turn_gps(orchestrator):
    """
    Kiem tra Viec 1 (Bam khit long duong that 100% bang WKT LineString)
    va Viec 2 (Bang Chi dan tung chang Turn-by-Turn GPS Navigation) tu Cau Kenh Te ve DH RMIT.
    """
    trace = orchestrator.run(
        "Mưa to quá, từ Cầu Kênh Tẻ về ĐH RMIT đi đường nào đỡ ngập?",
        force_fallback=True,
        out_map_path="data/processed/route_comparison.html",
    )
    assert trace.computation is not None
    c = trace.computation

    # Viec 1: Toa do 2 tuyen phai chua day du cac diem uon LineString (> 40 diem GPS bam sat khuc cua)
    assert len(c.shortest_path.coordinates) >= 40
    assert len(c.flood_aware_path.coordinates) >= 50
    assert c.shortest_path.total_length_m == 2600.0
    assert c.flood_aware_path.total_length_m == 3100.0

    # Viec 2: Bang chi dan tung chang (Turn-by-Turn GPS Navigation) gom 4 chang chuan Google Maps
    steps = c.flood_aware_path.turn_by_turn_steps
    assert len(steps) == 4
    assert "Chặng 1" in steps[0] and "Đường Nguyễn Hữu Thọ (450m)" in steps[0]
    assert "Chặng 2" in steps[1] and "Đường D1 – KDC Him Lam" in steps[1] and "650m" in steps[1]
    assert "Chặng 3" in steps[2] and "Đường Lê Văn Lương" in steps[2] and "1600m" in steps[2]
    assert "Chặng 4" in steps[3] and "Đại lộ Nguyễn Văn Linh (400m)" in steps[3] and "ĐH RMIT" in steps[3]
