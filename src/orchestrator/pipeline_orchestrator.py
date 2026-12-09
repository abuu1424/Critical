"""
src/orchestrator/pipeline_orchestrator.py
Bộ điều phối trung tâm kết nối khép kín 7 bước của Pipeline:
1. REQUEST -> 2. UNDERSTAND -> 3. ROUTE -> 4. COMPUTE -> 5. REASON -> 6. VERIFY -> 7. RESPOND/ACT.
Tích hợp trực tiếp vòng lặp phản hồi cộng đồng vào bảng `user_feedback` SQLite và cập nhật EWMA trên đồ thị.
Phụ trách bởi: Phan Gia Huy (Team Leader & Backend/Pipeline).
"""

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional
import folium
import networkx as nx

from src.schemas.pipeline_schemas import (
    ComputationResult,
    ExtractedIntent,
    FinalSystemResponse,
    RainLevel,
    RouteBranch,
    RoutingDecision,
    UserRequest,
    VehicleType,
    VerificationResult,
)
from src.ai.intent_extractor import IntentExtractor
from src.ai.response_generator import ResponseGenerator
from src.database.open_meteo_rain import OpenMeteoRainService
from src.database.db_manager import DatabaseManager, DEFAULT_DB_PATH
from src.deterministic.rain_mapping import explicit_rain_level
from src.deterministic.router import DeterministicRouter
from src.deterministic.spatial_utils import SpatialService
from src.deterministic.pathfinder import FloodAwarePathfinder


@dataclass
class PipelineExecutionTrace:
    """Lưu vết đầy đủ 7 bước của Pipeline để hiển thị trực quan trên CLI hoặc Web UI."""

    request: UserRequest
    intent: ExtractedIntent
    decision: RoutingDecision
    computation: Optional[ComputationResult]
    verification: Optional[VerificationResult]
    final_response: FinalSystemResponse
    map_html_path: Optional[str] = None
    rain_context: Dict[str, Any] = field(default_factory=dict)


class FloodPipelineOrchestrator:
    """
    Bộ điều phối Pipeline 7 bước tuân thủ nghiêm ngặt kiến trúc Agent.md.
    """

    def __init__(
        self,
        graph_path: str = "data/processed/road_graph_q7.graphml",
        db_path: str = DEFAULT_DB_PATH,
        enable_edge_splitting: bool = True,
    ):
        self.intent_extractor = IntentExtractor()
        self.router = DeterministicRouter()
        self.db_manager = DatabaseManager(db_path=db_path)
        self.pathfinder = FloodAwarePathfinder(
            graph_path=graph_path,
            enable_edge_splitting=enable_edge_splitting,
        )
        self.response_generator = ResponseGenerator()
        self.rain_service = OpenMeteoRainService()

    def record_community_feedback(
        self,
        edge_or_road_name: str,
        reported_status: str,
        water_depth_cm: Optional[float] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        location_source: Optional[str] = None,
        reporter_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Ghi nhận phản hồi cộng đồng trực tiếp vào bảng `user_feedback` SQLite.
        Đồ thị trong bộ nhớ (EWMA) CHỈ được cập nhật khi đạt đồng thuận (>= 3 người khác nhau
        trùng khớp trong 60 phút), để 1 người spam hoặc báo nhầm không thể làm đổi lộ trình.
        """
        segment_id = None
        if latitude is not None and longitude is not None:
            segment_id = self.db_manager.find_nearest_report_segment(
                latitude, longitude, edge_or_road_name
            )
        db_result = self.db_manager.insert_user_feedback(
            edge_sub_id=segment_id or edge_or_road_name,
            reported_status=reported_status,
            water_depth_cm=water_depth_cm,
            alpha_ewma=0.35,
            routing_eligible=segment_id is not None,
            location_name=edge_or_road_name,
            latitude=latitude if segment_id else None,
            longitude=longitude if segment_id else None,
            location_source=location_source if segment_id else None,
            reporter_id=reporter_id,
        )
        in_memory_updated = 0
        if segment_id and db_result.get("consensus_reached") and not db_result.get("duplicate_reporter"):
            if hasattr(self.pathfinder, "apply_community_feedback_at_point"):
                in_memory_updated = self.pathfinder.apply_community_feedback_at_point(
                    road_name=edge_or_road_name, latitude=latitude, longitude=longitude,
                    reported_status=reported_status, water_depth_cm=water_depth_cm,
                )
            else:
                in_memory_updated = self.pathfinder.apply_community_feedback_to_graph(
                    location_or_road_name=segment_id, reported_status=reported_status,
                    water_depth_cm=water_depth_cm,
                )
        db_result["in_memory_edges_updated"] = in_memory_updated
        return db_result

    def run(
        self,
        raw_query: str,
        override_rain_level: Optional[RainLevel] = None,
        override_vehicle_type: Optional[VehicleType] = None,
        override_tide_level: Optional[float] = None,
        force_fallback: bool = False,
        out_map_path: Optional[str] = "data/processed/route_comparison.html",
        model_choice: str = "auto",
        known_intent: Optional[ExtractedIntent] = None,
        groq_api_key: Optional[str] = None,
    ) -> PipelineExecutionTrace:
        """
        Thực thi toàn bộ 7 bước Pipeline từ câu hỏi tiếng Việt của người dùng.
        Hỗ trợ Multi-Model AI (Gemini Flash Lite, Groq Llama 3.3, Auto-Cascade).
        Khi known_intent được cung cấp (từ Form Sidebar), Bước 2 bỏ qua gọi LLM để tối ưu quota và tốc độ.
        """
        timings = {}
        offline_mode = force_fallback or (model_choice or "").lower() in ("offline", "static", "fallback")
        rain_context: Dict[str, Any] = {"source": "default", "label": "Mức mưa mặc định của mô hình; chưa có dữ liệu mưa hiện tại"}

        # [BƯỚC 1: REQUEST]
        t0 = time.perf_counter()
        user_req = UserRequest(raw_query=raw_query.strip())
        timings["1_request_ms"] = round((time.perf_counter() - t0) * 1000, 2)

        # [BƯỚC 2: UNDERSTAND]
        if known_intent is not None:
            intent = known_intent
            if override_rain_level is not None:
                intent.rain_level = override_rain_level
            if override_vehicle_type is not None:
                intent.vehicle_type = override_vehicle_type
            if override_tide_level is not None:
                intent.tide_level = override_tide_level
            timings["2_understand_ms"] = 0.0
        else:
            t1 = time.perf_counter()
            intent = self.intent_extractor.extract(
                user_req.raw_query,
                force_fallback=offline_mode,
                model_choice=model_choice,
                groq_api_key=groq_api_key,
            )
            if override_rain_level is not None:
                intent.rain_level = override_rain_level
            if override_vehicle_type is not None:
                intent.vehicle_type = override_vehicle_type
            if override_tide_level is not None:
                intent.tide_level = override_tide_level
            timings["2_understand_ms"] = round((time.perf_counter() - t1) * 1000, 2)

        # Nếu có giờ khởi hành (departure_time) mà chưa có tide_level, tự động tra cứu O(log N) từ SQLite
        if intent.tide_level is None and intent.departure_time and hasattr(self, "db_manager"):
            try:
                tide_row = self.db_manager.get_tide_by_departure_time_ologn(intent.departure_time)
                if tide_row and tide_row.get("muc_nuoc_hon_dau") is not None:
                    intent.tide_level = float(tide_row["muc_nuoc_hon_dau"])
            except Exception:
                pass

        # [BƯỚC 3: ROUTE & GEOCODING]
        t2 = time.perf_counter()
        origin_coords = SpatialService.geocode(intent.origin)
        dest_coords = SpatialService.geocode(intent.destination)
        # Weather is an external input to the deterministic router, never a route decision by the LLM.
        spoken_rain = explicit_rain_level(user_req.raw_query) if known_intent is None else None
        if spoken_rain is not None:
            intent.rain_level = spoken_rain
            rain_context = {"source": "user", "label": "Mức mưa do người dùng mô tả"}
        elif override_rain_level is not None:
            intent.rain_level = override_rain_level
            rain_context = {"source": "user", "label": "Mức mưa do người dùng chọn"}
        elif (
            not offline_mode and os.getenv("RAIN_LIVE_ENABLED", "1") == "1"
            and origin_coords is not None and dest_coords is not None
            and intent.is_valid_traffic_query and not intent.is_community_report
            and not intent.asks_absolute_guarantee
        ):
            try:
                midpoint = ((origin_coords[0] + dest_coords[0]) / 2,
                            (origin_coords[1] + dest_coords[1]) / 2)
                service = getattr(self, "rain_service", None)
                if service is None:
                    service = OpenMeteoRainService()
                    self.rain_service = service
                snapshot = service.fetch(*midpoint, departure_time=intent.departure_time)
                intent.rain_level = snapshot.rain_level
                rain_context = snapshot.model_dump(mode="json")
                if snapshot.mm_per_hour <= 0.0 or snapshot.rain_level == RainLevel.NONE:
                    rain_context["label"] = "Ước tính/dự báo mưa Open-Meteo: không ghi nhận mưa tại điểm mẫu, không phải đo tại mặt đường"
                else:
                    rain_context["label"] = "Ước tính/dự báo mưa Open-Meteo, không phải đo tại mặt đường"
            except Exception:
                # Never present a failed feed as live data or let it stop routing.
                rain_context = {"source": "default", "label": "Không lấy được mưa Open-Meteo; dùng mức mưa mặc định của mô hình"}
                intent.rain_level = RainLevel.MEDIUM
        elif offline_mode:
            rain_context = {"source": "default", "label": "Chế độ offline: mức mưa mặc định của mô hình"}
            if override_rain_level is None and spoken_rain is None:
                intent.rain_level = RainLevel.MEDIUM
        decision = self.router.route(
            intent=intent,
            geocoded_origin=origin_coords,
            geocoded_dest=dest_coords,
        )

        # Nếu rẽ vào nhánh REPORT -> Tự động ghi vào bảng user_feedback SQLite
        if decision.branch == RouteBranch.REPORT and decision.report_data and hasattr(self, "db_manager"):
            loc_name = str(decision.report_data.get("location_name", intent.report_location or "UNKNOWN"))
            default_status = intent.report_flood_status.value if intent.report_flood_status else "shallow"
            rep_status = str(decision.report_data.get("flood_status", default_status))
            rep_depth = decision.report_data.get("water_depth_cm", intent.report_depth_cm)
            decision.report_data["depth_source"] = intent.report_depth_source
            decision.report_data["save_status"] = "failed"
            try:
                fb_info = self.record_community_feedback(
                    edge_or_road_name=loc_name,
                    reported_status=rep_status,
                    water_depth_cm=rep_depth,
                )
                decision.report_data["feedback_id"] = fb_info.get("feedback_id")
                decision.report_data["consensus_reached"] = fb_info.get("consensus_reached", False)
                if fb_info.get("feedback_id") is not None:
                    decision.report_data["save_status"] = "saved"
            except Exception:
                pass

        timings["3_route_ms"] = round((time.perf_counter() - t2) * 1000, 2)

        computation: Optional[ComputationResult] = None
        verification: Optional[VerificationResult] = None
        saved_map: Optional[str] = None

        # [BƯỚC 4 & 5: COMPUTE & REASON] (Chỉ chạy khi nhánh là COMPUTE hoặc WARN)
        if (
            decision.branch in (RouteBranch.COMPUTE, RouteBranch.WARN)
            and decision.resolved_origin_coords is not None
            and decision.resolved_dest_coords is not None
        ):
            t3 = time.perf_counter()
            try:
                computation = self.pathfinder.compute_routes(
                    origin_coords=decision.resolved_origin_coords,
                    dest_coords=decision.resolved_dest_coords,
                    rain_level=intent.rain_level,
                    vehicle_type=intent.vehicle_type,
                    tide_level=intent.tide_level,
                )
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                decision.branch = RouteBranch.WARN
                decision.reason_code = "NO_ROUTE_FOUND"
                decision.warning_messages.append("Không tìm được tuyến nối hai địa điểm trên dữ liệu đường hiện có.")
                verification = VerificationResult(
                    is_valid=False, passed_checks=[], failed_checks=["NO_ROUTE_FOUND"],
                )
            if computation is not None:
                computation.data_provenance_summary["rain"] = rain_context
            timings["4_5_compute_reason_ms"] = round((time.perf_counter() - t3) * 1000, 2)

            # [BƯỚC 6: VERIFY] Kiểm chứng an toàn lộ trình (Deontic Reasoning)
            t4 = time.perf_counter()
            if computation is not None:
                edge_report = computation.data_provenance_summary.get("route_verification", {})
                passed = list(edge_report.get("passed_checks", []))
                failed = list(edge_report.get("failed_checks", []))
                if computation.route_status != "meets_threshold":
                    failed.append("ROUTE_NOT_VERIFIED")
                    if decision.branch == RouteBranch.COMPUTE:
                        decision.branch = RouteBranch.WARN
                        decision.reason_code = "ROUTE_NOT_VERIFIED"
                        decision.warning_messages.append(
                            "Tuyến hiện chỉ để tham khảo vì chưa đạt ngưỡng kiểm chứng của mô hình."
                        )
                else:
                    passed.append("VEHICLE_CLEARANCE_CHECKED")
                passed.append("DETERMINISTIC_WEIGHTS_OK")

                if computation.distance_overhead_percent > 50.0:
                    failed.append("DETOUR_EXCEEDS_50_PERCENT")
                    detour_msg = (
                        f"Tuyến tránh ngập phải đi vòng xa hơn +{computation.distance_overhead_percent:.1f}% "
                        f"(vượt ngưỡng 50%). Bạn cân nhắc giữa thời gian di chuyển và mức độ an toàn."
                    )
                    if detour_msg not in decision.warning_messages:
                        decision.warning_messages.append(detour_msg)
                else:
                    passed.append("DETOUR_WITHIN_50_PERCENT_BOUND")

                verification = VerificationResult(
                    is_valid=(len(failed) == 0),
                    passed_checks=passed,
                    failed_checks=failed,
                )
            timings["6_verify_ms"] = round((time.perf_counter() - t4) * 1000, 2)

            if out_map_path and computation is not None:
                saved_map = self.save_folium_map(
                    computation=computation,
                    origin_name=intent.origin or "Điểm xuất phát",
                    dest_name=intent.destination or "Điểm đến",
                    origin_coords=decision.resolved_origin_coords,
                    dest_coords=decision.resolved_dest_coords,
                    out_path=out_map_path,
                )

        # [BƯỚC 7: RESPOND / ACT]
        t5 = time.perf_counter()
        answer_text = self.response_generator.generate(
            decision=decision,
            computation=computation,
            origin_name=intent.origin,
            dest_name=intent.destination,
            force_fallback=offline_mode,
            model_choice=model_choice,
            groq_api_key=groq_api_key,
            rain_context=rain_context,
        )
        timings["7_respond_ms"] = round((time.perf_counter() - t5) * 1000, 2)

        final_resp = FinalSystemResponse(
            branch=decision.branch,
            natural_language_answer=answer_text,
            computation_data=computation,
            execution_time_ms=timings,
        )

        return PipelineExecutionTrace(
            request=user_req,
            intent=intent,
            decision=decision,
            computation=computation,
            verification=verification,
            final_response=final_resp,
            map_html_path=saved_map,
            rain_context=rain_context,
        )

    @staticmethod
    def save_folium_map(
        computation: ComputationResult,
        origin_name: str,
        dest_name: str,
        origin_coords: tuple,
        dest_coords: tuple,
        out_path: str = "data/processed/route_comparison.html",
    ) -> str:
        """Vẽ và lưu bản đồ Folium 2D so sánh 2 tuyến P_short và P_safe bám khít lòng đường."""
        start_pt = (
            computation.flood_aware_path.coordinates[0]
            if computation.flood_aware_path.coordinates
            else origin_coords
        )
        end_pt = (
            computation.flood_aware_path.coordinates[-1]
            if computation.flood_aware_path.coordinates
            else dest_coords
        )
        center_lat = (start_pt[0] + end_pt[0]) / 2.0
        center_lon = (start_pt[1] + end_pt[1]) / 2.0
        m = folium.Map(
            location=[center_lat, center_lon],
            zoom_start=15,
            tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
            attr="Google Maps",
        )
        folium.PolyLine(
            locations=computation.shortest_path.coordinates,
            color="#c8382e",
            weight=6,
            opacity=0.85,
            dash_array="8, 8",
            tooltip=f"Tuyến ngắn nhất ({computation.shortest_path.total_length_m}m - Rủi ro: {computation.shortest_path.average_risk_score*100:.0f}%)",
        ).add_to(m)
        folium.PolyLine(
            locations=computation.flood_aware_path.coordinates,
            color="#2f8a5b",
            weight=7,
            opacity=0.92,
            tooltip=f"Tuyến tránh ngập ({computation.flood_aware_path.total_length_m}m - Rủi ro: {computation.flood_aware_path.average_risk_score*100:.0f}%)",
        ).add_to(m)
        folium.Marker(
            location=start_pt,
            popup=f"<b>Xuất phát: {origin_name}</b>",
            icon=folium.Icon(color="blue", icon="play"),
        ).add_to(m)
        folium.Marker(
            location=end_pt,
            popup=f"<b>Đích đến: {dest_name}</b>",
            icon=folium.Icon(color="green", icon="flag"),
        ).add_to(m)
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        m.save(out_path)
        return out_path
