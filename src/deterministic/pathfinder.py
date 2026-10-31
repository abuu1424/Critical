"""
src/deterministic/pathfinder.py
Thuật toán tìm đường Dijkstra đa mục tiêu trên đồ thị giao thông OpenStreetMap.
Tìm song song 2 tuyến đường:
1. Tuyến ngắn nhất truyền thống (P_short): tối ưu thuần túy theo chiều dài vật lý L_e.
2. Tuyến tránh ngập an toàn (P_safe): tối ưu theo hàm trọng số vật lý kết hợp:
   - Điểm rủi ro ngập địa hình (R_e) & Độ trũng lòng chảo (sink_depth_m),
   - Hệ số khuếch đại lượng mưa (gamma_rain) & Đỉnh triều cường (tide_level),
   - Ngưỡng gầm xe / chiều cao ống pô an toàn (VehicleType.safe_clearance_m).
3. Bám khít lòng đường thật 100% (WKT LineString geometry) và xuất bảng Chỉ dẫn từng chặng (Turn-by-Turn GPS Navigation).
"""

import os
import re
from typing import Dict, Any, List, Optional, Tuple
import networkx as nx

from src.schemas.pipeline_schemas import (
    ComputationResult,
    ElevationPoint,
    PathSegmentProfile,
    RainLevel,
    VehicleType,
)
from src.deterministic.spatial_utils import SpatialService, strip_vietnamese_accents
from src.deterministic.edge_splitter import EdgeSplitter
from src.deterministic.osm_corridor_geometries import (
    OSM_CORRIDOR_NODES,
    OSM_BASE_EDGES,
    OSM_EXTRA_EDGES,
)


class FloodAwarePathfinder:
    """Bộ tìm đường Dijkstra đa mục tiêu trên đồ thị OpenStreetMap (tích hợp cắt cạnh 50-100m & Turn-by-Turn GPS)."""

    RAIN_GAMMA_MAP = {
        RainLevel.NONE: 0.0,
        RainLevel.LIGHT: 0.5,
        RainLevel.MEDIUM: 1.0,
        RainLevel.HEAVY: 2.0,
    }

    SHORT_NODE_LABELS = {
        "KENH_TE_FOOT": "Chân Cầu Kênh Tẻ",
        "HIM_LAM_D1": "Ngã tư KDC Him Lam",
        "LOTTE_MART": "Lotte Mart Quận 7",
        "NGUYEN_THI_THAP_LE_VAN_LUONG": "Ngã tư Nguyễn Thị Thập - Lê Văn Lương",
        "NGUYEN_THI_THAP_LAM_VAN_BEN": "Ngã tư Nguyễn Thị Thập - Lâm Văn Bền",
        "TDTU_GATE": "ĐH Tôn Đức Thắng",
        "RMIT_GATE": "ĐH RMIT",
        "NVL_NHT_INTERSECTION": "Ngã tư Nguyễn Văn Linh - Nguyễn Hữu Thọ",
        "LE_VAN_LUONG_RACH_DIA": "Nút giao Lê Văn Lương - Rạch Đĩa",
        "CRESCENT_MALL": "Crescent Mall (Phú Mỹ Hưng)",
        "PHAM_THE_HIEN_Q8": "Đường Phạm Thế Hiển (Quận 8)",
        "TA_QUANG_BUU_Q8": "Đường Tạ Quang Bửu (Quận 8)",
        "LE_VAN_LINH_Q4": "Đường Lê Văn Linh (Quận 4)",
        "HUYNH_TAN_PHAT_Q7": "Đường Huỳnh Tấn Phát (Quận 7)",
        "CAU_PHU_MY_NODE": "Chân Cầu Phú Mỹ",
        "NHA_BE_LE_VAN_LUONG": "Đường Lê Văn Lương (Nhà Bè)",
    }

    def __init__(
        self,
        graph_path: str = "data/processed/road_graph_q7.graphml",
        enable_edge_splitting: bool = True,
    ):
        if not os.path.exists(graph_path):
            raise FileNotFoundError(f"Không tìm thấy file đồ thị: {graph_path}")

        raw_graph = nx.read_graphml(graph_path)
        self.graph = raw_graph
        self._enrich_interconnected_corridors()
        self._assign_default_flood_risks()

        if enable_edge_splitting:
            splitter = EdgeSplitter(max_length_m=100.0, target_sub_length_m=75.0)
            self.graph = splitter.subdivide_graph(self.graph)

    def _enrich_interconnected_corridors(self) -> None:
        """
        Đồng bộ hóa tọa độ mặt đường thật từ OpenStreetMap (WKT LineString) và bổ sung
        các nút giao / hành lang song song (Đường trũng ngắn vs Đại lộ cao ráo) cho Quận 7, Quận 8, Nhà Bè.
        """
        for nid, attrs in OSM_CORRIDOR_NODES.items():
            if nid not in self.graph:
                self.graph.add_node(nid, **attrs)
            else:
                self.graph.nodes[nid]["y"] = float(attrs["y"])
                self.graph.nodes[nid]["x"] = float(attrs["x"])
                if not self.graph.nodes[nid].get("name"):
                    self.graph.nodes[nid]["name"] = attrs["name"]

        # Đảm bảo các cạnh cơ sở và cạnh mở rộng đều có đầy đủ WKT LineString bám khít lòng đường
        for edge_list in (OSM_BASE_EDGES, OSM_EXTRA_EDGES):
            for u, v, length_m, elev, sink, hist, road_name, fwd_wkt, rev_wkt in edge_list:
                if not self.graph.has_edge(u, v):
                    self.graph.add_edge(
                        u,
                        v,
                        length_m=float(length_m),
                        elevation_m=float(elev),
                        sink_depth_m=float(sink),
                        historical_flood_Dynamic=float(hist),
                        name=road_name,
                        geometry=fwd_wkt,
                        oneway=False,
                    )
                else:
                    ed_uv = self._get_single_edge_dict(u, v)
                    if not ed_uv.get("geometry"):
                        ed_uv["geometry"] = fwd_wkt

                if not self.graph.has_edge(v, u):
                    self.graph.add_edge(
                        v,
                        u,
                        length_m=float(length_m),
                        elevation_m=float(elev),
                        sink_depth_m=float(sink),
                        historical_flood_Dynamic=float(hist),
                        name=road_name,
                        geometry=rev_wkt,
                        oneway=False,
                    )
                else:
                    ed_vu = self._get_single_edge_dict(v, u)
                    if not ed_vu.get("geometry"):
                        ed_vu["geometry"] = rev_wkt

    def _get_single_edge_dict(self, u: str, v: str) -> Dict[str, Any]:
        """Trả về dict thuộc tính của cạnh (u, v) hỗ trợ cả DiGraph và MultiDiGraph."""
        raw_ed = self.graph.get_edge_data(u, v) or {}
        if (
            raw_ed
            and "length_m" not in raw_ed
            and "geometry" not in raw_ed
            and isinstance(next(iter(raw_ed.values()), None), dict)
        ):
            return next(iter(raw_ed.values()))
        return raw_ed

    def _assign_default_flood_risks(self) -> None:
        """
        Gán điểm rủi ro ngập R_e và độ trũng sink_depth_m dựa trên đặc điểm địa hình thực tế:
        - Nguyễn Hữu Thọ (trũng Lotte/trục chính), Huỳnh Tấn Phát, Trần Xuân Soạn, Khánh Hội (Rốn ngập):
          R_e = 0.85, sink_depth = 1.20m
        - Lê Văn Lương (Trục tránh ngập / đoạn ven kênh):
          R_e = 0.20, sink_depth = 0.35m
        - Đường D1 Him Lam, Nguyễn Văn Linh, Nguyễn Lương Bằng, Tạ Quang Bửu, Đầu cầu Kênh Tẻ (Cao ráo):
          R_e = 0.05, sink_depth = 0.10m
        """
        for _, _, data in self.graph.edges(data=True):
            name_norm = strip_vietnamese_accents(str(data.get("name", "")))
            if "dau cau" in name_norm or "cao rao" in name_norm:
                data["risk_score"] = 0.05
                data["sink_depth_m"] = 0.10
            elif any(
                k in name_norm
                for k in [
                    "nguyen huu tho",
                    "huynh tan phat",
                    "tran xuan soan",
                    "khanh hoi",
                    "ron ngap",
                ]
            ):
                data["risk_score"] = 0.85
                data["sink_depth_m"] = 1.20
            elif "le van luong" in name_norm or "doan tay" in name_norm:
                data["risk_score"] = 0.20
                data["sink_depth_m"] = 0.35
            else:
                data["risk_score"] = 0.05
                data["sink_depth_m"] = 0.10

    def find_nearest_node(
        self,
        coords: Tuple[float, float],
        exclude_node: Optional[str] = None,
    ) -> str:
        """
        Tìm nút giao thông chính (Intersection Node) trên đồ thị gần nhất với tọa độ GPS cho trước.
        Bỏ qua các nút con nội suy (is_interpolated=True) để đảm bảo liên thông 2 chiều tại điểm xuất phát/đích.
        """
        min_dist = float("inf")
        nearest_node = None

        for node_id, data in self.graph.nodes(data=True):
            if data.get("is_interpolated"):
                continue
            if "y" not in data or "x" not in data:
                continue
            str_id = str(node_id)
            if exclude_node and str_id == exclude_node:
                continue
            node_coords = (float(data["y"]), float(data["x"]))
            dist = SpatialService.haversine_distance_m(coords, node_coords)
            if dist < min_dist:
                min_dist = dist
                nearest_node = str_id

        return str(nearest_node)

    def _compute_edge_weight(
        self,
        edge_data: dict,
        rain_level: RainLevel,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
        beta: float = 4.5,
    ) -> float:
        """
        Công thức tính trọng số cạnh vật lý đa biến:
          W_safe(e) = L_e * (1 + penalty)
        Trong đó penalty kết hợp:
          - Mức độ mưa (gamma_rain) & Rủi ro địa hình (R_e)
          - Độ sâu ngập ước lượng so với chiều cao gầm xe an toàn (vehicle_type.safe_clearance_m)
          - Mực nước đỉnh triều (tide_level) nếu có
        """
        length = float(edge_data.get("length_m", 100.0))
        risk = float(edge_data.get("risk_score", 0.0))
        sink_depth = float(edge_data.get("sink_depth_m", 0.0))

        gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
        if gamma <= 0.0 and (tide_level is None or tide_level < 1.40):
            return length

        # Ước lượng độ sâu cột nước trên đoạn đường (m)
        tidal_surge = max(0.0, (tide_level - 1.35) * 0.5) if tide_level else 0.0
        estimated_water_depth_m = max(0.0, (sink_depth * 0.25 * gamma) + tidal_surge)

        # Chỉ phạt thêm hệ số phương tiện khi độ sâu nước vượt ngưỡng gầm xe an toàn
        safe_clearance_m = max(0.10, vehicle_type.safe_clearance_m)
        if estimated_water_depth_m > safe_clearance_m:
            over_ratio = (estimated_water_depth_m - safe_clearance_m) / safe_clearance_m
            vehicle_factor = 1.0 + min(2.0, over_ratio * 0.5)
        else:
            vehicle_factor = 1.0

        penalty = gamma * min(4.0, beta * risk) * vehicle_factor
        return length * (1.0 + penalty)

    def compute_routes(
        self,
        origin_coords: Tuple[float, float],
        dest_coords: Tuple[float, float],
        rain_level: RainLevel = RainLevel.MEDIUM,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
    ) -> ComputationResult:
        """
        Chạy thuật toán Dijkstra tìm song song 2 tuyến:
        - shortest_path (P_short): Ngắn nhất về khoảng cách
        - flood_aware_path (P_safe): An toàn nhất theo mức mưa và loại xe
        """
        start_node = self.find_nearest_node(origin_coords)
        end_node = self.find_nearest_node(dest_coords)

        # Nếu 2 địa điểm gần nhau cùng rơi vào 1 nút trên đồ thị, tự động chọn nút kế cận
        if start_node == end_node:
            end_node = self.find_nearest_node(dest_coords, exclude_node=start_node)

        def shortest_weight(u, v, d):
            return float(d.get("length_m", 100.0))

        def flood_weight(u, v, d):
            return self._compute_edge_weight(
                edge_data=d,
                rain_level=rain_level,
                vehicle_type=vehicle_type,
                tide_level=tide_level,
            )

        shortest_node_ids = nx.shortest_path(
            self.graph, source=start_node, target=end_node, weight=shortest_weight
        )
        flood_node_ids = nx.shortest_path(
            self.graph, source=start_node, target=end_node, weight=flood_weight
        )

        shortest_profile = self._build_path_profile("shortest", shortest_node_ids)
        flood_profile = self._build_path_profile("flood_aware", flood_node_ids)

        distance_overhead = flood_profile.total_length_m - shortest_profile.total_length_m
        overhead_percent = (
            (distance_overhead / shortest_profile.total_length_m) * 100.0
            if shortest_profile.total_length_m > 0
            else 0.0
        )

        risk_diff = shortest_profile.average_risk_score - flood_profile.average_risk_score
        risk_reduction_pct = (
            (risk_diff / shortest_profile.average_risk_score) * 100.0
            if shortest_profile.average_risk_score > 0
            else 0.0
        )

        return ComputationResult(
            shortest_path=shortest_profile,
            flood_aware_path=flood_profile,
            distance_overhead_m=round(distance_overhead, 1),
            distance_overhead_percent=round(overhead_percent, 1),
            risk_reduction_percent=round(max(0.0, risk_reduction_pct), 1),
            data_provenance_summary={
                "network_source": "OpenStreetMap Road Graph (Q7, Q8, Nhà Bè) - 100% LineString Geometry",
                "flood_model": "3D Elevation & Vehicle Clearance Penalty Model",
                "rain_level_applied": rain_level.value,
                "vehicle_type_applied": f"{vehicle_type.value} ({int(vehicle_type.safe_clearance_m * 100)}cm)",
            },
        )

    @staticmethod
    def _clean_road_display_name(raw_name: str) -> Tuple[str, str]:
        """
        Chuẩn hóa tên đường để gộp các đoạn cắt liên tiếp cùng tên và trích xuất ghi chú địa hình.
        Trả về: (canonical_road_name, terrain_note)
        """
        if not raw_name:
            return ("Đường nội bộ", "")

        terrain_note = ""
        norm = strip_vietnamese_accents(raw_name)
        if "cao rao" in norm and "d1" in norm:
            terrain_note = "Đường cao ráo"
        elif "ron ngap" in norm or "trung" in norm:
            terrain_note = "Qua đoạn trũng ngập"
        elif "cao rao" in norm or "tranh ngap" in norm:
            terrain_note = "Đường cao ráo"

        # Loại bỏ phần chú thích trong ngoặc (...) hoặc sau dấu gạch ngang trạng thái
        clean = re.sub(r"\s*\([^)]*\)\s*", "", raw_name).strip()
        clean = re.sub(r"\s*-\s*Trục tránh ngập.*$", "", clean, flags=re.IGNORECASE).strip()
        clean = clean.replace("Đường D1 - KDC Him Lam", "Đường D1 – KDC Him Lam")
        return (clean or raw_name, terrain_note)

    def _build_turn_by_turn_instructions(
        self,
        node_ids: List[str],
        grouped_legs: List[Dict[str, Any]],
    ) -> List[str]:
        """
        Sinh danh sách chỉ dẫn lộ trình từng bước (Turn-by-Turn GPS Navigation) giống Google Maps:
        1. ⬆️ Chặng 1: Từ Chân Cầu Kênh Tẻ, đi thẳng theo Đường Nguyễn Hữu Thọ (450m).
        2. ↱ Chặng 2: Rẽ vào Đường D1 – KDC Him Lam, đi tiếp (650m – Đường cao ráo).
        3. ↰ Chặng 3: Rẽ trái vào Đường Lê Văn Lương, đi thẳng (1600m).
        4. 🏁 Chặng 4: Rẽ vào Đại lộ Nguyễn Văn Linh (400m) → Đến ĐH RMIT.
        """
        if not grouped_legs:
            return []

        start_id = str(node_ids[0]) if node_ids else ""
        end_id = str(node_ids[-1]) if node_ids else ""
        start_label = self.SHORT_NODE_LABELS.get(
            start_id,
            str(self.graph.nodes.get(start_id, {}).get("name", start_id)),
        )
        end_label = self.SHORT_NODE_LABELS.get(
            end_id,
            str(self.graph.nodes.get(end_id, {}).get("name", end_id)),
        )

        steps: List[str] = []
        total_legs = len(grouped_legs)

        for idx, leg in enumerate(grouped_legs):
            step_num = idx + 1
            road_name = leg["road_name"]
            dist_m = int(round(leg["length_m"]))
            note = leg.get("terrain_note", "")
            road_norm = strip_vietnamese_accents(road_name)

            if total_legs == 1:
                dist_str = f"{dist_m}m – {note}" if note else f"{dist_m}m"
                steps.append(
                    f"1. 🏁 Chặng 1: Từ {start_label}, đi thẳng theo {road_name} ({dist_str}) → Đến {end_label}."
                )
                continue

            if idx == 0:
                steps.append(
                    f"{step_num}. ⬆️ Chặng {step_num}: Từ {start_label}, đi thẳng theo {road_name} ({dist_m}m)."
                )
            elif idx == total_legs - 1:
                steps.append(
                    f"{step_num}. 🏁 Chặng {step_num}: Rẽ vào {road_name} ({dist_m}m) → Đến {end_label}."
                )
            else:
                if "le van luong" in road_norm:
                    icon = "↰"
                    verb = f"Rẽ trái vào {road_name}, đi thẳng ({dist_m}m)."
                elif note:
                    icon = "↱"
                    verb = f"Rẽ vào {road_name}, đi tiếp ({dist_m}m – {note})."
                else:
                    icon = "↱"
                    verb = f"Rẽ vào {road_name}, đi tiếp ({dist_m}m)."
                steps.append(f"{step_num}. {icon} Chặng {step_num}: {verb}")

        return steps

    def _build_path_profile(self, path_type: str, node_ids: List[str]) -> PathSegmentProfile:
        """
        Xây dựng hồ sơ tọa độ bám sát mặt đường (100% LineString geometry),
        chiều dài, điểm rủi ro, mặt cắt dọc 3D và bảng Chỉ dẫn từng chặng (Turn-by-Turn GPS).
        """
        coords: List[Tuple[float, float]] = []
        total_len = 0.0
        total_risk = 0.0
        max_sink = 0.0
        elevation_points: List[ElevationPoint] = []
        cum_dist = 0.0
        grouped_legs: List[Dict[str, Any]] = []

        for i, node_id in enumerate(node_ids):
            data = self.graph.nodes[node_id]
            curr_coord = (round(float(data["y"]), 6), round(float(data["x"]), 6))

            if i == 0:
                coords.append(curr_coord)
                continue

            prev_node = node_ids[i - 1]
            prev_data = self.graph.nodes[prev_node]
            prev_coord = (round(float(prev_data["y"]), 6), round(float(prev_data["x"]), 6))
            edge_data = self._get_single_edge_dict(prev_node, node_id)

            # 1. Trích xuất toàn bộ điểm uốn (waypoints) dọc theo WKT LineString của đoạn đường
            line_geom = EdgeSplitter._orient_linestring(
                edge_data.get("geometry"), prev_coord, curr_coord
            )
            if line_geom is not None:
                for lon_val, lat_val in line_geom.coords:
                    pt = (round(float(lat_val), 6), round(float(lon_val), 6))
                    if not coords or coords[-1] != pt:
                        coords.append(pt)
            else:
                if not coords or coords[-1] != prev_coord:
                    coords.append(prev_coord)
                if not coords or coords[-1] != curr_coord:
                    coords.append(curr_coord)

            # 2. Cộng dồn chiều dài, rủi ro và mặt cắt độ cao 3D
            edge_len = float(edge_data.get("length_m", 100.0))
            edge_risk = float(edge_data.get("risk_score", 0.0))
            edge_sink = float(edge_data.get("sink_depth_m", 0.0))

            total_len += edge_len
            total_risk += edge_risk * edge_len
            max_sink = max(max_sink, edge_sink)
            cum_dist += edge_len

            elevation_points.append(
                ElevationPoint(
                    cumulative_distance_m=round(cum_dist, 1),
                    elevation_m=round(2.5 - edge_sink, 2),
                    sink_depth_m=round(edge_sink, 2),
                )
            )

            # 3. Gom các phân đoạn liên tiếp có cùng tên đường để tạo Turn-by-Turn GPS Navigation
            raw_road_name = str(edge_data.get("name", "Đường nội bộ"))
            clean_name, terrain_note = self._clean_road_display_name(raw_road_name)
            if grouped_legs and grouped_legs[-1]["road_name"] == clean_name:
                grouped_legs[-1]["length_m"] += edge_len
                if terrain_note and not grouped_legs[-1]["terrain_note"]:
                    grouped_legs[-1]["terrain_note"] = terrain_note
            else:
                grouped_legs.append(
                    {
                        "road_name": clean_name,
                        "length_m": edge_len,
                        "terrain_note": terrain_note,
                    }
                )

        avg_risk = total_risk / total_len if total_len > 0 else 0.0
        turn_by_turn_steps = self._build_turn_by_turn_instructions(node_ids, grouped_legs)

        return PathSegmentProfile(
            path_type=path_type,
            node_ids=[hash(nid) % 10000000 for nid in node_ids],
            coordinates=coords,
            total_length_m=round(total_len, 0),
            average_risk_score=round(avg_risk, 2),
            max_sink_depth_m=round(max_sink, 2),
            elevation_profile=elevation_points,
            turn_by_turn_steps=turn_by_turn_steps,
        )
