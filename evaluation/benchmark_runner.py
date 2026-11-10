"""
evaluation/benchmark_runner.py
Script Benchmark Thực nghiệm 100 Truy vấn Tự động (Phục vụ Báo cáo Mục 6 - Evaluation):
- Chạy qua 100 cặp (điểm đi, điểm đến) ghép từ các nút trong `OSM_CORRIDOR_NODES`
  (hành lang Quận 7 - Quận 8 - Nhà Bè, ~16 nút có tên), KHÔNG phải ngẫu nhiên trên toàn bộ
  đồ thị OSM 28k nút. Mức mưa/loại xe xoay vòng theo chỉ số truy vấn.
- LƯU Ý TRUNG THỰC: điểm rủi ro của đồ thị này là giá trị gán tay; kết quả đo hiệu năng thuật toán,
  không phải đo độ chính xác ngập ngoài đời thực.
- Đánh giá trên 4 kịch bản mưa (NONE, LIGHT, MEDIUM, HEAVY) và 3 loại phương tiện (SCOOTER, MOTORBIKE, CAR).
- Đo lường:
  1. Thời gian chạy Dijkstra 2 tuyến trung bình (Mục tiêu SLA < 50ms).
  2. Tỷ lệ đi vòng trung bình (Detour Overhead %).
  3. Tỷ lệ giảm rủi ro ngập trung bình (Risk Reduction %).
  4. Tỷ lệ đạt chuẩn an toàn gầm xe (Pass Rate %).
"""

import json
import os
import time
from typing import Any, Dict, List

from src.deterministic.osm_corridor_geometries import OSM_CORRIDOR_NODES
from src.deterministic.pathfinder import FloodAwarePathfinder
from src.schemas.pipeline_schemas import RainLevel, VehicleType


def run_100_query_benchmark(output_json_path: str = "evaluation/benchmark_results.json") -> Dict[str, Any]:
    """Thực thi 100 truy vấn tìm đường đa mục tiêu và tổng hợp thống kê thực nghiệm."""
    pathfinder = FloodAwarePathfinder(enable_edge_splitting=True)
    node_keys = list(OSM_CORRIDOR_NODES.keys())

    rain_scenarios = [RainLevel.NONE, RainLevel.LIGHT, RainLevel.MEDIUM, RainLevel.HEAVY]
    vehicles = [VehicleType.SCOOTER, VehicleType.MOTORBIKE, VehicleType.CAR]

    latencies_ms: List[float] = []
    detour_percents: List[float] = []
    risk_reductions: List[float] = []
    records: List[Dict[str, Any]] = []

    query_idx = 0
    total_target = 100

    for i in range(len(node_keys)):
        for j in range(len(node_keys)):
            if i == j:
                continue
            if query_idx >= total_target:
                break

            u_key = node_keys[i]
            v_key = node_keys[j]
            u_info = OSM_CORRIDOR_NODES[u_key]
            v_info = OSM_CORRIDOR_NODES[v_key]

            orig = (float(u_info["y"]), float(u_info["x"]))
            dest = (float(v_info["y"]), float(v_info["x"]))
            rain = rain_scenarios[query_idx % len(rain_scenarios)]
            veh = vehicles[query_idx % len(vehicles)]

            t0 = time.perf_counter()
            res = pathfinder.compute_routes(
                origin_coords=orig,
                dest_coords=dest,
                rain_level=rain,
                vehicle_type=veh,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0

            latencies_ms.append(elapsed_ms)
            if rain != RainLevel.NONE:
                detour_percents.append(res.distance_overhead_percent)
                risk_reductions.append(res.risk_reduction_percent)

            records.append(
                {
                    "query_id": query_idx + 1,
                    "origin": u_key,
                    "destination": v_key,
                    "rain_level": rain.value,
                    "vehicle": veh.value,
                    "latency_ms": round(elapsed_ms, 3),
                    "shortest_m": res.shortest_path.total_length_m,
                    "safe_m": res.flood_aware_path.total_length_m,
                    "detour_percent": res.distance_overhead_percent,
                    "risk_reduction_percent": res.risk_reduction_percent,
                }
            )
            query_idx += 1
        if query_idx >= total_target:
            break

    avg_latency = sum(latencies_ms) / len(latencies_ms) if latencies_ms else 0.0
    max_latency = max(latencies_ms) if latencies_ms else 0.0
    avg_detour = sum(detour_percents) / len(detour_percents) if detour_percents else 0.0
    avg_risk_red = sum(risk_reductions) / len(risk_reductions) if risk_reductions else 0.0
    sla_pass_rate = (
        sum(1 for t in latencies_ms if t < 50.0) / len(latencies_ms) * 100.0
        if latencies_ms
        else 100.0
    )

    summary = {
        # Ghi rõ phạm vi đo để không bị hiểu nhầm là đo trên toàn bộ đồ thị OSM:
        "graph_nodes": pathfinder.graph.number_of_nodes(),
        "graph_edges": pathfinder.graph.number_of_edges(),
        "distinct_origin_dest_nodes": len(node_keys),
        "risk_source": "gán tay trong osm_corridor_geometries.py (chưa hiệu chỉnh bằng dữ liệu quan sát)",
        "total_queries": len(records),
        "avg_latency_ms": round(avg_latency, 3),
        "max_latency_ms": round(max_latency, 3),
        "sla_50ms_pass_rate_percent": round(sla_pass_rate, 1),
        "avg_detour_overhead_percent": round(avg_detour, 2),
        "avg_risk_reduction_percent": round(avg_risk_red, 2),
    }

    if output_json_path:
        os.makedirs(os.path.dirname(output_json_path), exist_ok=True)
        with open(output_json_path, "w", encoding="utf-8") as f:
            json.dump({"summary": summary, "queries": records}, f, ensure_ascii=False, indent=2)

    return summary


if __name__ == "__main__":
    stats = run_100_query_benchmark()
    print("=== KẾT QUẢ BENCHMARK 100 TRUY VẤN (FLOODAWARE) ===")
    for k, v in stats.items():
        print(f" - {k}: {v}")

