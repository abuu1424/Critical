"""Bảng màu và kiểu chữ dùng chung cho bản đồ, biểu đồ và giao diện.

Ý tưởng: lấy cảm hứng từ hải đồ và thước đo mực nước — nền xanh xám nhạt
như giấy hải đồ, chữ xanh sông đậm, nước là xanh dương; hai tuyến đường giữ
quy ước của kế hoạch: P_short đỏ, P_safe xanh lá.
"""

INK = "#12324A"          # chữ chính, xanh nước sông đậm
INK_MUTED = "#5A7183"    # chữ phụ
PAPER = "#EEF3F5"        # nền trang
SURFACE = "#FFFFFF"      # nền khối nội dung
RULE = "#C9D6DE"         # đường kẻ mảnh
WATER = "#2E7FB8"        # mặt nước
WATER_FILL = "rgba(46, 127, 184, 0.30)"
GROUND = "#7A6A55"       # mặt đất trên mặt cắt
SHORT = "#C8352E"        # tuyến ngắn nhất (đỏ)
SAFE = "#1F8A5B"         # tuyến an toàn (xanh lá)
AMBER = "#C98A00"        # cảnh báo
DANGER = "#B3261E"       # vạch rốn ngập / vượt ngưỡng

FONT_FAMILY = "'Be Vietnam Pro', 'Segoe UI', system-ui, sans-serif"

RISK_BANDS = [
    (0.15, "Thấp", SAFE),
    (0.45, "Vừa", AMBER),
    (0.75, "Cao", "#D2601A"),
    (1.01, "Rất cao", DANGER),
]


def risk_band(score: float) -> tuple[str, str]:
    """Điểm rủi ro 0..1 -> (nhãn, màu)."""
    for upper, label, color in RISK_BANDS:
        if score < upper:
            return label, color
    return RISK_BANDS[-1][1], RISK_BANDS[-1][2]


def depth_color(depth_cm: float, limit_cm: float) -> str:
    """Màu cho một điểm ngập theo tỷ lệ với ngưỡng xe."""
    if depth_cm <= 0:
        return SAFE
    if depth_cm <= 0.5 * limit_cm:
        return AMBER
    if depth_cm <= limit_cm:
        return "#D2601A"
    return DANGER
