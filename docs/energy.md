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
