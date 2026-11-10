# Quốc: chạy demo và trả lời phản biện

## Khởi động demo

1. Dùng Python 3.10+ và cài `python -m pip install -r requirements.txt -r requirements-dev.txt` trong môi trường ảo.
2. Nếu dùng dữ liệu thật, chuẩn bị `data/processed/flood_route.db` và graph OSM đã xử lý đúng phiên bản. Kiểm tra nguồn gốc và ngày dữ liệu trước khi thuyết trình. Không tạo hoặc sửa DB từ bản sao thật chỉ để chạy test.
3. Chạy kiểm thử offline với `COVERAGE_FILE` trỏ tới thư mục tạm rồi gọi `python -m pytest tests -q --cov=src/deterministic --cov-branch --cov-report=json:<đường_dẫn_tạm>/coverage.json`. Gọi tiếp `python scripts/check_deterministic_coverage.py <đường_dẫn_tạm>/coverage.json`. Bộ test không dùng API key hoặc mạng, SQLite và HTML được ghi vào thư mục tạm.
4. Chạy `streamlit run app.py`. Có thể bỏ API key để dùng fallback quy tắc cho trích xuất. Demo một câu hỏi đường, một báo ngập có số, một báo ngập thiếu vị trí và một đường không đạt ngưỡng mô hình.
5. Đối chiếu trên giao diện: tuyến đạt ngưỡng có xác nhận VERIFY; tuyến tham khảo có màu cam, không có nhãn khuyến nghị/chỉ dẫn từng chặng; câu báo ngập chỉ nói “đã lưu” sau khi SQLite trả biên nhận.

## 13 câu hỏi phản biện

1. **AI được làm gì?** Trích xuất intent và chọn câu hội thoại chung trong tập mẫu đã kiểm tra; tìm đường, cảnh báo và số liệu dùng thuật toán/template. Bằng chứng: `src/ai/intent_extractor.py`, `src/ai/response_generator.py`. Giới hạn: từ ngữ đầu vào vẫn có thể gây lỗi nhận diện.
2. **Mất API thì sao?** Extractor chuyển sang regex, test offline không gọi mạng. Bằng chứng: `src/ai/fallback_rules.py`, `tests/test_ai_pipeline.py`. Giới hạn: regex chỉ bao phủ từ khóa và địa danh hỗ trợ.
3. **Schema ngăn dữ liệu sai ra sao?** Boolean chỉ nhận true/false, enum và độ sâu 0–200 cm được kiểm tra; alias khác nhau bị từ chối. Bằng chứng: `src/schemas/pipeline_schemas.py`, `tests/test_quoc_quality_contract.py`. Giới hạn: số hợp lệ về mặt kiểu vẫn có thể là tin báo sai.
4. **15/25/45 cm nghĩa là gì?** Đây là ngưỡng mô hình theo loại xe dùng để lọc cạnh, chưa phải thông số lội nước đã thử nghiệm. Bằng chứng: `VehicleType.safe_clearance_m`. Giới hạn: không bảo đảm an toàn ngoài đường.
5. **Độ trũng có phải độ sâu nước?** Không. Ước lượng nước còn dùng mưa/triều và ưu tiên số đo nếu có. Bằng chứng: `src/deterministic/route_verifier.py`. Giới hạn: dữ liệu thiếu dẫn tới `unverified`.
6. **Sai số DEM xử lý thế nào?** Không dùng riêng DEM để cam kết an toàn; báo cáo provenance và giới hạn mô hình. Bằng chứng: `ComputationResult.data_provenance_summary`. Giới hạn: chưa có nghiên cứu sai số tại mọi đoạn đường.
7. **Vì sao β=4,5?** Giá trị mặc định hiện tại và các ứng viên hiệu chỉnh có trong code; chưa có bằng chứng rằng nó tối ưu trên 100 tuyến thực tế. Bằng chứng: `src/deterministic/pathfinder.py`. Giới hạn: cần dataset độc lập để hiệu chỉnh.
8. **α=0,35 làm gì?** Code dùng EWMA để cập nhật phản hồi trên graph. Bằng chứng: `apply_community_feedback_to_graph`. Giới hạn: không có bằng chứng đây là hệ số tối ưu thực địa.
9. **Ba báo cáo đã chắc chắn đúng?** SQLite dùng ngưỡng đồng thuận 3; nó giảm tác động báo đơn lẻ nhưng không chứng minh độ sâu thật. Bằng chứng: `src/database/db_manager.py`. Giới hạn: cần định danh người báo và chống báo lặp để kiểm định độc lập.
10. **Không có tuyến đạt ngưỡng?** Hiển thị tuyến màu cam chỉ để tham khảo, WARN, không có chỉ dẫn từng chặng. Bằng chứng: `route_status`, `route_verification`, test verifier/UI. Giới hạn: không dùng tuyến đó như đề xuất đi lại.
11. **Tính tất định là gì?** Cùng intent chuẩn hóa, snapshot graph và tham số thì lõi cho cùng kết quả. Bằng chứng: test tích hợp offline. Giới hạn: LLM có thể trích xuất khác nếu đầu vào/phiên bản mô hình khác.
12. **Đã chống mọi prompt injection?** Chưa. Guardrail chặn corpus đã kiểm tra trước provider và lọc rò rỉ secret; có test false positive. Bằng chứng: `src/ai/guardrails.py`, `tests/test_security_prompt_injection.py`. Giới hạn: regex không chứng minh bao phủ mọi kiểu tấn công.
13. **Benchmark và coverage nói lên gì?** Benchmark chỉ đo phạm vi thuật toán được chạy trong môi trường cụ thể; coverage đo dòng/nhánh đã thực thi, không đo độ đúng thủy văn. Bằng chứng: `scripts/check_deterministic_coverage.py` và log pytest. Giới hạn: cần ghi máy, dữ liệu, ngày chạy khi công bố latency.
