"""
src/database/demo_scenarios.py
[Nhiệm vụ Thứ Năm - Tuần 2 - Nguyễn Văn Hải (Data Engineer & CSDL)]:
Chuẩn bị 3 kịch bản demo mẫu đại diện:
  (1) Trời khô ráo (Dry Weather - Chân triều thấp, không mưa)
  (2) Mưa lớn (Heavy Rain - Ngập cục bộ vùng trũng địa hình, triều bình thường)
  (3) Mưa lớn kèm triều cường (Heavy Rain + High Tide - Cộng hưởng đỉnh triều trạm Phú An trên Báo động III)

Mỗi kịch bản được chuẩn hóa đồng bộ với:
- Dữ liệu lịch triều thực tế trạm Phú An trong bảng `tide_schedule` SQLite (`data/raw/tide_forecast_phu_an.csv`).
- Dữ liệu phản hồi cộng đồng mẫu trong bảng `user_feedback` SQLite.
- Đầu vào `ExtractedIntent` cho Pipeline 7 bước (`FloodPipelineOrchestrator`) và Giao diện Web (`app.py`).
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Union

from src.database.db_manager import DatabaseManager, DEFAULT_DB_PATH
from src.database.tide_lookup import TideScheduleManager
from src.schemas.pipeline_schemas import ExtractedIntent, RainLevel, VehicleType


@dataclass(frozen=True)
class DemoScenarioSpec:
    """Đặc tả chuẩn cho một kịch bản demo mẫu đại diện."""

    scenario_id: str
    scenario_number: int
    title: str
    short_button_label: str
    description: str
    origin: str
    destination: str
    rain_level: RainLevel
    vehicle_type: VehicleType
    departure_time: str
    tide_hon_dau_m: float
    tide_egm2008_m: float
    tide_warning_level: str
    sample_vietnamese_query: str
    expected_behavior: str
    sample_feedbacks: List[Dict[str, Any]] = field(default_factory=list)

    def to_extracted_intent(self) -> ExtractedIntent:
        """Chuyển đổi kịch bản demo thành đối tượng ExtractedIntent chuẩn Pydantic v2."""
        return ExtractedIntent(
            origin=self.origin,
            destination=self.destination,
            rain_level=self.rain_level,
            vehicle_type=self.vehicle_type,
            tide_level=self.tide_hon_dau_m,
            departure_time=self.departure_time,
            confidence=1.0,
            extraction_source="demo_scenario",
        )


# =========================================================================
# ĐỊNH NGHĨA 3 KỊCH BẢN DEMO MẪU ĐẠI DIỆN (CHUẨN HÓA THEO KẾ HOẠCH TUẦN 2)
# =========================================================================

SCENARIO_1_DRY_WEATHER = DemoScenarioSpec(
    scenario_id="dry_weather",
    scenario_number=1,
    title="(1) Trời khô ráo",
    short_button_label="☀️ (1) Trời khô ráo",
    description=(
        "Kịch bản cơ sở: Trời nắng khô ráo (gamma_rain = 0.0), khởi hành lúc 09:00 sáng ngày 25/10/2026 "
        "khi triều trạm Phú An ở mức thấp (H = 0.91m, Z_EGM2008 = 0.73m - Bình thường). "
        "Toàn bộ mạng lưới đường Quận 7 khô ráo, không có cạnh nào bị ngập."
    ),
    origin="Lotte Mart Quận 7",
    destination="ĐH Tôn Đức Thắng",
    rain_level=RainLevel.NONE,
    vehicle_type=VehicleType.SCOOTER,
    departure_time="2026-10-25 09:00:00",
    tide_hon_dau_m=0.91,
    tide_egm2008_m=0.73,
    tide_warning_level="Bình thường",
    sample_vietnamese_query=(
        "Trời khô ráo không mưa, mình đi xe tay ga từ Lotte Mart Quận 7 đến ĐH Tôn Đức Thắng "
        "lúc 09:00 thì đi đường nào nhanh nhất?"
    ),
    expected_behavior=(
        "Độ sâu nước ngập trên toàn đồ thị bằng 0cm. Tuyến an toàn P_safe trùng hoàn toàn với "
        "tuyến ngắn nhất vật lý P_short (độ lệch quãng đường 0%), đi thẳng qua trục Nguyễn Hữu Thọ."
    ),
    sample_feedbacks=[
        {
            "edge_sub_id": "Đường Nguyễn Hữu Thọ",
            "reported_status": "dry",
            "water_depth_cm": 0.0,
        },
        {
            "edge_sub_id": "Đường Lê Văn Lương",
            "reported_status": "dry",
            "water_depth_cm": 0.0,
        },
    ],
)

SCENARIO_2_HEAVY_RAIN = DemoScenarioSpec(
    scenario_id="heavy_rain",
    scenario_number=2,
    title="(2) Mưa lớn",
    short_button_label="🌧️ (2) Mưa lớn",
    description=(
        "Kịch bản mưa lớn cục bộ: Trời mưa lớn (gamma_rain = 2.0), khởi hành lúc 14:00 chiều ngày 25/10/2026 "
        "khi thủy triều trạm Phú An ở mức trung bình thấp (H = 1.21m, Z_EGM2008 = 1.03m - Bình thường). "
        "Nước mưa dồn về các rốn trũng địa hình trên đường Nguyễn Hữu Thọ gây ngập vượt ngưỡng xe tay ga (15cm)."
    ),
    origin="Lotte Mart Quận 7",
    destination="ĐH Tôn Đức Thắng",
    rain_level=RainLevel.HEAVY,
    vehicle_type=VehicleType.SCOOTER,
    departure_time="2026-10-25 14:00:00",
    tide_hon_dau_m=1.21,
    tide_egm2008_m=1.03,
    tide_warning_level="Bình thường",
    sample_vietnamese_query=(
        "Trời đang mưa lớn, mình đi xe tay ga từ Lotte Mart Quận 7 đến ĐH Tôn Đức Thắng "
        "thì đi đường nào an toàn không bị ngập chết máy?"
    ),
    expected_behavior=(
        "Tuyến ngắn nhất P_short đi qua rốn trũng Nguyễn Hữu Thọ có rủi ro ngập rất cao (~85%). "
        "Hệ thống kích hoạt tỉa cạnh (Edge Pruning) và trọng số phạt ngập, điều hướng P_safe đi vòng qua "
        "hành lang cao ráo (Lê Văn Lương / KDC Him Lam), giảm mạnh rủi ro ngập cho xe tay ga (gầm 15cm)."
    ),
    sample_feedbacks=[
        {
            "edge_sub_id": "Đường Nguyễn Hữu Thọ",
            "reported_status": "deep",
            "water_depth_cm": 35.0,
        },
        {
            "edge_sub_id": "Đường Lê Văn Lương",
            "reported_status": "dry",
            "water_depth_cm": 0.0,
        },
    ],
)

SCENARIO_3_HEAVY_RAIN_HIGH_TIDE = DemoScenarioSpec(
    scenario_id="heavy_rain_high_tide",
    scenario_number=3,
    title="(3) Mưa lớn kèm triều cường",
    short_button_label="🌊 (3) Mưa lớn + Triều cường",
    description=(
        "Kịch bản tổ hợp cực đoan: Trời mưa lớn (gamma_rain = 2.0) kết hợp đúng đỉnh triều cường lịch sử "
        "tại trạm Phú An lúc 17:00 chiều ngày 28/10/2026 (H = 1.78m, Z_EGM2008 = 1.60m - Trên Báo động III). "
        "Nước sông và kênh rạch dâng cao cộng hưởng với mưa lớn làm ngập sâu các tuyến đường ven kênh và vùng trũng."
    ),
    origin="Lotte Mart Quận 7",
    destination="ĐH Tôn Đức Thắng",
    rain_level=RainLevel.HEAVY,
    vehicle_type=VehicleType.SCOOTER,
    departure_time="2026-10-28 17:00:00",
    tide_hon_dau_m=1.78,
    tide_egm2008_m=1.60,
    tide_warning_level="Trên Báo động III",
    sample_vietnamese_query=(
        "Trời mưa lớn kèm triều cường dâng cao trên Báo động III lúc 17:00, đi xe tay ga từ "
        "Lotte Mart Quận 7 đến ĐH Tôn Đức Thắng thì đi lộ trình nào an toàn nhất?"
    ),
    expected_behavior=(
        "Hệ thống tra cứu O(log N) từ bảng tide_schedule phát hiện mực triều 1.78m (Trên Báo động III), "
        "cộng thêm tidal_surge vào độ sâu ngập từng phân đoạn. Các đoạn trũng và ven kênh bị tỉa bỏ nghiêm ngặt; "
        "Dijkstra kết hợp tinh chỉnh Beta/Gamma chọn hành lang cao ráo nhất và phát cảnh báo triều cường."
    ),
    sample_feedbacks=[
        {
            "edge_sub_id": "Đường Nguyễn Hữu Thọ",
            "reported_status": "deep",
            "water_depth_cm": 50.0,
        },
        {
            "edge_sub_id": "Đường Trần Xuân Soạn",
            "reported_status": "deep",
            "water_depth_cm": 55.0,
        },
        {
            "edge_sub_id": "Đường Huỳnh Tấn Phát",
            "reported_status": "deep",
            "water_depth_cm": 48.0,
        },
    ],
)

REPRESENTATIVE_DEMO_SCENARIOS: List[DemoScenarioSpec] = [
    SCENARIO_1_DRY_WEATHER,
    SCENARIO_2_HEAVY_RAIN,
    SCENARIO_3_HEAVY_RAIN_HIGH_TIDE,
]

DEMO_SCENARIOS_BY_ID: Dict[str, DemoScenarioSpec] = {
    s.scenario_id: s for s in REPRESENTATIVE_DEMO_SCENARIOS
}

DEMO_SCENARIOS_BY_NUMBER: Dict[int, DemoScenarioSpec] = {
    s.scenario_number: s for s in REPRESENTATIVE_DEMO_SCENARIOS
}


class DemoScenarioManager:
    """
    Quản lý và thực thi 3 kịch bản demo mẫu đại diện:
    (1) Trời khô ráo, (2) Mưa lớn, (3) Mưa lớn kèm triều cường.
    """

    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = db_path
        self.db_manager = DatabaseManager(db_path=db_path)

    @staticmethod
    def get_all_scenarios() -> List[DemoScenarioSpec]:
        """Trả về danh sách đủ 3 kịch bản demo mẫu đại diện theo đúng thứ tự (1), (2), (3)."""
        return list(REPRESENTATIVE_DEMO_SCENARIOS)

    @staticmethod
    def get_scenario(identifier: Union[int, str, DemoScenarioSpec]) -> DemoScenarioSpec:
        """Lấy kịch bản theo số thứ tự (1, 2, 3), theo mã chuỗi ('dry_weather', ...) hoặc đối tượng."""
        if isinstance(identifier, DemoScenarioSpec):
            return identifier
        if isinstance(identifier, int):
            if identifier in DEMO_SCENARIOS_BY_NUMBER:
                return DEMO_SCENARIOS_BY_NUMBER[identifier]
            raise ValueError(f"Số thứ tự kịch bản không hợp lệ: {identifier} (chỉ hỗ trợ 1, 2, 3)")
        key = str(identifier).strip().lower()
        if key in DEMO_SCENARIOS_BY_ID:
            return DEMO_SCENARIOS_BY_ID[key]
        for s in REPRESENTATIVE_DEMO_SCENARIOS:
            if key in s.title.lower():
                return s
        raise ValueError(f"Không tìm thấy kịch bản demo: {identifier}")

    def ensure_demo_database_ready(self) -> None:
        """Đảm bảo bảng tide_schedule và user_feedback trong SQLite đã sẵn sàng dữ liệu cho 3 kịch bản."""
        self.db_manager.init_db(drop_existing=False)
        stats = self.db_manager.get_db_stats()
        if stats.get("total_tide_records", 0) == 0:
            tide_mgr = TideScheduleManager()
            tide_mgr.ensure_csv_file_exists()
            tide_mgr.load_csv_to_sqlite(self.db_manager)

    def seed_scenario_feedback(
        self,
        scenario: Union[int, str, DemoScenarioSpec],
        clear_existing: bool = False,
    ) -> int:
        """Nạp dữ liệu phản hồi cộng đồng mẫu của kịch bản vào bảng user_feedback SQLite."""
        spec = self.get_scenario(scenario)
        self.ensure_demo_database_ready()
        if clear_existing:
            self.db_manager.clear_user_feedback()
        return self.db_manager.insert_user_feedback_batch(spec.sample_feedbacks)

    def run_scenario(
        self,
        scenario: Union[int, str, DemoScenarioSpec],
        orchestrator: Any = None,
        seed_feedback: bool = False,
        out_map_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Thực thi một kịch bản demo mẫu qua Pipeline 7 bước (kết hợp tra cứu lịch triều SQLite O(log N)).
        Trả về gói kết quả chi tiết phục vụ hiển thị UI, CLI hoặc kiểm thử tự động.
        """
        spec = self.get_scenario(scenario)
        self.ensure_demo_database_ready()

        if seed_feedback:
            self.seed_scenario_feedback(spec, clear_existing=False)

        # Tra cứu thực tế mực triều từ bảng tide_schedule SQLite theo departure_time của kịch bản
        tide_row = self.db_manager.get_tide_by_departure_time_ologn(spec.departure_time)
        if tide_row:
            actual_tide_hd = float(tide_row["muc_nuoc_hon_dau"])
            actual_tide_egm = float(tide_row["muc_nuoc_egm2008"])
            actual_warning = str(tide_row["canh_bao_muc"])
        else:
            actual_tide_hd = spec.tide_hon_dau_m
            actual_tide_egm = spec.tide_egm2008_m
            actual_warning = spec.tide_warning_level

        if orchestrator is None:
            from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
            orchestrator = FloodPipelineOrchestrator(db_path=self.db_path)

        intent = spec.to_extracted_intent()
        intent.tide_level = actual_tide_hd

        trace = orchestrator.run(
            raw_query=spec.sample_vietnamese_query,
            override_rain_level=spec.rain_level,
            override_vehicle_type=spec.vehicle_type,
            override_tide_level=actual_tide_hd,
            force_fallback=True,
            out_map_path=out_map_path,
            known_intent=intent,
        )

        comp = trace.computation
        sample_edge = {"sink_depth_m": 1.20, "risk_score": 0.85}
        estimated_hotspot_depth_m = orchestrator.pathfinder.estimate_edge_water_depth_m(
            edge_data=sample_edge,
            rain_level=spec.rain_level,
            tide_level=actual_tide_hd,
        )

        return {
            "scenario_id": spec.scenario_id,
            "scenario_number": spec.scenario_number,
            "title": spec.title,
            "origin": spec.origin,
            "destination": spec.destination,
            "rain_level": spec.rain_level.value,
            "vehicle_type": spec.vehicle_type.value,
            "departure_time": spec.departure_time,
            "tide_hon_dau_m": actual_tide_hd,
            "tide_egm2008_m": actual_tide_egm,
            "tide_warning_level": actual_warning,
            "estimated_hotspot_depth_cm": round(estimated_hotspot_depth_m * 100.0, 1),
            "branch": trace.decision.branch.value,
            "shortest_length_m": comp.shortest_path.total_length_m if comp else 0.0,
            "shortest_risk_score": comp.shortest_path.average_risk_score if comp else 0.0,
            "safe_length_m": comp.flood_aware_path.total_length_m if comp else 0.0,
            "safe_risk_score": comp.flood_aware_path.average_risk_score if comp else 0.0,
            "distance_overhead_percent": comp.distance_overhead_percent if comp else 0.0,
            "risk_reduction_percent": comp.risk_reduction_percent if comp else 0.0,
            "trace": trace,
        }

    def run_all_three_scenarios(
        self,
        orchestrator: Any = None,
        seed_feedback: bool = True,
    ) -> List[Dict[str, Any]]:
        """Thực thi tuần tự cả 3 kịch bản demo đại diện: (1) Khô ráo, (2) Mưa lớn, (3) Mưa lớn + Triều cường."""
        self.ensure_demo_database_ready()
        if seed_feedback:
            self.db_manager.clear_user_feedback()

        if orchestrator is None:
            from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
            orchestrator = FloodPipelineOrchestrator(db_path=self.db_path)

        results = []
        for spec in REPRESENTATIVE_DEMO_SCENARIOS:
            res = self.run_scenario(
                scenario=spec,
                orchestrator=orchestrator,
                seed_feedback=seed_feedback,
                out_map_path=None,
            )
            results.append(res)
        return results


def main() -> None:
    """Chạy trình diễn trực tiếp 3 kịch bản demo mẫu đại diện trên CLI."""
    import os
    import shutil
    import tempfile

    print("=" * 84)
    print("🌊 FLOOD-AWARE ROUTE ASSISTANT — BỘ 3 KỊCH BẢN DEMO MẪU ĐẠI DIỆN (NGUYỄN VĂN HẢI)")
    print("=" * 84)

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_db = os.path.join(tmp_dir, "demo_flood_route.db")
        if os.path.exists(DEFAULT_DB_PATH):
            shutil.copy2(DEFAULT_DB_PATH, tmp_db)

        mgr = DemoScenarioManager(db_path=tmp_db)
        results = mgr.run_all_three_scenarios(seed_feedback=True)

        for r in results:
            print(f"\n📌 KỊCH BẢN {r['title'].upper()}")
            print(f"   • Hành trình:        {r['origin']} ➔ {r['destination']} ({r['vehicle_type']})")
            print(f"   • Thời điểm & Mưa:   {r['departure_time']} | Mức mưa: {r['rain_level'].upper()}")
            print(
                f"   • Thủy triều Phú An: H_HònDấu = {r['tide_hon_dau_m']:.2f}m | "
                f"Z_EGM2008 = {r['tide_egm2008_m']:.2f}m ({r['tide_warning_level']})"
            )
            print(f"   • Cột nước rốn ngập: ~{r['estimated_hotspot_depth_cm']:.1f} cm")
            print(
                f"   • Tuyến P_short:     {r['shortest_length_m']:.0f}m (Rủi ro: {r['shortest_risk_score']*100:.1f}%)"
            )
            print(
                f"   • Tuyến P_safe:      {r['safe_length_m']:.0f}m (Rủi ro: {r['safe_risk_score']*100:.1f}%) "
                f"| Đi vòng: +{r['distance_overhead_percent']:.1f}% | Giảm rủi ro: {r['risk_reduction_percent']:.1f}%"
            )

        fb_summary = mgr.db_manager.get_user_feedback_summary()
        print("\n" + "-" * 84)
        print(
            f"📊 Thống kê bảng user_feedback SQLite: Tổng {fb_summary['total_feedback']} phản hồi | "
            f"Phân bố: {fb_summary['status_counts']} | Độ sâu max: {fb_summary['max_water_depth_cm']} cm"
        )
        print("=" * 84)


if __name__ == "__main__":
    main()

