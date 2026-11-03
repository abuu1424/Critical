"""Cầu nối giữa giao diện và Pipeline 7 bước của nhóm.

Cách ghép (dành cho Gia Huy / Đình Quốc)
---------------------------------------
1. Đặt biến môi trường ``FAR_PIPELINE`` trỏ tới hàm pipeline, dạng
   ``module.path:function_name``. Mặc định: ``src.pipeline:run_pipeline``.
2. Hàm đó nhận 1 ``dict`` (xem ``build_pipeline_payload``) và trả về
   ``dict`` hoặc Pydantic model có các trường như ``RouteResult``.
   Nếu tên trường khác, chỉ cần sửa ``from_pipeline_output`` bên dưới.
3. Nếu import lỗi hoặc pipeline ném ngoại lệ, giao diện tự chuyển về dữ liệu
   minh họa và hiển thị rõ nhãn "Dữ liệu minh họa" — buổi demo không bị gián đoạn.

The adapter is the only file that knows how the real pipeline looks.
"""

from __future__ import annotations

import importlib
import json
import logging
import os
import time as _time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from .demo_data import demo_answer
from .view_models import FeedbackLevel, RouteResult, UiRequest

log = logging.getLogger(__name__)

DEFAULT_PIPELINE = "src.pipeline:run_pipeline"
DEFAULT_FEEDBACK = "src.database.feedback:save_feedback"
FALLBACK_FEEDBACK_FILE = Path("data/runtime/feedback_fallback.jsonl")


def _load_callable(spec: str) -> Optional[Callable[..., Any]]:
    """'pkg.mod:func' -> hàm, hoặc None nếu chưa có."""
    module_name, _, func_name = spec.partition(":")
    if not module_name or not func_name:
        return None
    try:
        module = importlib.import_module(module_name)
    except ImportError:
        return None
    func = getattr(module, func_name, None)
    return func if callable(func) else None


def get_pipeline() -> Optional[Callable[..., Any]]:
    if os.getenv("FAR_FORCE_DEMO") == "1":
        return None
    return _load_callable(os.getenv("FAR_PIPELINE", DEFAULT_PIPELINE))


def build_pipeline_payload(req: UiRequest) -> dict[str, Any]:
    """Dữ liệu gửi sang pipeline. Giữ dạng dict thuần để không phụ thuộc schema."""
    return {
        "question": req.question,
        "vehicle": req.vehicle.value,
        "rain_level": req.rain.value,
        "depart_time": req.depart_time.strftime("%H:%M"),
    }


def _as_dict(obj: Any) -> dict[str, Any]:
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if isinstance(obj, dict):
        return obj
    raise TypeError(f"Pipeline trả về kiểu không hỗ trợ: {type(obj)!r}")


# Bảng đổi tên trường: tên phía pipeline -> tên phía giao diện.
# Thêm dòng vào đây nếu schema của nhóm đặt tên khác.
FIELD_ALIASES = {
    "route": "status",
    "branch": "status",
    "answer": "message",
    "response": "message",
    "path_short": "p_short",
    "path_safe": "p_safe",
    "tide_m": "tide_level_m",
    "rain_level": "rain",
}


def from_pipeline_output(raw: Any) -> RouteResult:
    data = dict(_as_dict(raw))
    for src, dst in FIELD_ALIASES.items():
        if src in data and dst not in data:
            data[dst] = data.pop(src)
    data.setdefault("source", "pipeline")
    return RouteResult.model_validate(data)


def run_query(req: UiRequest) -> RouteResult:
    """Điểm vào duy nhất mà app.py gọi."""
    start = _time.perf_counter()
    pipeline = get_pipeline()
    result: Optional[RouteResult] = None
    if pipeline is not None:
        try:
            result = from_pipeline_output(pipeline(build_pipeline_payload(req)))
        except Exception:  # noqa: BLE001 - demo phải tiếp tục chạy
            log.exception("Pipeline lỗi, chuyển sang dữ liệu minh họa")
            result = None
    if result is None:
        result = demo_answer(req)
    if result.latency_ms is None:
        result = result.model_copy(update={"latency_ms": round((_time.perf_counter() - start) * 1000, 1)})
    return result


def submit_feedback(result: RouteResult, level: FeedbackLevel, route_kind: str = "safe") -> str:
    """Lưu phản hồi sau chuyến đi. Trả về 'database' hoặc 'local-file'."""
    record = {
        "query_id": result.query_id,
        "route_kind": route_kind,
        "level": level.value,
        "approx_depth_cm": level.approx_depth_cm,
        "vehicle": result.vehicle.value,
        "rain": result.rain.value,
        "depart_time": result.depart_time.strftime("%H:%M"),
        "submitted_at": datetime.now().isoformat(timespec="seconds"),
    }
    saver = _load_callable(os.getenv("FAR_FEEDBACK", DEFAULT_FEEDBACK))
    if saver is not None and os.getenv("FAR_FORCE_DEMO") != "1":
        try:
            saver(record)
            return "database"
        except Exception:  # noqa: BLE001
            log.exception("Lưu phản hồi vào CSDL thất bại, ghi ra file dự phòng")
    FALLBACK_FEEDBACK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with FALLBACK_FEEDBACK_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return "local-file"
