# Kiến trúc Dặm điện

Dặm điện chạy trên HTTP loopback. Máy chủ gọn nhẹ lưu SQLite. [Bản kiểm duyệt Phase 5](production.md) dùng FastAPI, PostgreSQL và PostGIS. Hai bản dùng chung lớp nghiệp vụ và planner số học. Trạng thái trạm dùng dữ liệu mô phỏng, đường và tiện ích lấy từ snapshot nguồn mở. [Nguồn dữ liệu](DATA.md)

## 1. LangGraph, checkpoint và duyệt của tài xế

| Thành phần | Trách nhiệm |
| --- | --- |
| TripStore / PgStore | Giữ quyền sở hữu chuyến, revision, phương án được phép dùng và nhật ký quyết định. Lớp HTTP băm cookie phiên. Kho kiểm tra chủ và revision trước khi ghi. |
| AgentState | Giữ cấu hình xe, mức pin, dữ liệu chặng, thời tiết, sự cố, đề xuất, trạng thái duyệt, chế độ lái xe, lượt hội thoại rút gọn và số lần tính. |
| Checkpointer | SQLite dùng `.local/<slot>.graph.sqlite3`. PostgresSaver dùng nhóm kết nối riêng. Mỗi lần duyệt có thread ID do máy chủ cấp, gắn với revision và fingerprint của đề xuất. |
| Planner | Tính tiêu hao, hành trình, sạc và tiện ích từ snapshot và dữ liệu đã xác thực. |

`intent_router_node` kiểm tra phạm vi và trích xuất ý định. `telemetry_and_planner_node` lập kế hoạch ban đầu. `incident_replan_node` tính lại theo trạng thái trạm, mức pin và sự cố. `safety_validator_node` kiểm tra tính liên tục, năng lượng từng chặng, trạm khả dụng và dự phòng 10%. Khi vi phạm, validator trả lý do và chuyển ngược về `incident_replan_node` để loại lựa chọn sai và tính lại. Tối đa ba lần tính cho một hành động. Nếu vẫn bất khả thi, chuyển sang dừng an toàn.

`human_approval_interrupt` dừng bằng `interrupt()`. Chỉ chủ chuyến có revision đúng mới được gửi `Command(resume=...)`. TripStore ghi quyết định một lần và chỉ áp dụng kết quả khớp revision cùng fingerprint. Khi tiến trình dừng giữa lúc duyệt và commit, lần chạy sau tiếp tục checkpoint hoặc đối chiếu kết quả đã ghi của quyết định đó. Sự cố mới vô hiệu hóa đề xuất cũ. Tài xế có thể giữ kế hoạch trước khi chỉ thử chỉnh sạc và điều kiện vẫn hợp lệ. Reload và restart giữ trạng thái. Phiên có chủ sở hữu khác nhận 404. [LangGraph Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) · [LangGraph Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)

### Dự báo tiêu hao trên cao tốc

`POST /api/preview` và `POST /api/trips` nhận thêm `highway_kmh` là số nguyên 80–120 (VF 3 tối đa 100), kèm `ambient_c` tùy chọn trong 5–32 °C, mặc định 25. Cần chọn mẫu xe khi mô phỏng. Không gửi tốc độ thì dùng hồ sơ cũ. Chỉ máy chủ tính và lưu trường `highway`. Kết quả xem trước có `ml_available` và `highway` bằng null nếu không áp dụng. Web chờ kết quả xem trước đúng cấu hình mới cho phép lập chuyến.

TripStore lưu phiên bản, tốc độ, nhiệt độ, hệ số và dự báo theo chuyến. `Trips.vehicle_for` dựng lại mức tiêu hao cao tốc đã áp dụng cho planner và validator từ hệ số lưu trong chuyến. Khi đổi mô hình trên đĩa, lịch cũ vẫn dùng hệ số đó. Công cụ so sánh từ chối khi phiên bản mô hình khác. Nếu thiếu mô hình hoặc sai checksum, yêu cầu mô phỏng mới trả 503. Web hiển thị cảnh báo và dùng hồ sơ gốc sau khi lấy lại bản xem trước. [Cách tính và mức dự phòng](energy.md).

### Dự phòng khi tiêu hao biến động

Máy chủ đọc `models/risk.json` và đối chiếu checksum với `eval/risk_calibration.json` và mô hình cao tốc. [Quy tắc tính mức đệm và kiểm tra theo chuyến](risk.md) dùng lại `best_schedule` với một ngân sách năng lượng cho mỗi chiến lược. Planner, validator và công cụ thử thời lượng sạc cùng dùng ngân sách của chuyến.

| Thao tác theo `/api/trips/{id}` | Hợp đồng |
| --- | --- |
| `POST /risk-preview` | Nhận `revision`. Tính từ checkpoint hiện tại. Trả phiên bản phân phối và ba lựa chọn kèm khả năng thực hiện, số phút, trạm và số lần mô phỏng vi phạm. Không thay đổi lịch. |
| `POST /risk` | Nhận `revision`, `version`, `mode` thuộc `fast`, `balanced`, `cautious`. Máy chủ tính lại phương án. Không nhận điểm sai số hoặc lịch từ trình duyệt. Nếu bất khả thi trả 422, sai phiên bản trả 409. |
| `POST /decision` | Dùng cơ chế duyệt chung. Kiểm tra lại mức dự phòng ứng với lịch được chọn rồi áp dụng cả hai trong cùng giao dịch. |

TripStore giữ mức đã duyệt trong `risk`. Chuyến chưa chọn chiến lược dùng ngưỡng gốc. Đề xuất tạm chứa `proposed_risk` với bản sao các tỷ số và mã phiên bản, cùng nằm trong fingerprint. Khi từ chối, mức cũ được giữ. Sự cố mới hủy đề xuất chưa duyệt, lập lại lịch từ mức đã duyệt. Nếu không còn tệp hiệu chỉnh, các chuyến đã chọn vẫn dùng phân phối đã lưu. Yêu cầu so sánh mới chưa có bản sao phù hợp nhận 503.

### Hội thoại và quyền gọi công cụ

`POST /api/ask` nhận `text` cùng các trường tùy chọn `trip_id`, `revision` và `driving_mode`. Web gửi phiên bản đã hiển thị. Sau khi kiểm tra chủ chuyến, máy chủ tạo ngữ cảnh dùng riêng cho yêu cầu. Với câu hỏi cần tính toán, `tool_planner_node` tạo lệnh có kiểu trong `AIMessage.tool_calls`. LangGraph `ToolNode` thực thi công cụ bằng `ToolRuntime` do máy chủ cấp. Trình duyệt không được chỉ định lệnh gọi.

| Công cụ | Phạm vi |
| --- | --- |
| `get_vehicle_profile`, `get_station_status` | Đọc hồ sơ xe và tình trạng trạm giả lập trên tuyến. |
| `lookup_manual` | Tra tối đa hai dữ kiện có nguồn từ [tài liệu VinFast](manuals.md). Không thay đổi xe, lịch sạc, trạng thái trụ hoặc quyền duyệt. |
| `get_charge_schedule`, `predict_energy` | Phân biệt một lần sạc với cả chuyến. Tính lại khi tài xế giả định đổi xe, mức pin hoặc thời tiết. |
| `estimate_highway` | So sánh tối đa hai tốc độ trên phần cao tốc còn lại từ checkpoint. Từ chối tạo thẻ thay đổi lịch nếu câu hỏi thử đồng thời tốc độ và số phút sạc. |
| `compare_risk` | Đọc cùng kết quả với bảng so sánh, giải thích tổng số lần thiếu pin, trạm đầu và thời gian tăng giảm. Không tạo đề xuất hoặc duyệt. |
| `simulate_charge`, `compare_routes` | Dùng cùng phép tính với thanh chỉnh thời lượng. Xét 5–120 phút tại lần sạc trước trạm cuối, xếp hạng theo tổng thời gian còn lại. |
| `search_nearby_places` | Lọc địa điểm theo hoạt động và thời gian sạc, gồm cả lượt đi và về. |
| `propose_replan` | Mô phỏng sự cố trên bản sao chuyến và trạng thái trạm. |

Nếu câu hỏi gồm thử lịch và tìm tiện ích, `plan_visit_node` chỉ phát lệnh thứ hai khi công cụ đầu trả về phương án an toàn. Node lấy trạm và thời lượng của phương án đó rồi xóa yêu cầu tìm kiếm tiếp theo. Một lượt có tối đa hai lần gọi. Kết quả tính lịch được dùng lại trong phạm vi yêu cầu. Khi lái xe, hệ thống bỏ qua bước tìm tiện ích phụ và `response_synthesizer_node` giới hạn 24 từ.

Trả về `answer` và có thể kèm `review` cho lịch thử an toàn. Thẻ nháp chứa `edit` gồm `revision`, `station_id`, `minutes`. Sau khi tài xế bấm **Xem và duyệt**, `POST /api/trips/{id}/charge` kiểm tra lại cả ba trường, tính lại và mở bước chờ duyệt. Chỉ `/decision` mới giải quyết bước chờ. Phiên bản cũ trả 409.

TripStore lưu chế độ gần nhất và tối đa sáu lượt gồm nhãn ý định, tên công cụ chính, tham số đã chuẩn hóa và thời lượng được chọn nếu có. Khi ghi, máy chủ kiểm tra lại chủ chuyến, phiên bản chuyến và lịch sử đã đọc. Đổi phiên bản sẽ xóa ngữ cảnh cũ. Văn bản câu hỏi chỉ nằm trong bộ nhớ của yêu cầu và trang đang mở. Trace JSON ghi tên node, công cụ, trạng thái, thời gian, số vòng tính và trạng thái duyệt. Trace không chứa tham số, mã chuyến hay nội dung hội thoại.

### Tra cứu có nguồn

Nhánh tài liệu nhận câu hỏi gốc qua ngữ cảnh tạm thời. Lệnh gọi chỉ mang phiên bản xe, trường cần tra và mã nguồn của lượt trước nếu người dùng hỏi lại. Chỉ mục thuộc tiến trình, dùng chung các đoạn tài liệu công khai. Hội thoại từng chuyến nằm trong TripStore, tách khỏi chỉ mục và checkpoint duyệt. Chế độ lái xe chỉ hiển thị phần trả lời ngắn.

Máy chủ lọc theo phiên bản, kết hợp BM25 và BGE-M3 qua RRF, xếp hạng lại bằng BGE-reranker, kiểm tra bằng chứng rồi trả `answer`, `sources` và `retrieval`. Mỗi nguồn có `id`, `title`, `section`, `url`. Khi không có bằng chứng phù hợp, phản hồi không kèm nguồn. Lịch sạc, dự báo pin và diễn tập sự cố vẫn do các công cụ hành trình tính. Gate [tra cứu](../eval/manual_gate.py) chạy riêng và báo lỗi nếu thiếu mô hình.

## 2. Intent, slot và quality gate

Bộ phân loại cục bộ chọn ý định. Bộ trích xuất đối chiếu số pin và thực thể với danh mục, rồi kiểm định JSON schema đóng gồm `intent`, `vehicle_id`, `soc`, `incident`, `place_id`. Trường thiếu dùng `null`. Câu ngoài phạm vi và chỉ dẫn giả được xử lý cục bộ trước khi gọi provider. Nếu có khóa và câu đủ tín hiệu nghiệp vụ nhưng khó phân loại, OpenRouter chỉ nhận các tín hiệu cố định để gợi ý nhãn. Dữ liệu chuyến và quyền thao tác ở lại máy.

Phase 2 đóng băng `data/eval/test.jsonl` bằng SHA-256 và đo PoC trong cùng hợp đồng đánh giá dùng về sau. Câu mẫu bao phủ sáu mẫu xe, bốn tuyến, giá trị pin thập phân, cách nói rút gọn, ngoài phạm vi và prompt injection. Chấm kết quả trích xuất trước fallback của lớp trả lời. Sai schema tính là sai slot và ý định, riêng baseline giữ nhãn gốc để đo F1 vì PoC chỉ xuất nhãn.

| Nhóm | Ngưỡng bắt buộc |
| --- | --- |
| Tập câu hỏi đóng băng | Macro-F1 ≥ 0,94. Schema hợp lệ ≥ 99,0%. Khớp toàn bộ slot ≥ 92,0%. Công bố chênh lệch so với baseline PoC. |
| Ít nhất 50 kịch bản đa bước | Tỷ lệ hoàn thành ≥ 96,0%. Vi phạm an toàn = 0,0%. Nhất quán HITL = 100%. Tuân thủ giới hạn 24 từ khi lái xe ≥ 98,0%. |
| HTTP và tải đồng thời | P95 lập kế hoạch ≤ 300 ms và đổi kế hoạch ≤ 300 ms, tách khỏi hỏi đáp. P95 hỏi đáp end-to-end cục bộ ≤ 500 ms. 50 yêu cầu đồng thời và chuỗi sự cố đều đạt 100%. |

Gate cần có bằng chứng thực thi LangGraph và tất cả phép đo đạt ngưỡng. Báo cáo đối chiếu Phase 4 với số đo của PoC tại Phase 2. [Báo cáo đo](eval_report.md)
