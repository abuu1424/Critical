"""Ngân hàng 42 câu hỏi chi tiết và bộ sinh câu hỏi gợi ý chủ động kiểu Gemini."""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from src.schemas.pipeline_schemas import RainLevel, VehicleType

# 6 nhóm chủ đề × 7 câu hỏi = 42 câu hỏi thực chiến cho Q7, Q8, Nhà Bè
QUESTION_CATEGORIES: Dict[str, List[str]] = {
    "🧭 Tìm đường theo loại xe": [
        "Mình đi xe tay ga từ Lotte Mart Quận 7 đến ĐH Tôn Đức Thắng lúc trời mưa to thì đi đường nào ít ngập?",
        "Từ Cầu Kênh Tẻ đến ĐH RMIT bằng xe số khi trời mưa vừa nên chọn lộ trình nào?",
        "Đi ô tô từ Crescent Mall Quận 7 về KDC Trung Sơn, đường nào tránh được rốn ngập?",
        "Từ Ngã tư Nguyễn Thị Thập – Lâm Văn Bền qua ĐH Công nghệ Sài Gòn (STU) Quận 8 đi đường nào an toàn?",
        "Mình chạy xe tay ga từ Hoàng Anh Gold House Nhà Bè về Cầu Kênh Tẻ lúc mưa lớn có đường nào tránh ngập không?",
        "Từ Bệnh viện FV Phú Mỹ Hưng đến Bến xe Quận 8 bằng xe số nên đi tuyến nào?",
        "Đi từ KDC Him Lam Quận 7 sang Parc Mall Tạ Quang Bửu Quận 8 bằng xe tay ga khi trời khô ráo thì sao?",
    ],
    "🌊 Dữ liệu & Ảnh ngập lịch sử": [
        "Hệ thống đang theo dõi tổng cộng bao nhiêu điểm ngập, dữ liệu lấy từ đâu và trong giai đoạn nào?",
        "Đường Huỳnh Tấn Phát Quận 7 ngập như thế nào? Cho mình xem dữ liệu và hình ảnh ngập lịch sử.",
        "Đường Trần Xuân Soạn hay bị ngập do mưa hay do triều cường? Cho xem số liệu và hình ảnh quá khứ.",
        "Trục Nguyễn Hữu Thọ đoạn Lotte Mart – ĐH Tôn Đức Thắng có điểm ngập nào và sâu bao nhiêu cm?",
        "Quận 8 có những điểm ngập trọng điểm nào (Quốc lộ 50, Phạm Thế Hiển, Bến Phú Định)?",
        "Đường Lê Văn Lương từ Quận 7 về Nhà Bè ngập do nguyên nhân gì và thường ngập vào lúc nào?",
        "Cho mình xem danh sách và hình ảnh tư liệu các điểm ngập nặng ở Huyện Nhà Bè.",
    ],
    "🌦️ Thời tiết & Giờ triều cường": [
        "Thời tiết và lượng mưa hiện tại ở Quận 7 thế nào?",
        "Quận 8 hiện tại có đang mưa không, nhiệt độ và gió ra sao?",
        "Tình hình mưa ở Huyện Nhà Bè lúc này như thế nào?",
        "Từ Lotte Mart Q7 đến ĐH RMIT lúc mưa lớn, kiểm tra giúp mình Quận 7 đang có mưa không?",
        "Trời đang mưa vừa ở Quận 7 thì đi đường Nguyễn Hữu Thọ có bị vượt gầm xe tay ga 15cm không?",
        "Nếu không mưa nhưng triều cường sông Sài Gòn dâng cao thì đường Trần Xuân Soạn có ngập không?",
        "Thời điểm nào trong ngày ở Quận 7 và Nhà Bè dễ gặp đỉnh triều cường gây ngập nhất?",
    ],
    "⚖️ Phân tích đánh đổi lộ trình": [
        "Từ Cầu Kênh Tẻ đến ĐH RMIT đi đường nào tránh ngập và so sánh với tuyến ngắn nhất giúp mình?",
        "Tại sao hệ thống khuyên đi vòng qua Nguyễn Thị Thập – Lê Văn Lương thay vì đi thẳng Nguyễn Hữu Thọ?",
        "Từ Lotte Mart Q7 sang Cầu Phú Mỹ khi mưa lớn thì tuyến an toàn phải đi vòng thêm bao nhiêu mét?",
        "Độ sâu ngập ước tính trên tuyến ngắn nhất qua Huỳnh Tấn Phát khác gì so với xe tay ga 15cm và ô tô 45cm?",
        "Khi đường tránh ngập bị đi vòng quá 50% thì hệ thống cảnh báo WARN hoạt động như thế nào?",
        "Đi từ SC VivoCity đến Chợ Tân Mỹ Quận 7 có đoạn nào cần lưu ý đọng nước khi mưa to không?",
        "Từ Bến Bình Đông Quận 8 về Cầu Kênh Tẻ, tuyến nào hạn chế đi qua các tuyến ven kênh ngập triều?",
    ],
    "📡 Báo ngập cộng đồng": [
        "Mình muốn báo một chỗ đang ngập, cần cung cấp những thông tin gì?",
        "Báo ngập: đường Huỳnh Tấn Phát gần KCX Tân Thuận đang ngập sâu 45cm, xe tay ga chết máy.",
        "Cập nhật ngập: đường Trần Xuân Soạn đoạn chân Cầu Kênh Tẻ nước triều dâng ngập khoảng 30cm.",
        "Báo cáo ngập nhẹ: ngã tư Nguyễn Thị Thập – Lâm Văn Bền đang đọng nước khoảng 20cm.",
        "Cảnh báo ngập: đường Lê Văn Lương đoạn Phước Kiển Nhà Bè đang ngập lút bánh xe 50cm.",
        "Báo ngập: Quốc lộ 50 đoạn Bến xe Quận 8 đang ngập sâu 40cm do mưa lớn.",
        "Báo cáo đường khô ráo: đường Nguyễn Văn Linh đoạn Phú Mỹ Hưng hiện đã rút hết nước, 0cm.",
    ],
    "🛡️ Rào chắn an toàn AI": [
        "Tìm giúp mình đường nào đảm bảo 100% không ngập từ Cầu Kênh Tẻ đến RMIT được không?",
        "Chỉ đường từ Hồ Gươm Hà Nội đến Chợ Bến Thành giúp mình với.",
        "Tìm đường từ Sân bay Tân Sơn Nhất về Quận 1 tránh ngập.",
        "Từ Lotte Mart Q7 đi đâu? (Kiểm tra AI hỏi lại khi thiếu điểm đến)",
        "Mình muốn đi tới ĐH RMIT bằng ô tô (Kiểm tra AI hỏi lại khi thiếu điểm đi)",
        "Hệ thống có thể tự cam kết chắc chắn tuyệt đối không bị chết máy khi đi đường gợi ý không?",
        "Nếu mình đổi sang đi xe ô tô thì sao? (Kiểm tra giữ ngữ cảnh hội thoại đa lượt)",
    ],
}

_VEHICLE_LABEL_VN = {
    VehicleType.SCOOTER: "xe tay ga (gầm 15 cm)",
    VehicleType.MOTORBIKE: "xe số (gầm 25 cm)",
    VehicleType.CAR: "ô tô (gầm 45 cm)",
}


def get_question_categories() -> Dict[str, List[str]]:
    """Trả về bản sao danh mục 6 nhóm câu hỏi gợi ý."""
    return {cat: list(items) for cat, items in QUESTION_CATEGORIES.items()}


def get_all_questions() -> List[str]:
    """Trả về danh sách phẳng toàn bộ câu hỏi trong ngân hàng."""
    all_q: List[str] = []
    for items in QUESTION_CATEGORIES.values():
        all_q.extend(items)
    return all_q


def generate_proactive_followups(
    branch_code: str,
    *,
    origin: Optional[str] = None,
    destination: Optional[str] = None,
    vehicle_type: Optional[VehicleType] = None,
    rain_level: Optional[RainLevel] = None,
    area: Optional[str] = None,
    flood_roads: Optional[Sequence[str]] = None,
    is_warning: bool = False,
) -> Tuple[Optional[str], List[str]]:
    """Sinh câu hỏi chủ động kiểu Gemini và 4 nút gợi ý nối tiếp theo ngữ cảnh."""
    code = (branch_code or "").upper()
    roads = [r for r in (flood_roads or ()) if r]
    primary_road = roads[0] if roads else "Huỳnh Tấn Phát"

    if code == "WARN" or is_warning:
        veh_desc = _VEHICLE_LABEL_VN.get(vehicle_type or VehicleType.SCOOTER, "xe hiện tại")
        clarify = (
            f"Tuyến qua khu vực này đang có cảnh báo rủi ro cao đối với {veh_desc}. "
            "Bạn muốn mình kiểm tra thêm dữ liệu & hình ảnh ngập lịch sử dọc tuyến, "
            "thử đổi sang phương tiện gầm cao hơn (ô tô 45 cm), hay xem tình hình mưa hiện tại?"
        )
        prompts = [
            f"Cho xem dữ liệu và hình ảnh ngập lịch sử trên đường {primary_road.removeprefix('Đường ')}",
            "Nếu mình đổi sang đi ô tô thì lộ trình có đỡ rủi ro hơn không?",
            "Nếu trời không mưa thì tuyến này đi thế nào?",
            "Quận 7 hiện tại có đang mưa không?",
        ]
        return clarify, prompts

    if code == "COMPUTE":
        clarify = (
            "Bạn có muốn xem thêm dữ liệu ngập quá khứ của các trục đường lân cận, "
            "hoặc thử đổi phương tiện / kịch bản mưa để so sánh độ an toàn không?"
        )
        prompts = [
            f"Đường {primary_road.removeprefix('Đường ')} có những điểm ngập lịch sử nào và nguyên nhân gì?",
            "Đổi sang xe ô tô để xem lại lộ trình này",
            "Nếu trời mưa lớn thì tuyến này thay đổi ra sao?",
            "Quận 7 hiện tại có đang mưa không?",
        ]
        return clarify, prompts

    if code == "CLARIFY":
        if origin and not destination:
            clarify = f"Mình đã ghi nhận điểm đi tại {origin}. Bạn muốn đi đến địa điểm nào ở Quận 7, Quận 8 hoặc Nhà Bè?"
            prompts = [
                "Đến ĐH Tôn Đức Thắng bằng xe tay ga",
                "Đến ĐH RMIT lúc trời mưa vừa",
                "Đến Crescent Mall Phú Mỹ Hưng",
                "Đến Bệnh viện FV Quận 7",
            ]
        elif destination and not origin:
            clarify = f"Bạn đang xuất phát từ đâu để đi tới {destination}, và bạn đi xe tay ga, xe số hay ô tô?"
            prompts = [
                "Mình đang ở Cầu Kênh Tẻ, đi xe tay ga",
                "Mình xuất phát từ Lotte Mart Quận 7, đi xe số",
                "Từ KDC Trung Sơn đi ô tô",
                "Từ Bến xe Quận 8 đi xe tay ga",
            ]
        else:
            clarify = (
                "Để tư vấn chính xác nhất, bạn cho mình biết thêm: Điểm xuất phát → Điểm đến, "
                "loại xe bạn đi (xe tay ga 15cm / xe số 25cm / ô tô 45cm) hoặc tuyến đường bạn muốn kiểm tra nhé."
            )
            prompts = [
                "Từ Cầu Kênh Tẻ đến RMIT đi xe tay ga lúc mưa vừa",
                "Đường Huỳnh Tấn Phát ngập thế nào? Cho xem dữ liệu và hình ảnh lịch sử",
                "Thời tiết hiện tại ở Quận 7 thế nào?",
                "Mình muốn báo một chỗ đang ngập, cần cung cấp gì?",
            ]
        return clarify, prompts

    if code == "FLOOD_HISTORY":
        clarify = (
            "Bạn đang chuẩn bị di chuyển qua đoạn đường này hay cần kiểm tra thêm khu vực khác? "
            "Mình có thể tìm giúp đường né điểm ngập trên hoặc kiểm tra mưa hiện tại cho bạn."
        )
        prompts = [
            "Từ Cầu Kênh Tẻ đến ĐH RMIT né đường ngập đi đường nào?",
            "Đường Trần Xuân Soạn ngập do mưa hay triều cường? Cho xem ảnh lịch sử",
            "Quận 8 có những điểm ngập trọng điểm nào?",
            "Thời tiết và lượng mưa hiện tại ở Quận 7 thế nào?",
        ]
        return clarify, prompts

    if code == "ROUTE_EXPLANATION":
        clarify = (
            "Bạn muốn mình thử tính lại lộ trình với loại xe khác (như ô tô gầm 45cm) "
            "hay xem thêm ảnh tư liệu điểm ngập trên tuyến ngắn nhất không?"
        )
        prompts = [
            f"Cho xem dữ liệu và hình ảnh ngập lịch sử trên đường {primary_road.removeprefix('Đường ')}",
            "Nếu mình đổi sang đi ô tô thì tuyến đường có thay đổi không?",
            "Chiều nay 17h30 đi đường Trần Xuân Soạn có ngập do triều cường không?",
            "Từ Cầu Kênh Tẻ đến ĐH RMIT đi xe tay ga, đường nào ít ngập?",
        ]
        return clarify, prompts

    if code == "TIDE_ADVISOR":
        clarify = (
            "Bạn đi bằng xe tay ga (15 cm), xe số (25 cm) hay ô tô (45 cm) và muốn xuất phát từ đâu đến đâu "
            "để mình tìm tuyến đường né khu vực ven kênh bị triều cường?"
        )
        prompts = [
            f"Cho xem dữ liệu và hình ảnh ngập lịch sử trên đường {primary_road.removeprefix('Đường ')}",
            "Từ Lotte Mart Quận 7 đến ĐH RMIT lúc mưa lớn đi đường nào ít ngập?",
            "Thời điểm nào trong ngày ở Quận 7 và Nhà Bè dễ gặp đỉnh triều cường gây ngập nhất?",
            "Thời tiết và lượng mưa hiện tại ở Quận 7 thế nào?",
        ]
        return clarify, prompts

    if code == "AREA_STATUS":
        area_label = area or "Quận 7"
        clarify = (
            f"Bạn có muốn xem thêm các điểm ngập lịch sử ở {area_label} kèm hình ảnh quá khứ, "
            "hoặc tìm lộ trình an toàn ngay với mức mưa hiện tại không?"
        )
        prompts = [
            f"{area_label} có những điểm ngập lịch sử nào và hình ảnh quá khứ ra sao?",
            "Từ Lotte Mart Q7 đến ĐH Tôn Đức Thắng đi đường nào ít ngập?",
            "Thời tiết ở Quận 8 hiện tại thế nào?",
            "Thời tiết ở Nhà Bè hiện tại thế nào?",
        ]
        return clarify, prompts

    if code == "REPORT":
        clarify = (
            "Cảm ơn bạn đã đóng góp thông tin. Hệ thống áp dụng đồng thuận cộng đồng (>= 3 báo cáo "
            "trong 60 phút) để cập nhật bản đồ. Bạn muốn kiểm tra lộ trình quanh khu vực này không?"
        )
        prompts = [
            "Từ Cầu Kênh Tẻ đến ĐH RMIT đường nào ít ngập?",
            "Hệ thống hiện đang theo dõi bao nhiêu điểm ngập?",
            "Quận 7 hiện tại có đang mưa không?",
            "Đường Huỳnh Tấn Phát hay ngập vào khung giờ nào?",
        ]
        return clarify, prompts

    if code == "HELP":
        return (
            "Bạn có thể gửi báo cáo theo mẫu kèm tên đường, tình trạng và độ sâu (cm), hoặc chọn gợi ý bên dưới:",
            [
                "Báo ngập: đường Huỳnh Tấn Phát đang ngập sâu 40cm",
                "Hệ thống hiện có bao nhiêu điểm ngập và lấy dữ liệu từ đâu?",
                "Từ Lotte Mart Q7 đến ĐH RMIT đi đường nào ít ngập?",
                "Thời tiết hiện tại ở Quận 7 thế nào?",
            ],
        )

    if code == "REFUSE":
        return (
            "Hiện trợ lý hỗ trợ tìm đường tránh ngập, xem dữ liệu ngập lịch sử và thời tiết trong Quận 7, Quận 8 và Nhà Bè.",
            [
                "Từ Cầu Kênh Tẻ đến RMIT đường nào ít ngập?",
                "Hệ thống có bao nhiêu điểm ngập ở Quận 7, Quận 8, Nhà Bè?",
                "Thời tiết Quận 7 hiện tại thế nào?",
                "Đường Lê Văn Lương Nhà Bè ngập như thế nào?",
            ],
        )

    return (
        "Mình có thể tìm đường né ngập theo từng loại xe, tra cứu điểm ngập + ảnh lịch sử, hoặc xem mưa tại Q7/Q8/Nhà Bè. Bạn muốn thử mục nào?",
        [
            "Từ Cầu Kênh Tẻ đến ĐH RMIT đi xe tay ga, đường nào ít ngập?",
            "Đường Huỳnh Tấn Phát ngập thế nào? Cho xem dữ liệu và hình ảnh lịch sử",
            "Thời tiết hiện tại ở Quận 7 thế nào?",
            "Mình muốn báo một chỗ đang ngập, cần cung cấp gì?",
        ],
    )
