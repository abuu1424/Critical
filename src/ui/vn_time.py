"""Giờ Việt Nam và mực triều "bây giờ" cho giao diện (phần việc của Lâm).

Streamlit Cloud chạy theo giờ UTC, nên `datetime.now()` lệch 7 tiếng: giờ in trong khung chat sai và
mực triều tra theo "giờ hiện tại" là của 7 tiếng trước. Mọi chỗ giao diện cần giờ hiện tại dùng `now_vn()`.

`get_tide_by_departure_time_ologn` trả về bản ghi gần nhất phía trước nếu giờ hỏi nằm ngoài bảng triều
(bảng mô phỏng hiện chỉ tới 20/11/2026), tức là số của một ngày khác. `tide_now()` chỉ nhận bản ghi cách
giờ hỏi không quá 1 giờ; ngoài khoảng đó trả về None để giao diện nói thật là chưa có số liệu.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

VN_TZ = timezone(timedelta(hours=7))
MAX_TIDE_GAP = timedelta(hours=1)


def now_vn() -> datetime:
    """Giờ Việt Nam hiện tại (không kèm múi giờ, để so sánh với chuỗi giờ trong SQLite)."""
    return datetime.now(VN_TZ).replace(tzinfo=None)


def tide_now(db_manager: Any, when: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    """Bản ghi triều Phú An lúc `when` (mặc định: bây giờ, giờ Việt Nam), hoặc None nếu bảng không có."""
    when = when or now_vn()
    try:
        row = db_manager.get_tide_by_departure_time_ologn(when.strftime("%Y-%m-%d %H:%M:%S"))
    except Exception:
        return None
    if not row or row.get("muc_nuoc_hon_dau") is None:
        return None
    stamp = row.get("thoi_diem")
    if stamp:
        try:
            if abs(datetime.strptime(str(stamp)[:19], "%Y-%m-%d %H:%M:%S") - when) > MAX_TIDE_GAP:
                return None
        except ValueError:
            pass
    return row
