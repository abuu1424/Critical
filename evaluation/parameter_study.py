"""
evaluation/parameter_study.py
Thí nghiệm CHẠY THẬT cho 2 tham số của đồ án (kết quả lưu CSV/JSON, không nhập tay):

1. Quét beta (hệ số phạt rủi ro ngập) trên đúng 100 truy vấn của benchmark_runner:
   - Tắt cơ chế tự hiệu chỉnh (max_detour_ratio rất lớn) để thấy tác động THUẦN của beta.
   - Đo: % đi vòng, % giảm rủi ro, % truy vấn có P_safe khác P_short.
2. Độ nhạy alpha (EWMA) bằng tính toán toán học tất định (không phải đo đạc):
   h_new = (1 - alpha) * h_old + alpha * h_reported
   với ví dụ minh họa: mức nước nền 5 cm, người dân báo 40 cm.

Chạy:  python -m evaluation.parameter_study
Đầu ra: evaluation/results/beta_sweep.csv, alpha_sensitivity.csv, parameter_study.json

LƯU Ý TRUNG THỰC: điểm rủi ro của đồ thị hiện là giá trị gán tay (osm_corridor_geometries.py);
beta tối ưu ở đây là tối ưu TRÊN MÔ HÌNH HIỆN TẠI, chưa được kiểm chứng bằng điểm ngập quan sát thật.
"""

import csv
import json
import os
from typing import Any, Dict, List, Tuple

from src.deterministic.osm_corridor_geometries import OSM_CORRIDOR_NODES
from src.deterministic.pathfinder import FloodAwarePathfinder
from src.schemas.pipeline_schemas import RainLevel, VehicleType

RESULTS_DIR = "evaluation/results"
BETA_GRID: List[float] = [round(0.5 * i, 1) for i in range(0, 21)]  # 0.0 .. 10.0
ALPHA_GRID: List[float] = [0.125, 0.25, 0.35, 0.5, 1.0]
SCOOTER_CLEARANCE_CM = 15.0
MOTORBIKE_CLEARANCE_CM = 25.0
BASE_DEPTH_CM = 5.0
REPORTED_DEPTH_CM = 40.0
MAX_DETOUR_FOR_ACCEPTANCE_PCT = 50.0


def build_query_set(total: int = 100) -> List[Tuple[Tuple[float, float], Tuple[float, float], RainLevel, VehicleType]]:
    """Dựng đúng bộ 100 truy vấn như benchmark_runner (cùng thứ tự, cùng cách xoay mưa/xe)."""
    keys = list(OSM_CORRIDOR_NODES.keys())
    rains = [RainLevel.NONE, RainLevel.LIGHT, RainLevel.MEDIUM, RainLevel.HEAVY]
    vehicles = [VehicleType.SCOOTER, VehicleType.MOTORBIKE, VehicleType.CAR]
    out = []
    idx = 0
    for i in range(len(keys)):
        for j in range(len(keys)):
            if i == j or idx >= total:
                continue
            u, v = OSM_CORRIDOR_NODES[keys[i]], OSM_CORRIDOR_NODES[keys[j]]
            out.append(
                (
                    (float(u["y"]), float(u["x"])),
                    (float(v["y"]), float(v["x"])),
                    rains[idx % 4],
                    vehicles[idx % 3],
                )
            )
            idx += 1
    return out


def run_beta_sweep() -> List[Dict[str, Any]]:
    pf = FloodAwarePathfinder(enable_edge_splitting=True)
    queries = build_query_set()
    rows: List[Dict[str, Any]] = []
    for beta in BETA_GRID:
        detours, reductions = [], []
        changed = 0
        within_bound = 0
        considered = 0
        for orig, dest, rain, veh in queries:
            if rain == RainLevel.NONE:
                continue  # trời khô: không có phạt ngập, không đưa vào thống kê
            res = pf.compute_routes(
                origin_coords=orig,
                dest_coords=dest,
                rain_level=rain,
                vehicle_type=veh,
                beta=beta,
                max_detour_ratio=1e6,  # tắt tự hiệu chỉnh để quan sát tác động thuần của beta
            )
            considered += 1
            detours.append(res.distance_overhead_percent)
            reductions.append(res.risk_reduction_percent)
            if res.flood_aware_path.node_ids != res.shortest_path.node_ids:
                changed += 1
            if res.distance_overhead_percent <= MAX_DETOUR_FOR_ACCEPTANCE_PCT:
                within_bound += 1
        n = max(1, considered)
        rows.append(
            {
                "beta": beta,
                "queries_considered": considered,
                "avg_detour_percent": round(sum(detours) / n, 2),
                "max_detour_percent": round(max(detours), 2) if detours else 0.0,
                "avg_risk_reduction_percent": round(sum(reductions) / n, 2),
                "route_differs_from_shortest_percent": round(100.0 * changed / n, 1),
                "within_50pct_detour_percent": round(100.0 * within_bound / n, 1),
            }
        )
    return rows


def run_alpha_sensitivity() -> List[Dict[str, Any]]:
    """Tính toán tất định: sau k báo cáo cùng mức 40 cm, mức nước ước lượng là bao nhiêu."""
    rows: List[Dict[str, Any]] = []
    for alpha in ALPHA_GRID:
        h = BASE_DEPTH_CM
        series: List[float] = []
        reports_to_scooter = None
        reports_to_motorbike = None
        for k in range(1, 11):
            h = (1.0 - alpha) * h + alpha * REPORTED_DEPTH_CM
            series.append(round(h, 2))
            if reports_to_scooter is None and h > SCOOTER_CLEARANCE_CM:
                reports_to_scooter = k
            if reports_to_motorbike is None and h > MOTORBIKE_CLEARANCE_CM:
                reports_to_motorbike = k
        rows.append(
            {
                "alpha": alpha,
                "after_1_report_cm": series[0],
                "after_2_reports_cm": series[1],
                "after_3_reports_cm": series[2],
                "reports_to_exceed_scooter_15cm": reports_to_scooter,
                "reports_to_exceed_motorbike_25cm": reports_to_motorbike,
                "single_false_report_exceeds_scooter": series[0] > SCOOTER_CLEARANCE_CM,
                "single_false_report_exceeds_motorbike": series[0] > MOTORBIKE_CLEARANCE_CM,
            }
        )
    return rows


def _write_csv(path: str, rows: List[Dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main() -> Dict[str, Any]:
    os.makedirs(RESULTS_DIR, exist_ok=True)
    beta_rows = run_beta_sweep()
    alpha_rows = run_alpha_sensitivity()
    _write_csv(os.path.join(RESULTS_DIR, "beta_sweep.csv"), beta_rows)
    _write_csv(os.path.join(RESULTS_DIR, "alpha_sensitivity.csv"), alpha_rows)
    payload = {
        "note": "beta_sweep = đo thật trên mô hình hiện tại (rủi ro gán tay); alpha_sensitivity = tính toán toán học minh họa",
        "beta_sweep": beta_rows,
        "alpha_sensitivity": alpha_rows,
    }
    with open(os.path.join(RESULTS_DIR, "parameter_study.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return payload


if __name__ == "__main__":
    out = main()
    print("=== QUÉT BETA (100 truy vấn, bỏ truy vấn trời khô) ===")
    print("beta | detour_TB% | detour_max% | giam_rui_ro_TB% | khac_P_short% | trong_nguong_50%")
    for r in out["beta_sweep"]:
        print(
            f"{r['beta']:>4} | {r['avg_detour_percent']:>10} | {r['max_detour_percent']:>11} | "
            f"{r['avg_risk_reduction_percent']:>15} | {r['route_differs_from_shortest_percent']:>13} | "
            f"{r['within_50pct_detour_percent']:>16}"
        )
    print("\n=== ĐỘ NHẠY ALPHA (nền 5 cm, báo 40 cm) ===")
    for r in out["alpha_sensitivity"]:
        print(r)

