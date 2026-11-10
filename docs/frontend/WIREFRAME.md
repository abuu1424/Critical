# Wireframe giao diện Streamlit (bản gọn, 10/11/2026)

Cột trái để **nhập**, cột phải để **xem kết quả**. Trên điện thoại hai cột xếp chồng (phần nhập lên trước).

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Trợ lý tìm đường tránh ngập                               ● Dữ liệu minh họa │
│ Quận 7 và huyện Nhà Bè, TP.HCM                                               │
├────────────────────────┬─────────────────────────────────────────────────────┤
│ ┌────────────────────┐ │ ┌─────────────────────────────────────────────────┐ │
│ │ Câu hỏi [ … ]      │ │ │ (Cảnh báo)                                      │ │
│ │ Phương tiện        │ │ │ Câu trả lời của trợ lý …                         │ │
│ │ [Xe ga|Xe số|Ô tô] │ │ │ ! cảnh báo (nếu có)                              │ │
│ │ Mức mưa  Giờ đi    │ │ │ ─────────────────────────────────────────────── │ │
│ │ [Mưa to▾] [13:00]  │ │ │ +275 m         0 cm             −100%           │ │
│ │ [   Tìm đường    ] │ │ │ đi thêm        ngập sâu nhất    rủi ro ngập     │ │
│ └────────────────────┘ │ └─────────────────────────────────────────────────┘ │
│ Thử nhanh              │  Bản đồ | Mặt cắt dọc | Chi tiết                    │
│ (Khô ráo)(Mưa lớn)     │  chú giải: --- ngắn nhất  ── an toàn  ● điểm ngập    │
│ (Mưa + triều)          │ ┌─────────────────────────────────────────────────┐ │
│                        │ │   nội dung tab đang chọn                         │ │
│                        │ └─────────────────────────────────────────────────┘ │
│                        │  Sau chuyến đi, đường thực tế thế nào?              │
│                        │  (Khô ráo) (Ngập nửa bánh) (Ngập chết máy)          │
├────────────────────────┴─────────────────────────────────────────────────────┤
│ Lưu ý: kết quả là ước lượng rủi ro, không cam kết hoàn toàn không ngập.        │
└──────────────────────────────────────────────────────────────────────────────┘
```

## Hiển thị theo nhánh Router

| Nhánh | Thẻ kết quả | Bên dưới thẻ |
|---|---|---|
| COMPUTE | viền xanh dương, câu trả lời + 3 chỉ số | 3 tab + phản hồi |
| WARN | viền vàng, tiêu đề "Cảnh báo", danh sách cảnh báo + 3 chỉ số | 3 tab + phản hồi |
| CLARIFY | viền xanh dương, "Cần thêm thông tin" | bản đồ khu vực (và điểm đã biết) |
| REFUSE | viền xám, "Ngoài phạm vi hỗ trợ" | bản đồ khu vực |
| REPORT | viền xanh lá, "Đã ghi nhận báo cáo ngập" | bản đồ khu vực |

## Quy ước

- Đỏ nét đứt = tuyến ngắn nhất; xanh lá nét liền = tuyến an toàn; xanh dương = nước.
- Điểm ngập: vàng = dưới ngưỡng xe, đỏ = vượt ngưỡng xe.
- Mặt cắt: vạch đỏ liền = mực nước dự báo; vạch đỏ chấm = ngưỡng ngập của xe.
- Đơn vị: m cho quãng đường và cao độ, cm cho độ sâu nước, phút cho thời gian.
