"""
src/schemas/pipeline_schemas.py
Interface Contracts cho 7 buoc cua Pipeline.
Tuan thu chat che Pydantic v2.
Thanh vien phu trach: Phan Dinh Quoc (AI, Schemas & QA)
"""

from enum import Enum
from typing import List, Optional, Tuple, Dict, Any
from pydantic import BaseModel, Field, ConfigDict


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
    SCOOTER = "scooter"        # Xe tay ga (Nguong ngap an toan: 15cm = 0.15m)
    MOTORBIKE = "motorbike"    # Xe so / con tay (Nguong ngap an toan: 25cm = 0.25m)
    CAR = "car"                # O to con (Nguong ngap an toan: 45cm = 0.45m)

    @property
    def safe_clearance_m(self) -> float:
        """Tra ve nguong chiu ngap an toan (don vi: met)."""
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


class UserRequest(BaseModel):
    """Dau vao tu nguoi dung."""
    model_config = ConfigDict(extra="ignore")

    raw_query: str = Field(..., min_length=2, max_length=500, description="Cau hoi tieng Viet tu nhien")
    session_id: Optional[str] = Field(None, description="ID phien hoi thoai")


class ExtractedIntent(BaseModel):
    """Ket qua buoc 2 UNDERSTAND (Gemini AI hoac Fallback Regex)."""
    model_config = ConfigDict(extra="ignore")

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
    report_flood_status: Optional[str] = Field(None, description="'dry', 'shallow', 'deep'")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    extraction_source: str = Field("llm", description="'llm' hoac 'rule_based_fallback'")


class RoutingDecision(BaseModel):
    """Ket qua buoc 3 ROUTE (DeterministicRouter)."""
    model_config = ConfigDict(extra="ignore")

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
    coordinates: List[Tuple[float, float]] = Field(default_factory=list)
    total_length_m: float = Field(..., gt=0.0)
    average_risk_score: float = Field(..., ge=0.0, le=1.0)
    max_sink_depth_m: float = Field(..., ge=0.0)
    elevation_profile: List[ElevationPoint] = Field(default_factory=list)
    turn_by_turn_steps: List[str] = Field(
        default_factory=list,
        description="Danh sach chi dan tung chang giong Google Maps (Turn-by-Turn GPS Navigation)"
    )


class ComputationResult(BaseModel):
    """Ket qua tinh toan va so sanh 2 tuyen duong."""
    model_config = ConfigDict(extra="ignore")

    shortest_path: PathSegmentProfile
    flood_aware_path: PathSegmentProfile
    distance_overhead_m: float
    distance_overhead_percent: float
    risk_reduction_percent: float
    data_provenance_summary: Dict[str, Any] = Field(default_factory=dict)


class VerificationResult(BaseModel):
    """Ket qua buoc 6 VERIFY."""
    is_valid: bool
    passed_checks: List[str]
    failed_checks: List[str]


class FinalSystemResponse(BaseModel):
    """Dau ra cuoi cung tra ve cho nguoi dung (Buoc 7 RESPOND)."""
    model_config = ConfigDict(extra="ignore")

    branch: RouteBranch
    natural_language_answer: str
    computation_data: Optional[ComputationResult] = None
    disclaimer: str = Field(
        default="Luu y: He thong chi uoc luong rui ro tuong doi dua tren dia hinh DEM va lich su ngap, khong cam ket 100% khong ngap do phu thuoc he thong thoat nuoc va thuy trieu thuc te."
    )
    execution_time_ms: Dict[str, float] = Field(default_factory=dict)
