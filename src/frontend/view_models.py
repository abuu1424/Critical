"""View models used by the Streamlit frontend.

Các model này là "hợp đồng dữ liệu" giữa giao diện và backend.
Frontend CHỈ đọc các model này, không đọc trực tiếp đồ thị/CSDL, nên
khi pipeline của nhóm thay đổi cấu trúc nội bộ, chỉ cần sửa hàm ánh xạ
trong ``backend_adapter.py`` chứ không phải sửa giao diện.

These models are the contract between the UI and the backend. The UI only
reads these, so pipeline changes only touch ``backend_adapter.py``.
"""

from __future__ import annotations

from datetime import time
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Vehicle(str, Enum):
    """Loại phương tiện và ngưỡng ngập cho phép (cm)."""

    SCOOTER = "xe_ga"
    MANUAL_BIKE = "xe_so"
    CAR = "oto"

    @property
    def label(self) -> str:
        return {
            Vehicle.SCOOTER: "Xe tay ga",
            Vehicle.MANUAL_BIKE: "Xe số",
            Vehicle.CAR: "Ô tô",
        }[self]

    @property
    def max_depth_cm(self) -> float:
        """Ngưỡng tỉa cạnh theo kế hoạch: 15cm xe ga, 25cm xe số, 45cm ô tô."""
        return {
            Vehicle.SCOOTER: 15.0,
            Vehicle.MANUAL_BIKE: 25.0,
            Vehicle.CAR: 45.0,
        }[self]


class RainLevel(str, Enum):
    DRY = "kho"
    LIGHT = "nho"
    MODERATE = "vua"
    HEAVY = "to"

    @property
    def label(self) -> str:
        return {
            RainLevel.DRY: "Khô ráo",
            RainLevel.LIGHT: "Mưa nhỏ",
            RainLevel.MODERATE: "Mưa vừa",
            RainLevel.HEAVY: "Mưa to",
        }[self]


class RouterStatus(str, Enum):
    """5 nhánh của Router (src/deterministic/router.py)."""

    COMPUTE = "COMPUTE"
    CLARIFY = "CLARIFY"
    WARN = "WARN"
    REFUSE = "REFUSE"
    REPORT = "REPORT"


class FeedbackLevel(str, Enum):
    """3 nút phản hồi nhanh sau chuyến đi."""

    DRY = "DRY"
    HALF_WHEEL = "HALF_WHEEL"
    STALLED = "STALLED"

    @property
    def label(self) -> str:
        return {
            FeedbackLevel.DRY: "Khô ráo",
            FeedbackLevel.HALF_WHEEL: "Ngập nửa bánh",
            FeedbackLevel.STALLED: "Ngập chết máy",
        }[self]

    @property
    def approx_depth_cm(self) -> float:
        """Độ sâu ước lượng gửi về bảng user_feedback."""
        return {
            FeedbackLevel.DRY: 0.0,
            FeedbackLevel.HALF_WHEEL: 20.0,
            FeedbackLevel.STALLED: 40.0,
        }[self]


class Place(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class ProfilePoint(BaseModel):
    """Một điểm trên mặt cắt dọc tuyến đường."""

    model_config = ConfigDict(frozen=True)

    distance_m: float = Field(ge=0)
    ground_z_m: float
    water_z_m: float
    road_name: str = ""

    @property
    def depth_cm(self) -> float:
        return max(0.0, (self.water_z_m - self.ground_z_m) * 100.0)


class RouteView(BaseModel):
    """Một tuyến đường đã tính xong, sẵn sàng để vẽ."""

    kind: str = Field(pattern="^(short|safe)$")
    coords: list[tuple[float, float]] = Field(min_length=2)
    length_m: float = Field(gt=0)
    eta_min: float = Field(ge=0)
    risk_score: float = Field(ge=0, le=1)
    road_names: list[str] = Field(default_factory=list)
    profile: list[ProfilePoint] = Field(default_factory=list)

    @field_validator("profile")
    @classmethod
    def _profile_sorted(cls, v: list[ProfilePoint]) -> list[ProfilePoint]:
        dists = [p.distance_m for p in v]
        if dists != sorted(dists):
            raise ValueError("profile phải tăng dần theo distance_m")
        return v

    @property
    def max_depth_cm(self) -> float:
        return max((p.depth_cm for p in self.profile), default=0.0)

    @property
    def flooded_length_m(self) -> float:
        """Tổng chiều dài các đoạn có nước (độ sâu > 0)."""
        total = 0.0
        for a, b in zip(self.profile, self.profile[1:]):
            if a.depth_cm > 0 or b.depth_cm > 0:
                total += b.distance_m - a.distance_m
        return total


class UiRequest(BaseModel):
    """Dữ liệu người dùng nhập trên giao diện."""

    question: str = Field(min_length=1, max_length=500)
    vehicle: Vehicle = Vehicle.SCOOTER
    rain: RainLevel = RainLevel.DRY
    depart_time: time = time(7, 30)


class RouteResult(BaseModel):
    """Kết quả cuối của Pipeline 7 bước, ở dạng giao diện cần."""

    status: RouterStatus
    message: str
    origin: Optional[Place] = None
    destination: Optional[Place] = None
    vehicle: Vehicle = Vehicle.SCOOTER
    rain: RainLevel = RainLevel.DRY
    depart_time: time = time(7, 30)
    tide_level_m: Optional[float] = None
    p_short: Optional[RouteView] = None
    p_safe: Optional[RouteView] = None
    warnings: list[str] = Field(default_factory=list)
    source: str = "demo"
    latency_ms: Optional[float] = None
    query_id: Optional[str] = None

    @property
    def has_routes(self) -> bool:
        return self.p_short is not None and self.p_safe is not None
