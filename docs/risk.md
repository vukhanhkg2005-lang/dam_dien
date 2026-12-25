# Dự phòng khi pin hao nhanh hơn dự kiến

## Đọc một lịch sạc

Trên hành trình đang hoạt động, mở **So sánh lịch sạc**. Ba lịch cùng lấy điểm xuất phát hiện tại, mức pin, thời tiết, tình trạng trạm, tốc độ và mô hình đã gắn với chuyến. So sánh theo thời gian còn lại, các trạm cần ghé, số phút sạc và số lần pin xuống dưới 10% trong mô phỏng. Phần tăng giảm phút tính so với lịch đang dùng.

| Lịch | Hệ số nhân năng lượng | Cách chọn |
| --- | ---: | --- |
| Nhanh | 1,08 | Mức đệm gốc 8%, mặc định cho chuyến mới và chuyến cũ |
| Cân bằng | 1,1368 | Phân vị trên 80% của tỷ số tiêu hao thực tế / dự báo |
| Thận trọng | 1,4921 | Phân vị trên 95% của cùng phân phối |

Ví dụ, nếu dự báo một đoạn cần 10 kWh, lịch Cân bằng tính 11,368 kWh trước khi làm tròn lượng pin. **Mức đệm 13,68% là phần năng lượng tăng thêm.** Ngưỡng pin còn lại khi đến từng điểm vẫn là 10% với cả ba lịch. Mức pin trong hành trình là kết quả tính theo ngân sách đã chọn. Tầm đi trong khung thiết lập chuyến mới dùng mức đệm gốc.

Chọn **Xem lịch Cân bằng** hoặc **Xem lịch Thận trọng** để kiểm tra phương án. Hệ thống giữ nguyên lựa chọn đã duyệt cho đến khi bạn đồng ý. Chọn **Giữ kế hoạch cũ** nếu muốn quay lại. Nếu không thể tới trạm đầu tiên với đủ dự phòng, thuật toán tìm trạm sớm hơn hoặc báo lịch không khả thi. Tăng thời lượng ở một trạm chưa thể đến không giải quyết được rủi ro này.

## Cách hiệu chỉnh

[Pipeline dữ liệu](energy.md) giữ 465 đoạn một phút từ 61 chuyến BMW i3. Các đoạn này được chọn theo tốc độ và chất lượng tín hiệu. Không tính toàn bộ quãng đường của một chuyến nếu có đoạn bị lọc. Đại lượng dự báo là kWh/100 km của phần đủ điều kiện.

1. Giữ riêng từng chuyến, huấn luyện Ridge trên 60 chuyến còn lại. Lấy trung bình theo quãng đường của dự báo và số đo trong từng chuyến. Chia điện năng quan sát cho điện năng dự báo. Mỗi chuyến đóng góp đúng một tỷ số vào phân phối phát hành. Làm tròn lên theo đơn vị 0,0001.
2. Để đánh giá độ bao phủ, với mỗi chuyến kiểm tra i, loại cả i và lần lượt từng chuyến hiệu chỉnh j. Dùng 59 chuyến còn lại học mô hình, chỉ lấy sai số trên j để hiệu chỉnh cho i. Tận dụng tính đối xứng của cặp i, j nên cần 1.830 lần huấn luyện loại hai chuyến. Không dùng nhãn của i để chọn ngưỡng kiểm tra i.
3. Với n tỷ số được sắp tăng dần, chọn phần tử ở vị trí ceil((n+1) × p) tính từ 1. Ngưỡng một phía dùng tỷ số trực tiếp. Khoảng hai phía dùng phân vị 95% của trị tuyệt đối của tỷ số trừ 1. Nhân dự báo điểm với 1 trừ và 1 cộng giá trị này để có hai biên, chặn biên dưới tại 0. Không ngoại suy khi thiếu mẫu ở phần đuôi.
4. Đo sai số bằng cùng cách chia chuyến cho ba biến thể. Đối chứng lấy trung bình trên các cửa sổ huấn luyện. Biến thể thứ hai chỉ có bình phương tốc độ. Biến thể đầy đủ thêm hai đặc trưng nhiệt độ. [Báo cáo từng chuyến](../eval/risk_calibration.json) chứa cả quan sát và hai biên ngoài tập huấn luyện.

Đây là hiệu chỉnh thực nghiệm bằng kiểm tra chéo lồng nhau. Các tập huấn luyện có giao nhau. Độ bao phủ đo được trên BMW i3 không bảo đảm tỷ lệ tương ứng cho xe mới hoặc đường Việt Nam. Đặc biệt, các đoạn gia tốc, gió, tải, điều hòa và dốc có thể khác. Dự án dùng sai số tương đối như kịch bản thử chung trên toàn tuyến, kể cả đường thường. Cần đo riêng trên từng xe và tuyến độc lập trước khi suy ra xác suất rủi ro ngoài thực địa.

## Tối ưu và mô phỏng

Mỗi lịch giải một bài toán quy hoạch động trên cùng các điểm dừng và mức pin. Với một ngưỡng đã chọn, hệ thống tối thiểu hóa tổng phút lái, chờ và sạc trong tập mức sạc rời rạc của planner. Các đích sạc gồm các bậc 5% và mức vừa đủ để đến các điểm tiếp theo. Khi người dùng chỉnh số phút sạc, các trạm đã chỉnh còn ở phía trước được giữ khi so sánh. Nếu có sự cố, planner tính lại với trạm khả dụng và mức dự phòng đã duyệt.

Mỗi chặng tính cả đường thường, cao tốc, mưa, kẹt xe và độ cao tăng. Mức đệm áp dụng một lần trước khi làm tròn lên đến 0,1 điểm phần trăm pin. Hai lịch bổ sung luôn lấy giá trị lớn hơn giữa phân vị và 1,08. Bộ kiểm tra an toàn tính lại từng chặng với hệ số do máy chủ xác định và duyệt lại trước khi ghi lịch mới.

Bộ mô phỏng chạy hết 61 hệ số, mỗi lần giữ cùng một hệ số từ đầu đến cuối phần còn lại của chuyến. Cách này giữ được trường hợp xe hao liên tục qua nhiều chặng và tránh nhiễu lấy mẫu Monte Carlo với tập nhỏ. Thời gian sạc giữ nguyên. Tại trạm, pin được tính từ mức thực sự đến trạm trong lần mô phỏng đó, công suất trụ và xe, 4 phút chuẩn bị và công suất giảm một nửa trên 80%. Dừng ở lần đầu xuống dưới 10%. Một hành trình chỉ được tính một lần cho mỗi hệ số.

Số lần vi phạm trong mô phỏng cho biết mức nhạy của lịch khi sai số thực tế vượt ngân sách đã chọn. Việc planner luôn kiểm tra ngưỡng 10% theo ngân sách và việc vẫn có kịch bản vượt dự phòng là hai phép đo khác nhau. So sánh 61 lần dùng lại chính tập sai số dùng để chọn hệ số, vì thế cần xem thêm các cú sốc cố định trong [báo cáo nghiệm thu](eval_report.md).

## Tái tạo tại máy

Dùng môi trường ở [README](../README.md) và phụ thuộc huấn luyện ở [tài liệu ML](energy.md). Chỉ lệnh hiệu chỉnh cần NumPy và scikit-learn.

```powershell
python -B scripts/calibrate_risk.py --check
python -B eval/risk_gate.py --check
python -B -m unittest tests.test_risk tests.test_robust_planner tests.test_risk_trip -v
```

Bỏ `--check` ở bước hiệu chỉnh để tạo [phân phối](../models/risk.json) và kết quả kiểm định. Dùng `python -B eval/risk_gate.py --json .local/risk.json` để ghi một lần đo riêng. Nếu thay đổi mô hình tiêu hao, cần hiệu chỉnh và kiểm tra lại trước khi thay phiên bản. Bản local không yêu cầu khóa API.
