"""Lớp bảo vệ khi vẽ giao diện: một phần lỗi thì chỉ phần đó hiện thông báo, phần còn lại vẫn dùng được.

Không có lớp này, một exception bất kỳ (mất mạng, file dữ liệu bị khóa, thư viện bản đồ lỗi) làm Streamlit
in traceback đỏ và dừng vẽ cả trang. Lỗi vẫn được ghi log đầy đủ và lưu vào `st.session_state[ERRORS_KEY]`
để kiểm thử phát hiện được, không bị che mất.

`st.rerun()` / `st.stop()` của Streamlit kế thừa `BaseException`, nên `except Exception` ở đây không chặn chúng.
"""

import logging
from typing import Any, Callable, Optional, TypeVar

import streamlit as st

logger = logging.getLogger(__name__)

ERRORS_KEY = "ui_render_errors"
FRIENDLY_MESSAGE = (
    "Phần này tạm thời chưa hiển thị được. Các phần khác vẫn dùng bình thường; "
    "bạn có thể tải lại trang hoặc thử lại sau."
)
ROUTE_ERROR_MESSAGE = (
    "Chưa tìm được lộ trình do lỗi hệ thống. Bạn thử bấm lại, hoặc chọn một tuyến mẫu bên dưới."
)
ROUTE_ERROR_KEY = "route_search_error"
_MAX_KEPT = 20

T = TypeVar("T")


def record_ui_error(section: str, exc: BaseException, *, st_module: Any = st) -> None:
    """Ghi log và lưu lỗi (tối đa 20 lỗi gần nhất) để kiểm thử và gỡ lỗi."""
    logger.exception("Lỗi khi vẽ phần giao diện '%s'", section, exc_info=exc)
    try:
        errors = list(st_module.session_state.get(ERRORS_KEY, []))
        errors.append(f"{section}: {type(exc).__name__}: {exc}")
        st_module.session_state[ERRORS_KEY] = errors[-_MAX_KEPT:]
    except Exception:  # session_state không dùng được (chạy ngoài Streamlit): chỉ cần log
        pass


def render_safely(
    section: str,
    render_fn: Callable[..., T],
    *args: Any,
    st_module: Any = st,
    **kwargs: Any,
) -> Optional[T]:
    """Gọi `render_fn`; nếu lỗi thì hiện thông báo thân thiện thay cho traceback và trả về None."""
    try:
        return render_fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 — chủ ý: không để lỗi một phần làm sập cả trang
        record_ui_error(section, exc, st_module=st_module)
        # Câu cố định (không chèn tên phần) để bản dịch tiếng Anh viết sẵn khớp được; tên phần nằm trong log.
        st_module.warning(FRIENDLY_MESSAGE, icon=":material/error:")
        return None
