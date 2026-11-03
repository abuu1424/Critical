# Wireframe giao diện Streamlit

Bố cục 2 cột trên màn hình rộng; trên điện thoại hai cột xếp chồng (cột điều khiển lên trước).

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Trợ lý tìm đường tránh ngập                       [Dữ liệu minh họa / Pipeline] │
│ Quận 7 và huyện Nhà Bè, TP.HCM …                                              │
├───────────────────────────┬──────────────────────────────────────────────────┤
│ Hỏi đường                 │ ▌Câu trả lời của trợ lý (AI)                       │
│ ┌───────────────────────┐ │ ┌ Cảnh báo / Cần thêm thông tin / Ngoài phạm vi ┐ │
│ │ Câu hỏi [ … ]         │ │ └───────────────────────────────────────────────┘ │
│ │ Phương tiện [ga|số|ôtô]│ │ ┌────────┬────────┬────────┬───────────────┐     │
│ │ Mức mưa  ○───────●    │ │ │ +275 m │ +1.0 ph│ 86%    │ 4 / 32 cm     │ KPI │
│ │ Giờ xuất phát [13:00] │ │ └────────┴────────┴────────┴───────────────┘     │
│ │ [     Tìm đường     ] │ │ ┌───────────────────────────────────────────────┐ │
│ └───────────────────────┘ │ │                                               │ │
│ Kịch bản demo             │ │   Bản đồ Folium                               │ │
│ [ Trời khô ráo         ]  │ │   – ranh giới khu vực (nét đứt)               │ │
│ [ Mưa lớn              ]  │ │   – P_short đỏ nét đứt, P_safe xanh lá        │ │
│ [ Mưa lớn + triều cường]  │ │   – vòng tròn rốn ngập, nhãn Đi / Đến         │ │
│                           │ └───────────────────────────────────────────────┘ │
│ ┌ Thước đo nước ────────┐ │ Mặt cắt dọc hai tuyến                             │
│ │  32 cm      4 cm      │ │ ┌───────────────────────────────────────────────┐ │
│ │ ┃▓▓▓┃     ┃   ┃       │ │ │ cao độ ▲   ╲__/  vùng nước tô xanh            │ │
│ │ ┃---┃ ngưỡng ┃---┃     │ │ │ ───────── mực nước dự báo (đỏ)               │ │
│ │ ┃███┃     ┃▁▁▁┃       │ │ │ ·········  ngưỡng ngập của xe                 │ │
│ └───────────────────────┘ │ │            quãng đường (m) ►                  │ │
│ Sau chuyến đi …           │ └───────────────────────────────────────────────┘ │
│ [ Khô ráo ]               │ ▸ Chi tiết hai tuyến (bảng, triều, độ trễ)        │
│ [ Ngập nửa bánh ]         │                                                   │
│ [ Ngập chết máy ]         │                                                   │
├───────────────────────────┴──────────────────────────────────────────────────┤
│ Lưu ý: kết quả là ước lượng rủi ro, không cam kết hoàn toàn không ngập.        │
└──────────────────────────────────────────────────────────────────────────────┘
```

## Hiển thị theo nhánh Router

| Nhánh | Hiển thị |
|---|---|
| COMPUTE | Câu trả lời + KPI + bản đồ 2 tuyến + mặt cắt + thước đo nước + nút phản hồi |
| WARN | Như COMPUTE, thêm khối vàng liệt kê cảnh báo (nới lỏng, triều cao…) |
| CLARIFY | Khối xanh nhạt hỏi lại điểm còn thiếu; bản đồ chỉ hiện khu vực (và điểm đã biết) |
| REFUSE | Khối xám giải thích ngoài phạm vi; bản đồ khu vực |
| REPORT | Khối xanh lá xác nhận đã ghi nhận báo cáo ngập |

## Quy ước

- Đỏ = tuyến ngắn nhất (nét đứt); xanh lá = tuyến an toàn (nét liền); xanh dương = nước.
- Vạch đỏ liền = mực nước dự báo; vạch đỏ chấm = cao độ mà dưới đó nước sâu quá ngưỡng xe.
- Đơn vị: m cho quãng đường và cao độ, cm cho độ sâu nước, phút cho thời gian.
