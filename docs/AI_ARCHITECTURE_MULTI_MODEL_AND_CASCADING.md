# KIẾN TRÚC AI NÂNG CẤP: MULTI-MODEL CASCADING (GEMINI FLASH LITE & GROQ LLAMA 3.3)

> **Cập nhật 19/11/2026:** Các số liệu và tên model bên dưới là lịch sử thiết kế
> ngày 03/11, không phải cấu hình hay kết quả đo hiện tại. Chat tự do hiện dùng
> `src/ai/conversation_context.py`: Groq GPT-OSS 20B trước, Gemini Flash Lite
> nếu phản hồi lỗi hoặc không qua kiểm chứng, tối đa hai lượt trong 10 giây.
> AI chỉ phân loại ý định và bóc tách dữ kiện có chứng cứ từ lời người dùng;
> mã tất định xác minh địa điểm, số liệu và thực hiện định tuyến. Khi cả hai
> model không khả dụng hoặc không chắc chắn, chat hỏi lại hoặc báo lỗi rõ ràng;
> chỉ chế độ offline được chọn rõ ràng mới dùng quy tắc tĩnh để hiểu câu chat.
> Bộ đánh giá hiện tại nằm ở `tests/live_natural_chat_eval.py` với 100 lượt chat;
> chạy `python -m tests.live_natural_chat_eval --provider auto` để đo trực tiếp.

**Dự án:** FloodAware — AI-Powered Flood-Aware Route Assistant  
**Ngày hoàn thiện:** 03/11/2026  
**Tác giả:** FloodAware Core Team (Phan Đình Quốc & Phan Gia Huy)

---

## 1. NGUYÊN NHÂN GỐC CỦA TÌNH TRẠNG FALLBACK TĨNH TRƯỚC ĐÂY

Trước khi nâng cấp, hệ thống thường xuyên bị rơi vào chế độ **Fallback Tĩnh (Rule-based Regex)** do các nguyên nhân chính sau:

1. **Giới hạn Rate Limit khắt khe của Gemini 3.8 Flash:**
   - Trên tầng Free Tier của Google AI Studio, `gemini-3.8-flash` bị giới hạn nghiêm ngặt ở mức **5 Requests / Phút (5 RPM)**.
   - Mỗi lần người dùng nhấn tìm đường trên giao diện trước đây, hệ thống gửi **2 request liên tiếp**:
     - *Bước 2 (UNDERSTAND):* Gọi LLM để bóc tách thực thể (Điểm đi, Điểm đến, Mưa, Phương tiện).
     - *Bước 7 (RESPOND):* Gọi LLM để diễn đạt lời văn tiếng Việt tự nhiên.
   - Do đó, chỉ sau **2–3 lượt tìm kiếm**, hạn ngạch 5 RPM bị cạn kiệt, API trả về mã lỗi `HTTP 429 TooManyRequests`.
2. **Cơ chế xử lý lỗi thiếu tầng đệm (Single point of failure):**
   - Trước đây khi gặp lỗi `429` hoặc `Timeout`, hệ thống lập tức ngắt và chuyển thẳng xuống `StaticFallbackExtractor` mà không hề thử các mô hình AI khác có hạn ngạch cao hơn hoặc tốc độ nhanh hơn.
3. **Overhead của SDK cũ `google.generativeai`:**
   - SDK cũ đã bị Google thông báo dừng phát triển (`FutureWarning: All support for the google.generativeai package has ended`), thường xuyên gặp hiện tượng chờ kết nối gRPC kéo dài vượt timeout 10–15s.

---

## 2. GIẢI PHÁP TỔNG THỂ: KẾT HỢP PHƯƠNG ÁN A & B

Hệ thống đã triển khai đồng thời **Phương án A (Tối ưu hóa triệt để Gemini & Model Cascading)** và **Phương án B (Tích hợp song song Groq API / Llama 3.3 70B)** thông qua kiến trúc **Multi-Provider Cascading Engine** (`src/ai/llm_provider.py`).

```
                              [ User Query / Form Submit ]
                                            │
                                            ▼
                           [ src/ai/llm_provider.py ]
                             (Auto-Cascading Engine)
                                            │
        ┌───────────────────────────────────┼───────────────────────────────────┐
        │                                   │                                   │
        ▼                                   ▼                                   ▼
[ Tier 1: Groq Cloud ]             [ Tier 2: Gemini Lite ]             [ Tier 3: Gemini 3.8 ]
• Llama 3.3 70B (~300ms)           • 3.5 Flash Lite (~800ms)           • 3.8 Flash (~1.5s)
• 30 RPM, 14.400 RPD free          • Không bị bóp 5 RPM                • Dành cho suy luận sâu
        │ (Nếu lỗi / hết key)               │ (Nếu 429 / timeout)               │
        └───────────────────►───────────────┴───────────────────►───────────────┘
                                            │
                                            │ (Nếu toàn bộ LLM lỗi / Offline)
                                            ▼
                           [ Tier 4: Offline Fallback ]
                           • Regex tĩnh 100% tất định (0ms)
                           • Bảo toàn vận hành 24/7 không gián đoạn
```

---

## 3. CHI TIẾT KỸ THUẬT PHƯƠNG ÁN A: TỐI ƯU GEMINI & MODEL CASCADING

1. **Chuyển sang Gemini REST API v1beta thuần túy:**
   - Bỏ hoàn toàn overhead gRPC và thư viện cũ. Gọi trực tiếp endpoint `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`.
   - Sử dụng connection pooling `requests.Session()` giúp tái sử dụng TLS handshake, giảm thời gian phản hồi từ ~2.5s xuống chỉ còn **0.82s – 1.2s**.
2. **Kích hoạt `gemini-3.5-flash-lite` làm mô hình cốt lõi:**
   - Tốc độ sinh phản hồi đạt **~850ms**.
   - Hỗ trợ chuẩn `generationConfig: {"responseMimeType": "application/json"}` cho Bước 2.
3. **Tối ưu hóa triệt để Form Tìm đường (`known_intent` bypass):**
   - Khi người dùng nhập địa điểm và nhấn **"Tìm đường"** trên Form Sidebar, Điểm đi & Điểm đến đã được xác định 100%.
   - Hệ thống tạo trực tiếp `ExtractedIntent(extraction_source="form_direct")` và truyền thẳng vào `orchestrator.run(known_intent=...)`.
   - **Bước 2 (UNDERSTAND) tốn 0.0 ms và thực hiện 0 request LLM.**
   - Giảm **50% lượng API calls**, loại bỏ hoàn toàn nguy cơ vượt hạn ngạch 429 khi người dùng thao tác trên Form!

---

## 4. CHI TIẾT KỸ THUẬT PHƯƠNG ÁN B: TÍCH HỢP GROQ CLOUD LPU API

1. **Hạ tầng Groq Cloud LPU siêu thanh:**
   - Sử dụng `llama-3.3-70b-versatile` và `llama-3.1-8b-instant` qua giao thức OpenAI-compatible REST API (`https://api.groq.com/openai/v1/chat/completions`).
   - Độ trễ xử lý cực thấp: **~250ms – 350ms**.
   - Hạn ngạch miễn phí vượt trội: **30 RPM và 14.400 Requests/ngày**.
2. **Tùy chọn API Key linh hoạt:**
   - Người vận hành cấu hình `GROQ_API_KEY` hoặc `GEMINI_API_KEY` trong môi trường máy chủ; người dùng Web không nhập API key.
   - Nếu chưa có key, hệ thống tự động nhận diện và cascade sang Gemini 3.5 Flash Lite mượt mà mà không báo lỗi.
3. **Bộ chuyển đổi Mô hình (Model Switcher) trực quan trên UI:**
   - Cung cấp danh mục mô hình đầy đủ:
     - `🔄 Tự động (Auto-Cascade: Groq ➔ Gemini Flash Lite ➔ Gemini 3.8)` *(Mặc định)*
     - `✦ Gemini: 3.5 Flash Lite (Siêu tốc ~0.8s • Khuyên dùng)`
     - `✦ Gemini: 3.8 Flash (Chất lượng cao nhất • 5 RPM)`
     - `✦ Gemini: Flash Lite Latest (~0.8s)`
     - `⚡ Groq: Llama 3.3 70B (Siêu thanh ~0.3s • 30 RPM)`
     - `⚡ Groq: Llama 3.1 8B (Tốc độ tối đa ~0.2s)`
     - `🛡️ Offline Fallback (Regex tĩnh 0ms)`
4. **Dynamic Response Badge & Latency:**
   - Mỗi câu trả lời của Trợ lý AI đều gắn kèm badge thông tin thực tế:
     - `⚡ Groq Llama 3.3 70B • 290ms`
     - `✦ Gemini 3.5 Flash Lite • 820ms`
     - `✦ Gemini 3.8 Flash • 1.4s`
     - `🛡️ Offline Fallback • 0ms`

---

## 5. BẢNG SO SÁNH HIỆU NĂNG THỰC TẾ

| Tiêu chí | Trước khi nâng cấp | Sau khi nâng cấp (Gemini Lite) | Sau khi nâng cấp (Groq Llama 3.3) |
|---|---|---|---|
| **Mô hình chính** | `gemini-3.8-flash` | `gemini-3.5-flash-lite` | `llama-3.3-70b-versatile` |
| **Độ trễ phản hồi chat** | 2.5s – 4.0s (hoặc timeout) | **0.8s – 1.4s** | **0.25s – 0.38s** |
| **Hạn ngạch Free Tier** | 5 RPM | Không bị nghẽn 5 RPM | **30 RPM (14.400 RPD)** |
| **Tỷ lệ Fallback tĩnh khi tìm đường** | ~80% sau 3 lần click | **< 2% (chỉ khi mất mạng)** | **0%** |
| **Số LLM Call khi bấm nút Form** | 2 calls / click | **1 call / click (-50%)** | **1 call / click (-50%)** |
| **Thời gian Bước 2 (Form)** | ~1.500 ms | **0.0 ms** | **0.0 ms** |
| **Tự động chuyển tầng (Cascade)** | ❌ Không có | ✅ Có (3 tầng dự phòng) | ✅ Có (3 tầng dự phòng) |

---

## 6. KẾT QUẢ KIỂM THỬ (AUTOMATED TESTS)

- Đã tạo mới file kiểm thử: `tests/test_llm_provider.py`.
- Tổng số test kiểm thử tự động của toàn bộ dự án: **79/79 PASSED (100%)**.
- Thời gian chạy toàn bộ test suite: **~3.93 giây**.

