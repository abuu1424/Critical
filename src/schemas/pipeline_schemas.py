"""
src/schemas/pipeline_schemas.py
Interface Contracts cho 7 buoc cua Pipeline.
Tuan thu chat che Pydantic v2.
Thanh vien phu trach: Phan Dinh Quoc (AI, Schemas & QA)
"""

import math
from enum import Enum
from typing import List, Optional, Tuple, Dict, Any
from pydantic import BaseModel, Field, ConfigDict, model_validator


class RainLevel(str, Enum):
    """Muc do mua va he so gia tang rui ro gamma_rain."""
    NONE = "none"         # gamma_rain = 0.0
    LIGHT = "light"       # gamma_rain = 0.5
    MEDIUM = "medium"     # gamma_rain = 1.0
    HEAVY = "heavy"       # gamma_rain = 2.0


class VehicleType(str, Enum):
    """
    Loai phuong tien va nguong chieu sau ngap an toan (Clearance).
    Quy dinh boi de cuong do an (Moi loai co nguong chieu sau ngap toi da khac nhau).
    """
    SCOOTER = "scooter"        # Xe tay ga (Nguong mo hinh: 15cm = 0.15m)
    MOTORBIKE = "motorbike"    # Xe so / con tay (Nguong mo hinh: 25cm = 0.25m)
    CAR = "car"                # O to con (Nguong mo hinh: 45cm = 0.45m)

    @property
    def safe_clearance_m(self) -> float:
        """Tra ve nguong do sau cua mo hinh (don vi: met)."""
        thresholds = {
            VehicleType.SCOOTER: 0.15,
            VehicleType.MOTORBIKE: 0.25,
            VehicleType.CAR: 0.45,
        }
        return thresholds.get(self, 0.20)


class RouteBranch(str, Enum):
    """5 nhanh re deterministic bat buoc (R5 + Cai tien 6)."""
    COMPUTE = "compute"   # Du dieu kien tinh toan tim duong
    CLARIFY = "clarify"   # Thieu thong tin -> Hoi lai
    WARN = "warn"         # Du lieu cu hoac mua rat lon -> Canh bao
    REFUSE = "refuse"     # Ngoai vung ho tro, doi cam ket 100%, injection
    REPORT = "report"     # Vong lap phan hoi cong dong: bao cao diem ngap moi


# Nguong phan loai muc do ngap khi nguoi dung bao cao (don vi: cm)
SHALLOW_MAX_DEPTH_CM = 20.0
MAX_REPORT_DEPTH_CM = 200.0

# Gioi han do dai cau hoi nguoi dung, dung chung cho schema va lop UI.
MAX_USER_QUERY_CHARS = 500



def parse_boolean(value: Any) -> bool:
    """Accept JSON booleans and explicit true/false strings only."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    raise ValueError("Expected a boolean or true/false string")


def parse_depth(value: Any) -> float:
    """Normalize decimal comma and reject nonfinite/out-of-range report depths."""
    if isinstance(value, bool):
        raise ValueError("Boolean depth is invalid")
    result = float(str(value).replace(",", "."))
    if not math.isfinite(result) or not 0 <= result <= MAX_REPORT_DEPTH_CM:
        raise ValueError("Depth outside 0..200 cm")
    return result


class FloodReportStatus(str, Enum):
    """
    Muc do ngap do nguoi dung bao cao tai nhanh REPORT.

    Quy uoc phan loai (deterministic):
    - DRY     : water_depth_cm <= 0
    - SHALLOW : 0 < water_depth_cm <= 20 (xap xi "ngap nua banh")
    - DEEP    : water_depth_cm > 20      (xap xi "lut banh" / "chet may")
    """
    DRY = "dry"
    SHALLOW = "shallow"
    DEEP = "deep"

    @property
    def default_depth_cm(self) -> float:
        """Do sau dai dien (cm) khi nguoi dung chi mo ta bang loi, khong neu so."""
        return {
            FloodReportStatus.DRY: 0.0,
            FloodReportStatus.SHALLOW: 20.0,
            FloodReportStatus.DEEP: 40.0,
        }[self]

    @classmethod
    def from_depth_cm(cls, depth_cm: float) -> "FloodReportStatus":
        """Suy muc do ngap tu do sau do duoc (cm). Ham thuan tuy, tat dinh."""
        if depth_cm <= 0.0:
            return cls.DRY
        if depth_cm <= SHALLOW_MAX_DEPTH_CM:
            return cls.SHALLOW
        return cls.DEEP



class UserRequest(BaseModel):
    """Dau vao tu nguoi dung."""
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    raw_query: str = Field(
        ...,
        min_length=2,
        max_length=MAX_USER_QUERY_CHARS,
        description="Cau hoi tieng Viet tu nhien",
    )
    session_id: Optional[str] = Field(None, description="ID phien hoi thoai")


class ExtractedIntent(BaseModel):
    """Ket qua buoc 2 UNDERSTAND (Gemini AI hoac Fallback Regex)."""
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    origin: Optional[str] = Field(None, description="Diem xuat phat")
    destination: Optional[str] = Field(None, description="Diem den")
    rain_level: RainLevel = Field(default=RainLevel.MEDIUM, description="Muc do mua")
    vehicle_type: VehicleType = Field(default=VehicleType.SCOOTER, description="Loai phuong tien")
    tide_level: Optional[float] = Field(None, description="Muc trieu duoc de cap (m) neu nguoi dung neu cu the")
    departure_time: Optional[str] = Field(None, description="Thoi diem khoi hanh (VD: '17:30', 'now')")
    asks_absolute_guarantee: bool = Field(default=False, description="Doi cam ket 100% khong ngap")
    is_valid_traffic_query: bool = Field(default=True, description="Co phai cau hoi chi duong hop le")
    is_community_report: bool = Field(default=False, description="Nguoi dung dang bao cao/phan hoi diem ngap")
    report_location: Optional[str] = Field(None, description="Vi tri ngap duoc bao cao")
    report_flood_status: Optional[FloodReportStatus] = Field(
        None, description="Muc do ngap: 'dry', 'shallow', 'deep'"
    )
    report_depth_cm: Optional[float] = Field(
        None,
        ge=0.0,
        le=MAX_REPORT_DEPTH_CM,
        description="Do sau ngap do nguoi dung neu (cm), vd: 'ngap 30cm' -> 30.0",
    )
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0, allow_inf_nan=False)
    report_depth_source: str = Field(default="unknown", pattern="^(user_numeric|representative|unknown)$")
    extraction_source: str = Field("llm", description="'llm' hoac 'rule_based_fallback'")

    @model_validator(mode="before")
    @classmethod
    def _normalize_report_fields(cls, data: Any) -> Any:
        """
        Dam bao 3 field REPORT luon nhat quan khi is_community_report = true:
        - Co `report_depth_cm` -> suy lai `report_flood_status` tu do sau.
        - Chi co `report_flood_status` -> dien `report_depth_cm` dai dien.
        - Payload khong phai bao cao -> bo qua toan bo field REPORT truoc khi validate,
          ke ca khi field do chua gia tri rac tu LLM.
        - Bao cao co do sau ngoai [0, 200] cm -> tu choi de extractor fallback xu ly.
        """
        if not isinstance(data, dict):
            return data

        payload = dict(data)
        for name in ("is_community_report", "is_valid_traffic_query", "asks_absolute_guarantee"):
            if name in payload:
                payload[name] = parse_boolean(payload[name])

        # Cau hoi tim duong thong thuong: xoa field REPORT truoc khi parse de khong
        # nem loi vi du lieu rac khong lien quan.
        if not payload.get("is_community_report", False):
            payload.update(report_location=None, report_flood_status=None,
                           report_depth_cm=None, report_depth_source="unknown")
            return payload

        depth = payload.get("report_depth_cm")
        status = payload.get("report_flood_status")
        source = payload.get("report_depth_source")
        if depth is not None:
            depth = parse_depth(depth)
            payload["report_depth_cm"] = depth
            payload["report_flood_status"] = FloodReportStatus.from_depth_cm(depth)
            if source in (None, "", "unknown"):
                payload["report_depth_source"] = "user_numeric"
        elif status is not None:
            status = FloodReportStatus(status)
            payload["report_depth_cm"] = status.default_depth_cm
            payload["report_flood_status"] = status
            if source in (None, "", "unknown"):
                payload["report_depth_source"] = "representative"
        return payload


# Tap field ma LLM (buoc UNDERSTAND) duoc phep dien.
# Dung cho test parity prompt <-> schema: moi field trong tap nay bat buoc
# phai xuat hien trong SYSTEM_PROMPT cua intent_extractor.
AI_EXTRACTABLE_FIELDS = frozenset(
    {
        "origin",
        "destination",
        "rain_level",
        "vehicle_type",
        "tide_level",
        "departure_time",
        "asks_absolute_guarantee",
        "is_valid_traffic_query",
        "is_community_report",
        "report_location",
        "report_flood_status",
        "report_depth_cm",
    }
)


class FloodReport(BaseModel):
    """
    Hop dong du lieu chuan cho nhanh REPORT (vong lap phan hoi cong dong).

    Quy tac chuan hoa (tat dinh, uu tien so do do duoc):
    1. Co `water_depth_cm` -> suy `status` tu do sau (so lieu thang mo ta bang loi).
    2. Chi co `status` -> dien `water_depth_cm` bang gia tri dai dien cua muc do.
    3. Do sau <= 0 -> DRY; (0, 20] -> SHALLOW; > 20 -> DEEP.
    """
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    location_name: str = Field(
        ..., min_length=2, max_length=200, description="Doan duong/khu vuc dang ngap"
    )
    status: FloodReportStatus = Field(..., description="Muc do ngap da chuan hoa")
    water_depth_cm: float = Field(..., ge=0.0, le=MAX_REPORT_DEPTH_CM, description="Do sau ngap (cm)")
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0, allow_inf_nan=False)
    depth_source: str = Field(default="unknown", pattern="^(user_numeric|representative|unknown)$")
    source: str = Field("llm", description="'llm' hoac 'rule_based_fallback'")

    @model_validator(mode="before")
    @classmethod
    def _normalize_depth_and_status(cls, data: Any) -> Any:
        """Chuan hoa cheo giua `status` va `water_depth_cm` truoc khi validate."""
        if not isinstance(data, dict):
            return data

        payload = dict(data)
        aliases = ("water_depth_cm", "report_depth_cm", "depth_cm")
        values = [parse_depth(payload[key]) for key in aliases if payload.get(key) is not None]
        if values and any(value != values[0] for value in values[1:]):
            raise ValueError("Conflicting depth aliases")
        depth_value = values[0] if values else None
        status = payload.get("status", payload.get("report_flood_status"))
        if status is not None:
            status = FloodReportStatus(status)
        if depth_value is not None:
            payload["water_depth_cm"] = depth_value
            payload["status"] = FloodReportStatus.from_depth_cm(depth_value)
        elif status is not None:
            payload["status"] = status
            payload["water_depth_cm"] = status.default_depth_cm

        payload.pop("report_depth_cm", None)
        payload.pop("depth_cm", None)
        payload.pop("report_flood_status", None)
        return payload

    @property
    def status_label(self) -> str:
        """Nhan hien thi ngan gon dung cho cau tra loi tieng Viet."""
        return {
            FloodReportStatus.DRY: "kho rao",
            FloodReportStatus.SHALLOW: "ngap nhe",
            FloodReportStatus.DEEP: "ngap sau (nguy co chet may)",
        }[self.status]



class RoutingDecision(BaseModel):
    """Ket qua buoc 3 ROUTE (DeterministicRouter)."""
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    branch: RouteBranch
    reason_code: str
    clarification_prompt: Optional[str] = None
    refusal_reason: Optional[str] = None
    warning_messages: List[str] = Field(default_factory=list)
    resolved_origin_coords: Optional[Tuple[float, float]] = None
    resolved_dest_coords: Optional[Tuple[float, float]] = None
    report_ack_message: Optional[str] = None
    report_data: Optional[Dict[str, Any]] = None


class ElevationPoint(BaseModel):
    """Diem tren mat cat do cao doc theo tuyen duong."""
    cumulative_distance_m: float = Field(..., ge=0.0)
    elevation_m: float
    sink_depth_m: float = Field(..., ge=0.0)


class PathSegmentProfile(BaseModel):
    """Thong tin chi tiet cua mot tuyen duong."""
    path_type: str = Field(..., description="'shortest' hoac 'flood_aware'")
    node_ids: List[int]
    raw_node_ids: List[str] = Field(
        default_factory=list,
        description="Danh sach node ID goc (string) tren do thi dinh tuyen de UI tra cuu canh chinh xac",
    )
    coordinates: List[Tuple[float, float]] = Field(default_factory=list)
    total_length_m: float = Field(..., ge=0.0)
    average_risk_score: float = Field(..., ge=0.0, le=1.0)
    max_sink_depth_m: float = Field(..., ge=0.0)
    edge_water_depths_m: List[float] = Field(
        default_factory=list,
        description="Do sau nuoc (m) uoc tinh theo tung canh cua tuyen tai thoi diem dinh tuyen",
    )
    elevation_profile: List[ElevationPoint] = Field(default_factory=list)
    turn_by_turn_steps: List[str] = Field(
        default_factory=list,
        description="Danh sach chi dan tung chang giong Google Maps (Turn-by-Turn GPS Navigation)"
    )


class RouteStatus(str, Enum):
    MEETS_THRESHOLD = "meets_threshold"
    REFERENCE_ONLY = "reference_only"
    UNVERIFIED = "unverified"


class RoutingStatus(str, Enum):
    """Trang thai hieu chinh do dai cua tuyen duong."""

    OPTIMAL_WITHIN_BOUND = "OPTIMAL_WITHIN_BOUND"
    CALIBRATED_WITHIN_BOUND = "CALIBRATED_WITHIN_BOUND"
    SAFETY_PRIORITIZED_OVER_BOUND = "SAFETY_PRIORITIZED_OVER_BOUND"


class ComputationResult(BaseModel):
    """Ket qua tinh toan va so sanh 2 tuyen duong."""
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    route_status: RouteStatus = RouteStatus.UNVERIFIED
    routing_status: RoutingStatus | None = None
    shortest_path: PathSegmentProfile
    flood_aware_path: PathSegmentProfile
    distance_overhead_m: float
    distance_overhead_percent: float
    risk_reduction_percent: float
    data_provenance_summary: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def derive_routing_status(cls, data: Any) -> Any:
        """Read a known calibration status from legacy provenance when omitted."""
        if not isinstance(data, dict) or "routing_status" in data:
            return data
        provenance = data.get("data_provenance_summary")
        if not isinstance(provenance, dict):
            return data
        calibration_status = provenance.get("calibration_status")
        if not isinstance(calibration_status, str) or calibration_status not in RoutingStatus._value2member_map_:
            return data
        return {**data, "routing_status": calibration_status}


class VerificationResult(BaseModel):
    """Ket qua buoc 6 VERIFY."""
    is_valid: bool
    passed_checks: List[str]
    failed_checks: List[str]


class FinalSystemResponse(BaseModel):
    """Dau ra cuoi cung tra ve cho nguoi dung (Buoc 7 RESPOND)."""
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    branch: RouteBranch
    natural_language_answer: str
    computation_data: Optional[ComputationResult] = None
    disclaimer: str = Field(
        default="Luu y: He thong chi uoc luong rui ro tuong doi dua tren dia hinh DEM va lich su ngap, khong cam ket 100% khong ngap do phu thuoc he thong thoat nuoc va thuy trieu thuc te."
    )
    execution_time_ms: Dict[str, float] = Field(default_factory=dict)
