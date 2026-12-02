"""Hiển thị tiếng Việt có dấu cho các câu cảnh báo của bộ định tuyến.

`src/deterministic/router.py` sinh câu cảnh báo KHÔNG dấu (VD "Mua rat to co the gay ngap...") và bộ test
của router khóa đúng các câu đó, nên ở đây chỉ đổi lúc vẽ giao diện, không đổi dữ liệu gốc. Chỉ thay các
câu đã biết; câu lạ giữ nguyên.
"""

import re
from typing import List, Tuple

_REPLACEMENTS: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"Mua rat to co the gay ngap cuc bo tren hau het cac tuyen duong\."),
     "Mưa rất to có thể gây ngập cục bộ trên hầu hết các tuyến đường."),
    (re.compile(r"Trieu cuong dang o muc cao \((\d+(?:\.\d+)?)m >= Bao dong II\), "
                r"nguy co ngap sau tai cac doan duong ven kenh\."),
     r"Triều cường đang ở mức cao (\1 m, từ báo động II trở lên), nguy cơ ngập sâu tại các đoạn đường ven kênh."),
    (re.compile(r"Du lieu ngap chua duoc dong bo moi nhat\. Ket qua dinh tuyen dua tren uoc luong lich su\."),
     "Dữ liệu ngập chưa được đồng bộ mới nhất. Kết quả định tuyến dựa trên ước lượng lịch sử."),
    (re.compile(r"Dia danh ban cung cap chua du cu the de dinh vi tren ban do\. "
                r"Ban co the neu ro so nha, ten duong hoac dia diem lan can khong\?"),
     "Địa danh bạn cung cấp chưa đủ cụ thể để định vị trên bản đồ. "
     "Bạn có thể nêu rõ số nhà, tên đường hoặc địa điểm lân cận không?"),
]


def accent_router_text(text: str) -> str:
    """Đổi các câu cảnh báo không dấu đã biết của router sang tiếng Việt có dấu."""
    if not text or not any(marker in text for marker in ("Mua rat", "Trieu cuong", "Du lieu ngap", "Dia danh ban")):
        return text
    for pattern, replacement in _REPLACEMENTS:
        text = pattern.sub(replacement, text)
    return text
