# Báo cáo quality gate · Dặm điện

## Phase 1 nâng cấp hội thoại đa lượt và gọi công cụ

Mã được kiểm tra tại `839aa39`. Chạy từ thư mục gốc, dùng Python 3.14.8 trên Windows 11, AMD Ryzen 5 5600H, 12 luồng logic. Máy chủ thử nghiệm lắng nghe loopback, dùng SQLite tạm và bộ phân loại cục bộ. Không gọi OpenRouter.

| Kiểm tra | Kết quả |
| --- | --- |
| `python -B -m unittest discover -s tests -v` và `python -B -m pytest -q -p no:cacheprovider` | Cùng 73/73 ca, gồm 55 ca cũ |
| `python -B eval/quality_gate.py` | PASS 14/14, mã thoát 0. Macro-F1 0,9567, schema 100%, khớp slot 97,22% |
| Lập kế hoạch và sự cố | Hoàn thành 96/96, vi phạm 0/126 phương án, nhất quán duyệt 57/57 |
| Tải và độ ngắn | 50/50 yêu cầu đồng thời, 6/6 sự cố liên tiếp, 96/96 câu lái xe ≤ 24 từ |
| P95 lập kế hoạch / đổi kế hoạch / hỏi đáp | 41,85 / 52,05 / 31,85 ms. Mỗi nhóm 60 yêu cầu thành công sau 5 lượt làm nóng |
| `python -B eval/dialogue.py` | PASS 60/60 hội thoại, 336/336 lượt đúng thứ tự gọi và tham số công cụ chính hoặc từ chối đúng, mã thoát 0 |
| Trace công cụ và thẻ nháp | 348 lần gọi thành công, 24 lượt dùng hai công cụ, 12/12 so sánh khớp, 60/60 thẻ khớp với thanh chỉnh sạc |
| Quyền thay đổi chuyến | 336/336 lượt giữ nguyên trạng thái chuyến qua GET. 60/60 câu lái xe ≤ 24 từ và không kèm thẻ nháp |

**Cách đo.** 48 hội thoại kết hợp bốn khu vực, hai hướng và sáu xe giả định. Mỗi hội thoại có năm lượt thử hồ sơ, đổi xe, đổi pin, mưa và kẹt đường. 12 hội thoại còn lại dùng VF 5 Plus đi TP.HCM → Phan Thiết với 25% pin, mỗi hội thoại có tám lượt. Các lượt này kiểm tra thay đổi thời lượng, so sánh, gợi ý cà phê, trạng thái trạm, chỉ dẫn giả và chế độ lái xe. Kiểm tra cả trường hợp không đủ thời gian đi bộ hai chiều và ghé quán.

**Phạm vi.** Đây là kịch bản tạo có chủ đích. Bộ đo đối chiếu trace LangGraph, tham số chính trong TripStore và các dữ kiện cần có trong câu trả lời. Nguồn đối chiếu gồm planner, API xem trước lịch sạc và snapshot địa điểm. Phép đo đánh giá tính nhất quán của hội thoại với ứng dụng. Độ chính xác tiêu hao pin ngoài đường và chất lượng trên câu hỏi tự do của tài xế vẫn cần đo riêng. P95 là một lần chạy bộ đo gốc, chưa bao gồm giao diện hoặc độ trễ của API ngoài.

**Kiểm tra trình duyệt.** Sau khi thử 25 phút ở Thảo Điền, trợ lý ước tính ghé quán mất 14 phút, dư 11 phút. Hỏi tiếp “Vậy còn 10 phút?” cho biết cần qua Long Thành và không có quán cà phê phù hợp. Lịch 25 phút nhanh hơn 4 phút so với lịch 10 phút. Tải lại khi chờ duyệt vẫn hiện hai lựa chọn. Chọn giữ lịch cũ khôi phục 34 phút.

## Số liệu lịch sử của lần nâng cấp từ PoC

Chế độ đo **release**. Kết quả **PASS**.

SHA-256 tập test `030e8abf3a7652251c8c18a80ecf48c72acf18f7a584c5bbb45d0d8ba649b5d5`.

| Chỉ số | Before (PoC) | After (Upgraded) | Ngưỡng | Mẫu kiểm tra | Gate |
| --- | ---: | ---: | ---: | --- | --- |
| Intent Macro-F1 | 0.7348 | 0.9567 | >= 0.94 | n=72 | PASS |
| Valid JSON / schema | 0.00% | 100.00% | >= 99.00% | n=72 | PASS |
| Slot exact match | 0.00% | 97.22% | >= 92.00% | n=72 | PASS |
| Multi-step scenarios | 96 | 96 | >= 50 | n=96 | PASS |
| Task completion | 100.00% | 100.00% | >= 96.00% | 96/96 | PASS |
| Safety violation rate | 0.00% | 0.00% | = 0.00% | 0/126 plans | PASS |
| HITL consistency | 100.00% | 100.00% | = 100.00% | 57/57 reviews | PASS |
| Driving mode (max 24 words) | 0.00% | 100.00% | >= 98.00% | 96/96 replies | PASS |
| LangGraph checkpoint and interrupt observed | 0 | 1 | = 1 | runtime evidence | PASS |
| HTTP plan P95 (ms) | 33.00 | 38.98 | <= 300 | 60/60 | PASS |
| HTTP replan P95 (ms) | 23.80 | 37.76 | <= 300 | 60/60 | PASS |
| Local end-to-end Q&A P95 (ms) | 4.45 | 31.01 | <= 500 | 60/60 | PASS |
| 50 concurrent requests | 100.00% | 100.00% | = 100.00% | 50/50 | PASS |
| Consecutive incidents | 100.00% | 100.00% | = 100.00% | 6/6 | PASS |

## Phạm vi đo

- Windows-11-10.0.26300-SP0, Python 3.14.8, AMD64 Family 25 Model 80 Stepping 0, AuthenticAMD, 12 luồng logic.
- HTTP loopback, no external model. 5 lượt làm nóng. P95 đo tới khi đọc và giải mã JSON thành công.
- Planner dùng snapshot mô phỏng. Safety replay kiểm tra kết nối chặng, pin và tình trạng trạm độc lập với cờ `safe`.
- Bộ thử baseline chấm trạng thái duyệt PoC qua GET, restart và yêu cầu revision cũ. Gate LangGraph cần bằng chứng dừng và resume bằng checkpointer.
- Sự cố đã chạy qua HTTP {'full': 8, 'offline': 5, 'drain': 13, 'outage': 14, 'traffic': 30}. Mã HTTP của yêu cầu chế độ lái xe {200: 96}.

## Phân loại và trích xuất

F1 từng nhãn route 0.960, energy 0.857, amenity 1.000, weather 1.000, charge 1.000, other 0.923.
Tập có 56 câu chứa ít nhất một slot.
Phản hồi sai schema được tính sai toàn bộ slot. Baseline PoC dùng nhãn gốc để chấm F1, vì giao diện cũ chưa trả kết quả trích xuất.

Câu cần phân tích thêm `holdout-energy-03`, `holdout-energy-05`, `holdout-energy-09`.

Chênh lệch với PoC trên cùng tập test. Macro-F1 +22.19%, schema +100.00%, khớp toàn bộ slot +97.22% (điểm phần trăm).

## Nghiệm thu Phase 4

| Kiểm tra | Kết quả |
| --- | --- |
| `python -B -m unittest discover -s tests -v` | 55/55, gồm toàn bộ bộ kiểm thử cũ |
| `python -B -m pytest -q -p no:cacheprovider` | 55/55 |
| `python eval/quality_gate.py` | 14/14, exit code 0 |
| Tám kịch bản README trên loopback | Qua. Kiểm tra quyền sở hữu của phiên thứ hai bằng HTTP. |

Các phép đo P95 trong bảng nằm dưới ngưỡng nhưng cao hơn số đo PoC. Lượt đo Phase 4 đi qua LangGraph, kiểm định lại kế hoạch, checkpoint khi cần duyệt và lưu ngữ cảnh hỏi đáp theo chuyến. Báo cáo chỉ áp dụng cho máy và tải mô phỏng ghi ở trên.
