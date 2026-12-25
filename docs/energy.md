# Dữ liệu tiêu hao khi chạy nhanh

## Nguồn và giới hạn

- Matthias Steinstraeter, Johannes Buberger và Dimitar Trifonov, [Battery and Heating Data in Real Driving Cycles](https://doi.org/10.21227/6jr9-5235), 2020, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Tải qua [bản sao Kaggle](https://www.kaggle.com/datasets/atechnohazard/battery-and-heating-data-in-real-driving-cycles). Tệp ZIP được kiểm tra có 70 CSV từ BMW i3, không dùng số chuyến ghi ở phần mô tả. Dự án chuyển mẫu cảm biến thành đoạn một phút, bỏ dữ liệu gốc khỏi Git.
- [Natural Resources Canada, Fuel consumption ratings](https://open.canada.ca/data/en/dataset/98f1a129-f628-4ce4-b24d-6f16bf24dd64), [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada). Contains information licensed under the Open Government Licence – Canada. Giữ năm mẫu, hãng, phiên bản, phân hạng và hai mức tiêu hao đô thị, cao tốc. 1.477 dòng là các phiên bản theo năm, có thể lặp mẫu xe. Đây là chu trình thử, khác với phép đo dòng điện tại pin trên đường.
- [Manifest](../data/energy/manifest.json) chứa địa chỉ tải, nguồn, giấy phép, SHA-256 và số dòng. Bản dữ liệu không chứa vị trí cá nhân, hành trình người dùng hoặc biển số.

## Xử lý

Chạy `python -B scripts/fetch_energy.py` để tải khi chưa có cache trong `.local/ml/`, hoặc thêm `--refresh` để tải lại. Nếu nhà cung cấp đổi dữ liệu, script dừng trước khi ghi đè bản đã xác minh. Kiểm tra phiên bản mới và đánh giá lại trước khi đổi hash. Hai CSV dẫn xuất trong kho mã cho phép huấn luyện lại ngoại tuyến.

Trong 1.094.793 mẫu cách nhau 0,1 giây, mỗi cửa sổ 60 giây có 601 điểm. Hai cửa sổ liền kề chỉ dùng chung điểm biên. Bỏ đuôi chưa đủ một phút. Loại đoạn có giá trị không hữu hạn, mất nhịp đo, điện áp ngoài 200–500 V, nhiệt độ ngoài −40…60 °C, tốc độ tức thời ngoài 40–160 km/h hoặc tốc độ trung bình ngoài 60–140 km/h. Điều này loại cả các khoảng đỗ sạc trong chuyến.

Tính công suất tức thời bằng −U × I, dùng tích phân hình thang cho công suất và tốc độ. Nhãn kWh/100 km bằng công suất trung bình (W) chia cho 10 lần vận tốc trung bình (km/h). Giữ cả năng lượng tái sinh, kể cả cửa sổ có năng lượng ròng âm. Dòng điện và điện áp chỉ dùng để tạo nhãn.

Giữ 465 cửa sổ từ 61 chuyến, trong đó 289 cửa sổ từ 80 km/h và 141 từ 100 km/h. Tốc độ cao là đại diện cho điều kiện chạy nhanh. Dữ liệu không gắn nhãn loại đường cho từng cửa sổ. Hiện chưa có tập đo trực tiếp trên cả sáu phiên bản VinFast tại Việt Nam.

## Huấn luyện và tái tạo

Máy chủ đọc [các hệ số JSON](../models/highway.json) bằng thư viện chuẩn. Chỉ cần cài thêm phụ thuộc khi huấn luyện. Trong môi trường đã kích hoạt ở thư mục dự án, dùng Python 3.12 trở lên cho bộ phiên bản đã khóa. Bản kiểm tra dùng Python 3.14.8 trên Windows.

```powershell
python -m pip --cache-dir .local/pip-cache install -r requirements-energy.txt
python -B scripts/train_highway.py --check
python -B eval/highway_gate.py
```

`--check` huấn luyện lại ngoại tuyến, đối chiếu toàn bộ báo cáo và các byte của mô hình. Bỏ tùy chọn này để tạo lại hai tệp. Khi đổi nền tảng hoặc thư viện toán, kiểm tra sai khác số thực trước khi phát hành. Máy chủ đối chiếu SHA-256 của mô hình với [báo cáo](../eval/highway.json) lúc khởi động.

Hồi quy Ridge với hệ số không âm và α = 1 học từ các cửa sổ BMW i3. Ba đặc trưng đầu vào là bình phương tốc độ chia cho 10.000, số độ dưới 20 °C chia 10 và số độ trên 25 °C chia 10. Ràng buộc dấu giúp đường dự báo tăng theo tốc độ ở cùng nhiệt độ. Mô hình chưa tách được tác động của gió, độ dốc, tải, cách tăng tốc và điều hòa trong dữ liệu gốc.

Mỗi lần kiểm tra giữ riêng một chuyến rồi học trên 60 chuyến còn lại. Hai phương pháp đối chứng cũng chỉ dùng phần huấn luyện của lượt đó. Phương pháp thứ nhất lấy trung bình chung, phương pháp thứ hai lấy trung bình trong dải tốc độ rộng 20 km/h. Sau khi ghi nhận các dự báo ngoài tập học, huấn luyện lại trên toàn bộ 61 chuyến để xuất hệ số. Các hàng dưới đây có thể dùng chung cửa sổ.

| Tốc độ trung bình | Đoạn / chuyến | MAE cố định | MAE theo dải | MAE Ridge | MAE Ridge gộp theo chuyến |
| --- | ---: | ---: | ---: | ---: | ---: |
| Toàn bộ | 465 / 61 | 5,49 | 4,85 | 4,41 | 2,08 |
| Từ 80 km/h | 289 / 55 | 5,48 | 4,89 | 4,49 | 2,59 |
| Từ 100 km/h | 141 / 40 | 6,35 | 5,11 | 4,65 | 3,34 |
| Từ 120 km/h | 44 / 18 | 6,36 | 4,24 | 4,11 | 2,96 |

MAE là trung bình sai số tuyệt đối theo kWh/100 km. Ba cột đầu tính theo đoạn. Cột cuối lấy trung bình sai số có dấu theo quãng đường các đoạn được giữ trong từng chuyến, sau đó lấy trị tuyệt đối và trung bình giữa các chuyến. Giá trị đó chỉ đại diện cho các đoạn được chọn.

Ở nhóm từ 100 km/h, MAE theo đoạn giảm **26,7%** so với mức cố định và **8,8%** so với dải tốc độ. Lấy mẫu lại 10.000 lần theo chuyến, ghép cặp dự báo trên cùng đoạn với seed 42, cho khoảng phân vị 2,5–97,5% của mức giảm lần lượt là 0,97–2,38 và 0,11–0,79 kWh/100 km. Phép đo giữ nguyên dự báo từng lượt, chỉ phản ánh biến động khi thay thành phần chuyến trong mẫu.

Ở nhóm từ 120 km/h, khoảng giảm so với dải tốc độ trải từ −0,44 đến 0,65 kWh/100 km. Khi gộp theo chuyến, Ridge có sai số **2,96**, cao hơn **2,64** của cách tính theo dải. Cần thêm dữ liệu trước khi kết luận có cải thiện ở nhóm này.

## Từ đường dự báo đến lịch sạc

Phần này mô tả lịch Nhanh mặc định. Hai [chiến lược dự phòng bổ sung](risk.md) thay biên 8% bằng giá trị lớn hơn và giữ cùng cách xử lý đường, xe, nhiệt độ và thời tiết.

1. Mô hình chỉ ước lượng **tỷ lệ thay đổi** so với 100 km/h, 25 °C. Mốc quy đổi do dự án chọn, không đại diện cho tốc độ thử nghiệm của Canada. Tỷ lệ dự báo ở 120 km/h, 25 °C xấp xỉ 1,239 lần mốc.
2. Nhân tỷ lệ với [mức cao tốc của mẫu xe](vehicles.md). VF 8 Eco và VF 9 Eco dùng tham chiếu Canada năm 2024, quy đổi 29,5 × 90% = 26,55 kWh/100 km theo giả định hiệu suất sạc. VF 3, 5, 6, 7 dùng mức mô phỏng có sẵn. Không thay VF 7 Eco bằng thông số bản Plus. Bảng Canada được dùng để kiểm chứng mức tham chiếu, tách biệt với dữ liệu học.
3. Khung cao tốc áp dụng mức này trên số km cao tốc được gắn nhãn theo chiều đi, nhân 1,16 khi giả lập mưa. Phần trăm hiển thị tính trên toàn bộ dung lượng pin khả dụng của xe. Độ dốc và biên dự phòng được tính trong lịch cả tuyến. Các tuyến thiếu nhãn cao tốc không được tự suy diễn loại đường.
4. Planner lấy mức lớn hơn giữa dự báo và hồ sơ gốc cho phần cao tốc. Các hệ số thời tiết, kẹt xe, dốc, biên tiêu hao 8% và dự phòng pin 10% vẫn được kiểm tra cho từng chặng. Vì vậy, giảm tốc có thể làm giảm dự báo trong khung cao tốc trong khi lịch sạc giữ nguyên. Thời gian lái vẫn lấy từ dữ liệu đường. Các tốc độ là giả định để so sánh.

Kiểm tra số học với `eval/highway_gate.py` trên 100 cặp, sáu mẫu xe và hai cấu hình. Lượt đầu dùng 58% pin, 80 km/h, 25 °C và trời khô. Lượt sau dùng 25% pin, 120 km/h (VF 3 dùng 100), 10 °C và mưa. Bộ kiểm tra tính lại hệ số từ JSON, đối chiếu dự báo, dựng sổ năng lượng từng chặng và kiểm tra khả năng đi tới đích nếu sạc đầy ở mọi trạm khả dụng. Xem [kết quả](eval_report.md).

**Giới hạn sử dụng.** Các kết quả sai số ở trên thuộc dữ liệu BMW i3. Để đánh giá trên VinFast tại Việt Nam, cần thu thập có sự đồng ý của tài xế, giữ riêng xe và chuyến kiểm tra, đối chiếu kWh thực với dự báo theo từng phiên bản, nhiệt độ và dải tốc độ. Không dùng tỷ lệ qua kiểm thử mô phỏng làm độ chính xác khi lái thực tế.
