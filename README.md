# Dặm điện

Trợ lý lập kế hoạch sạc cho tài xế xe điện. Chọn khu vực, điểm đi, điểm đến, một trong sáu mẫu xe VF 3/5/6/7/8/9, mức pin và thời tiết. Bản đồ hỗ trợ 100 cặp điểm có hướng trong bốn khu vực TP.HCM – Phan Thiết, TP.HCM – Vũng Tàu, TP.HCM – Cần Thơ và Đà Nẵng – Hội An. LangGraph kiểm tra dự phòng pin 10%, tính lại khi có sự cố và chờ tài xế duyệt. SQLite giữ phương án chờ duyệt khi tải lại trang hoặc khởi động lại máy chủ. Hỏi đáp trong **Chế độ lái xe** dùng tối đa 24 từ.

## Phase 6 · Đánh giá AI và bảo mật

[Hướng dẫn chạy và đọc báo cáo](docs/phase6.md) · [Quy trình CI](.github/workflows/review.yml)

Chạy `python -B eval/phase6_gate.py` trong môi trường kiểm thử. Báo cáo nằm tại `.local/phase6/report.json`. Thêm `--postgres` sau khi cấu hình kho kiểm thử để kiểm tra quyền truy cập trên cả hai hệ quản trị.

## Kiểm duyệt Phase 5 trên máy

**[Mở Dặm điện](http://127.0.0.1:8765)** · [Vận hành và phục hồi](docs/production.md) · [Phiên bản MLflow](docs/model_registry.md) · [Kết quả đo](docs/eval_report.md)

Dùng Docker Compose v2 trở lên và Python 3.14. Nếu đã mở máy chủ SQLite bên dưới, hãy dừng máy chủ đó để giải phóng cổng 8765.

```sh
python scripts/prepare_local.py
docker compose --env-file .local/phase5/runtime.env -f compose.yaml -f compose.observe.yaml build api
docker compose --env-file .local/phase5/runtime.env -f compose.yaml -f compose.observe.yaml up -d --wait
```

FastAPI và giao diện dùng cùng địa chỉ. PostgreSQL lưu các chuyến mới trong volume riêng. Muốn xem lại chuyến SQLite thì mở đúng máy chủ cũ. Cả hai dùng chung planner. Compose chỉ xuất cổng trên loopback, không bật OpenRouter và chỉ đọc trọng số tra cứu đã có trên máy.

Thử tạo chuyến VF 5 với 25% pin từ TP.HCM đến Phan Thiết. Mô phỏng kẹt xe, tải lại trang rồi duyệt phương án mới. Hỏi lần lượt “VF 8 Eco sạc DC tối đa bao nhiêu kW?” và “Còn VF 8 Comfort?”. Chỉ câu đầu có nguồn tương ứng trong kho hiện tại. Với Comfort hoặc thế hệ mới, chatbot báo thiếu tài liệu.

## Chạy bản SQLite gọn nhẹ

Tại thư mục dự án, dùng Python **3.11+** và cài các phụ thuộc vào môi trường cục bộ.

```powershell
python -m venv .local/agent-venv
.\.local\agent-venv\Scripts\Activate.ps1
python -m pip --cache-dir .local/pip-cache install -r requirements.txt
python -B -m src.server
```

Mở **http://127.0.0.1:8765**. Dừng bằng Ctrl+C. Muốn dùng cổng khác, thêm `--port 8766`. `TripStore` lưu chuyến trong `.local/main.sqlite3` và LangGraph lưu checkpoint trong `.local/main.graph.sqlite3`. Giữ cùng địa chỉ và phiên trình duyệt để mở lại chuyến. Máy chủ lắng nghe loopback.

Để bật phân loại bổ sung bằng NVIDIA, sao chép `.env.example` thành `.env`, điền `OPENROUTER_API_KEY` rồi khởi động lại server. Cấu hình dùng `nvidia/nemotron-3.5-lightning:free`. Khi thiếu khóa hoặc dịch vụ gián đoạn, chatbot dùng bộ phân loại cục bộ. [Cách giới hạn dữ liệu gửi đi](docs/model.md)

## Tra tài liệu xe và xem nguồn

Chọn xe và bấm **Xe này sạc DC tối đa bao nhiêu kW?**. Khi đã lập chuyến, thử hỏi “VF 8 sạc AC và DC tối đa bao nhiêu?”, “Còn VF 9?”, “Nguồn đâu?”. Bên dưới câu trả lời có liên kết và tên mục trong tài liệu hãng. Nếu chưa có số liệu, chatbot nêu rõ phần còn thiếu. Bật chế độ lái xe để ẩn đường dẫn và rút gọn câu trả lời.

Bản cơ bản dùng BM25. Để chạy thêm BGE-M3, Qdrant và BGE-reranker trên CPU, dùng môi trường ảo ở trên với Python 3.12+ và tải một lần khoảng 1,17 GB. Dừng server trước khi kiểm thử để tránh nạp trùng mô hình.

```powershell
python -m pip --cache-dir .local/pip-cache install -r requirements-manuals.txt
python -B scripts/verify_manuals.py
python -B scripts/fetch_manual_models.py
python -B scripts/build_manual_index.py
python -B eval/manual_gate.py
python -B -m src.server --offline --slot phase4-review
```

Mở [bản local](http://127.0.0.1:8765/). `--offline` tắt OpenRouter. [Xem nguồn, cách cập nhật và giới hạn tra cứu](docs/manuals.md).

## Thử so sánh mức dự phòng

Chọn **TP.HCM → Phan Thiết**, **VF 5 Plus**, pin **58%**, trời khô, 100 km/h và 25 °C. Lập kế hoạch, rồi bấm **So sánh lịch sạc** dưới thông tin chuyến.

| Lịch | Trạm đầu | Tổng thời gian | Số lần dưới 10% pin trong 61 mô phỏng |
| --- | --- | ---: | ---: |
| Nhanh | Long Khánh | 208,9 phút | 16 |
| Cân bằng | Long Thành | 215,9 phút | 10 |
| Thận trọng | Long Thành | 233,9 phút | 2 |

Chọn **Xem lịch Cân bằng**, thử tải lại trang rồi duyệt hoặc giữ lịch cũ. Chatbot hỗ trợ “So sánh rủi ro thiếu pin” và câu tiếp nối “Vậy còn phương án thận trọng?”. Chatbot chỉ đọc kết quả. Để tránh gây phân tâm, bảng so sánh được ẩn trong chế độ lái xe.

Mỗi mô phỏng dùng một sai số đo trên các đoạn chạy của BMW i3. Số lần dưới ngưỡng cho biết độ nhạy của lịch với bộ sai số đó. Chưa có dữ liệu để quy đổi sang xác suất ngoài đường của VinFast. [Cách đọc kết quả và chạy lại](docs/risk.md).

## Thử dự báo tiêu hao cao tốc

Chọn **TP.HCM → Phan Thiết**, **VF 5 Plus**, pin **58%**, trời khô và **25 °C**. Trong **Mô phỏng cao tốc**, đổi từ **100** lên **120 km/h**. Với 85,9 km cao tốc trong dữ liệu đường, ước tính tăng từ **14,8** lên **18,4 kWh**. Tầm đi quy đổi của cả tuyến tới ngưỡng dự phòng giảm từ 98 xuống 89 km.

Lập hành trình rồi hỏi **“So sánh 90 và 120 km/h trên cao tốc”** và **“Thế còn 110?”**. Trợ lý chỉ xét phần cao tốc còn lại. Hỏi thử không thay đổi lịch đã lập. Đặt lại **100 km/h, 25 °C** trước khi thử các ví dụ bên dưới.

Mô hình chạy tại máy. Ảnh hưởng của tốc độ và nhiệt độ được học từ BMW i3 rồi quy đổi theo hồ sơ xe. Dự báo trên VinFast ở Việt Nam vẫn cần kiểm chứng thực địa. Lịch sạc giữ mức tiêu hao gốc làm ngưỡng tối thiểu. [Xem cách huấn luyện, sai số và giới hạn](docs/energy.md).

## Thử hội thoại nhiều lượt

Chọn **TP.HCM → Phan Thiết**, **VF 5 Plus**, **25% pin** và **Trời khô**, rồi lập kế hoạch. Gửi lần lượt ba câu dưới đây trong cùng chuyến.

| Bạn hỏi | Dữ kiện cần kiểm tra trên bản mô phỏng |
| --- | --- |
| Nếu sạc ở Thảo Điền 10 phút thì có đủ pin đến Long Khánh không? | Đi thẳng sẽ xuống dưới 10%. Phương án thay thế ghé Long Thành với 12,4% pin. |
| Thế còn 25 phút? | Rời Thảo Điền với 59,6%, đến Long Khánh còn 15,9%. |
| Phương án nào nhanh hơn? | Sạc 25 phút giúp đến đích sớm hơn 4 phút so với phương án 10 phút có thêm điểm dừng. |

Bấm **Xem và duyệt** để máy chủ kiểm tra lại, sau đó chọn **Dùng phương án mới** hoặc **Giữ kế hoạch cũ**. Tin nhắn không thể tự xác nhận thay tài xế. Có thể tải lại trang trong lúc chờ duyệt.

Thử thêm “Sạc 25 phút ở Thảo Điền thì ghé cà phê kịp không?”. Trợ lý kiểm tra dự phòng pin trước, sau đó tính thời gian đi bộ hai chiều và thời gian ghé quán. Khi lái xe, ứng dụng ưu tiên thông tin chặng tiếp theo và ẩn thẻ chỉnh lịch.

Ứng dụng lưu tối đa sáu lượt ngữ cảnh có cấu trúc theo chuyến. Tải lại trang sẽ xóa phần văn bản hội thoại trên màn hình. Máy chủ vẫn hiểu câu tiếp nối trong cùng phiên và cùng phiên bản chuyến.

## Kịch bản kiểm duyệt khoảng hai phút

1. Chọn **TP.HCM – Phan Thiết**, VF 6 Eco, pin **58%** và **Trời khô**. Xem tầm đi tới khi còn 10% pin. Đổi sang VF 5 Plus để so sánh rồi bấm **Lập kế hoạch sạc**.
2. Trong **Mô phỏng diễn biến chuyến đi**, chọn **Trạm đầy**. Xem trạm thay thế, tải lại trang, sau đó bấm **Dùng phương án mới**. Tiến từng chặng đến đích.
3. Tạo chuyến mới. Thử **Pin tụt nhanh**, **Kẹt đường**, **Trạm hỏng** hoặc **Mất kết nối trạm**. Khi không đủ dự phòng, hệ thống dừng. Sau sự cố, tài xế có thể chọn **Dừng hành trình**.
4. Hỏi “Pin còn bao nhiêu?”, “Tổng thời gian chờ và sạc?” hoặc “Trong lúc sạc làm gì?” rồi thử **Chế độ lái xe** để xem thông tin ngắn. Dùng cửa sổ riêng tư để kiểm tra việc tách phiên.
5. Đổi sang khu vực TP.HCM – Vũng Tàu, lập chuyến chiều đi hoặc chiều về. Chọn trạm Bà Rịa trên bản đồ và lọc **Ăn uống**, **Vui chơi** hoặc **Nghỉ ngơi**. Tên địa điểm, quãng đường đi bộ ước tính và thời gian ghé giúp đánh giá khả năng quay lại kịp giờ.
6. Chọn **TP.HCM – Phan Thiết**, VF 5 Plus, pin **25%**. Kéo lần sạc Thảo Điền từ 34 xuống **10 phút** và xem trạm kế tiếp, pin đến trạm, thời gian tới đích và số phút dư để ghé tiện ích. Bấm **Xem phương án mới**, thử **Giữ kế hoạch cũ**, rồi thử lại và chọn **Dùng phương án mới**.
7. Chọn **TP.HCM – Cần Thơ**, đi từ Chợ Bến Thành đến Chợ Cần Thơ. Xem các trạm giả lập tại Mỹ Tho, Cái Bè và Vĩnh Long; thử chiều ngược và lọc tiện ích gần trạm.
8. Trong **Mẫu xe**, chuyển lần lượt VF 3, VF 7, VF 8 và VF 9. Kiểm tra ảnh xe cùng nền, hướng đầu xe, dung lượng pin và tầm đi dự kiến thay đổi theo mẫu.

## Kiểm duyệt với tài xế

Khi kiểm duyệt với người lần đầu dùng, đưa kịch bản ở bước 6 cho 5 tài xế và để họ tự thao tác. Mục tiêu đề xuất là ít nhất 4/5 người tự tìm được trạm tiếp theo, giải thích được lý do đổi trạm và giữ lại được kế hoạch cũ.

## Chạy lại kiểm thử

Dùng môi trường Python 3.14 riêng cho bộ kiểm thử đầy đủ. Để chạy cả những bài cần PostgreSQL và Redis, xem [hướng dẫn kiểm thử tích hợp](docs/production.md#kiem-thu).

```powershell
python -m pip --cache-dir .local/pip-cache install -r requirements-prod.txt -r requirements-ops.txt -r requirements-energy.txt pytest
python -B -m unittest discover -s tests -v
python -B -m pytest -q -p no:cacheprovider
python -B eval/quality_gate.py
python -B eval/dialogue.py
python -B eval/highway_gate.py
python -B eval/risk_gate.py --check
```

| Chỉ số | Before (PoC) | After (Upgraded) |
| --- | ---: | ---: |
| Intent Macro-F1 | 0,7348 | 0,9567 |
| JSON hợp lệ | 0% | 100% |
| Khớp toàn bộ slot | 0% | 97,22% |
| Kiểm chứng `interrupt` và `resume` | 0 | 1 |
| Phản hồi lái xe ≤ 24 từ | 0/96 | 96/96 |
| Vi phạm dự phòng pin hoặc trạm khả dụng | 0/126 | 0/126 |

- [Brief, nhu cầu và tiêu chuẩn nghiệm thu](docs/brief.md)
- [Kiến trúc, quyền truy cập và vòng đời hành trình](docs/architecture.md)
- [Nguồn dữ liệu, giấy phép và cách tạo snapshot](docs/DATA.md)
- [Hồ sơ xe và dữ liệu thử cao tốc](docs/vehicles.md)
- [Dữ liệu cảm biến, mô hình Ridge và kiểm tra theo chuyến](docs/energy.md)
- [Hiệu chỉnh sai số và so sánh lịch sạc theo mức dự phòng](docs/risk.md)
- [Đường và tiện ích quanh trạm miền Nam](docs/places.md) · [TP.HCM – Vũng Tàu](docs/vungtau.md) · [TP.HCM – Cần Thơ](docs/cantho.md) · [Đà Nẵng – Hội An](docs/central.md)
- [Huấn luyện mô hình local](docs/model.md)
- [Vận hành, bảo vệ dữ liệu và khôi phục](docs/operations.md)
- [Báo cáo nghiệm thu](docs/acceptance.md)
- [Đánh giá hội thoại, quality gate và so sánh với PoC](docs/eval_report.md)

Mức pin và thời gian sạc là ước tính theo mẫu xe đã chọn. Đường và tiện ích lấy từ nguồn mở. Công suất, tình trạng và hàng chờ trụ được mô phỏng để duyệt tại máy.
