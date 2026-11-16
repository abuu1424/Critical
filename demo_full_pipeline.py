"""
demo_full_pipeline.py
Kich ban Demo Tuong Tac Nhap Input Truc Tiep Tu Nguoi Dung (CLI):
Nguoi dung tu go cau hoi tieng Viet bat ky -> Pipeline 7 buoc xu ly va xuat ban do HTML.
"""

import sys
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator


def print_trace(trace) -> None:
    """In chi tiet ket qua 7 buoc cua Pipeline ra man hinh console."""
    print("\n" + "=" * 72)
    print(f"[BƯỚC 1: REQUEST] Câu hỏi đầu vào: '{trace.request.raw_query}'")

    print(
        "\n[BƯỚC 2: UNDERSTAND] AI Bóc tách thực thể "
        f"(Nguồn: {trace.intent.extraction_source.upper()} - "
        f"{trace.final_response.execution_time_ms.get('2_understand_ms', 0)}ms):"
    )
    print(f" -> Điểm xuất phát (origin):      {trace.intent.origin}")
    print(f" -> Điểm đến (destination):       {trace.intent.destination}")
    print(f" -> Mức độ mưa (rain_level):      {trace.intent.rain_level.value}")
    print(f" -> Báo ngập cộng đồng (report):  {trace.intent.is_community_report}")
    print(f" -> Đòi cam kết 100% không ngập:  {trace.intent.asks_absolute_guarantee}")

    print("\n[BƯỚC 3: ROUTE] Bộ điều phối tất định 5 nhánh (DeterministicRouter):")
    print(f" -> Nhánh được chọn: [{trace.decision.branch.value.upper()}] (Mã lý do: {trace.decision.reason_code})")
    if trace.decision.resolved_origin_coords:
        print(f" -> Tọa độ điểm đi:  {trace.decision.resolved_origin_coords}")
    if trace.decision.resolved_dest_coords:
        print(f" -> Tọa độ điểm đến: {trace.decision.resolved_dest_coords}")
    if trace.decision.warning_messages:
        for w in trace.decision.warning_messages:
            print(f" -> Cảnh báo:        ⚠️ {w}")

    if trace.computation:
        c = trace.computation
        print("\n[BƯỚC 4 & 5: COMPUTE & REASON] Dijkstra 2 tuyến trên đồ thị Quận 7 (đã cắt cạnh 50-100m & bám khít LineString):")
        print(
            f" -> Tuyến ngắn nhất (P_short):  {c.shortest_path.total_length_m}m "
            f"| Rủi ro ngập TB: {c.shortest_path.average_risk_score*100:.0f}% "
            f"| Độ trũng max: {c.shortest_path.max_sink_depth_m}m "
            f"| Số điểm uốn GPS: {len(c.shortest_path.coordinates)}"
        )
        print(
            f" -> Tuyến tránh ngập (P_safe):  {c.flood_aware_path.total_length_m}m "
            f"| Rủi ro ngập TB: {c.flood_aware_path.average_risk_score*100:.0f}% "
            f"| Độ trũng max: {c.flood_aware_path.max_sink_depth_m}m "
            f"| Số điểm uốn GPS: {len(c.flood_aware_path.coordinates)}"
        )
        print(
            f" -> So sánh đánh đổi:           Đi xa hơn +{c.distance_overhead_m}m (+{c.distance_overhead_percent}%) "
            f"| Giảm {c.risk_reduction_percent}% rủi ro ngập"
        )
        status_name = c.routing_status.value if hasattr(c.routing_status, "value") else str(c.routing_status)
        print(f" -> Trạng thái tối ưu Pareto:    [{status_name}] (Beta = {c.applied_beta}, Gamma = {c.applied_gamma}, {c.pruning_status})")
        if c.flood_aware_path.turn_by_turn_steps:
            print(" -> Chỉ dẫn từng chặng (Turn-by-Turn GPS Navigation):")
            for step in c.flood_aware_path.turn_by_turn_steps:
                print(f"    {step}")
        print(f" -> Thời gian chạy Dijkstra:    {trace.final_response.execution_time_ms.get('4_5_compute_reason_ms', 0)} ms")

    if trace.verification:
        print("\n[BƯỚC 6: VERIFY] Kiểm chứng an toàn lộ trình:")
        print(f" -> Hợp lệ (is_valid): {trace.verification.is_valid} | Checks: {trace.verification.passed_checks}")

    print("\n[BƯỚC 7: RESPOND / ACT] Câu trả lời dành cho người dùng:")
    print("-" * 72)
    print(trace.final_response.natural_language_answer)
    print(f"\n📌 {trace.final_response.disclaimer}")
    if trace.map_html_path:
        print(f"🗺️  Đã xuất bản đồ so sánh trực quan tại: {trace.map_html_path}")
    print("=" * 72)


def main() -> None:
    print("=" * 72)
    print("🌊 FLOOD-AWARE ROUTE ASSISTANT - NHẬP CÂU HỎI TRỰC TIẾP TỪ NGƯỜI DÙNG")
    print("=" * 72)
    print("💡 Các địa danh hỗ trợ tại Quận 7: Lotte Mart Q7, ĐH Tôn Đức Thắng (TDTU),")
    print("   ĐH RMIT, Cầu Kênh Tẻ, Crescent Mall (Phú Mỹ Hưng), KDC Him Lam, Cầu Rạch Đĩa...")
    print("   (Gõ 'q' hoặc 'exit' để thoát chương trình)")

    orchestrator = FloodPipelineOrchestrator()

    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
        trace = orchestrator.run(query)
        print_trace(trace)
        return

    while True:
        try:
            user_query = input("\n👉 Nhập câu hỏi của bạn: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nĐã kết thúc chương trình.")
            break

        if not user_query or user_query.lower() in ("q", "quit", "exit"):
            print("Đã kết thúc chương trình. Hẹn gặp lại!")
            break

        trace = orchestrator.run(user_query)
        print_trace(trace)


if __name__ == "__main__":
    main()
