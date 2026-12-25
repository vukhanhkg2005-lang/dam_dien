# Chọn mẫu xe và ước tính tầm đi

Gara dùng sáu ảnh xe thật của VinFast với nền trong suốt, đặt trên cùng một sân khấu tối. VF 8 được thay bằng ảnh chính hãng có đầu xe hướng về bên phải như VF 5 và VF 6. Ảnh được lưu trong dự án để PoC chạy local; dưới gara luôn có liên kết tới ảnh gốc. [VF 3](https://shop.vinfastauto.com/on/demandware.static/-/Sites-app_vinfast_vn-Library/default/dw6d3a366b/images/VF3/TI1BV/CE18.webp) · [VF 5 Plus](https://shop.vinfastauto.com/on/demandware.static/-/Sites-app_vinfast_vn-Library/default/dw6ced7913/images/PDP/VF5/vf5-15.png) · [VF 6](https://shop.vinfastauto.com/on/demandware.static/-/Sites-app_vinfast_vn-Library/default/dwf17afb72/images/VF6/JB12V/CE1W.webp) · [VF 7](https://static-cms-dev.vinfastauto.com/vf7-infinity-blanc.png) · [VF 8](https://static-cms-dev.vinfastauto.com/vf8-eco-infinity-blanc.png) · [VF 9](https://static-cms-dev.vinfastauto.com/vf9-eco-infinity-blanc.png). Đây là ảnh minh họa của hãng, không phải tài sản có giấy phép mở; cần xác minh quyền sử dụng trước khi triển khai công khai.

Hồ sơ xe do máy chủ quản lý, áp dụng cho cả kế hoạch ban đầu và mỗi lần đổi trạm. Trình duyệt chỉ gửi mã xe. API cũ không truyền lựa chọn tiếp tục dùng cấu hình tham chiếu 55 kWh.

| Phiên bản dùng trong PoC | Pin khả dụng | Thời gian sạc nhanh 10–70% theo hãng | Công suất trung bình vào pin suy ra |
| --- | ---: | ---: | ---: |
| [VF 3 Eco](https://vinfastauto.com/vn_vi/dat-coc-xe-dien-vf3) | 18,64 kWh | 36 phút | 18,64 kW |
| [VF 5 Plus](https://vinfastauto.com/vn_vi/dat-coc-xe-dien-vf5) | 37,23 kWh | 33 phút | 40,6 kW |
| [VF 6 Eco](https://shop.vinfastauto.com/on/demandware.static/-/Sites-app_vinfast_vn-Library/default/dwb2a4c157/Document/VF6_Brochure_T072025.pdf) | 59,6 kWh | 25 phút | 85,8 kW |
| [VF 7 Eco](https://shop.vinfastauto.com/on/demandware.static/-/Sites-app_vinfast_vn-Library/default/dw77dca565/Document/VF7_Brochure_T062025.pdf#page=13) | 59,6 kWh | 24,1 phút | 89,03 kW |
| [VF 8 Eco](https://vinfastauto.com/vn_vi/dat-coc-xe-vf8) | 87,7 kWh | 31 phút | 101,8 kW |
| [VF 9 Eco](https://vinfastauto.com/vn_vi/dat-coc-xe-vf9) | 123 kWh | 35 phút | 126,51 kW |

Cột cuối bằng 60% dung lượng pin chia thời gian công bố. Planner lấy giới hạn thấp hơn giữa giá trị này và 90% công suất trụ mô phỏng, thêm 4 phút thao tác, giảm tốc độ sạc trên 80%. Công suất động cơ có đơn vị kW nhưng không dùng để suy ra tầm đi.

## So sánh tiêu hao qua chu trình thử

Các mức dưới đây là tham chiếu gốc. Khi người dùng chọn tốc độ và nhiệt độ, [mô hình dự báo](energy.md) điều chỉnh phần cao tốc theo tỷ lệ so với mốc 100 km/h, 25 °C. Lịch sạc chỉ tăng mức sử dụng pin nếu dự báo cao hơn tham chiếu.

| Xe, thị trường Canada, năm mẫu 2024 | Đô thị (kWh/100 km) | Cao tốc (kWh/100 km) | Chênh lệch |
| --- | ---: | ---: | ---: |
| VinFast VF 8 Eco | 26,4 | 29,5 | +11,7% |
| VinFast VF 9 Eco | 26,6 | 29,5 | +10,9% |
| Hyundai IONIQ 5 Long Range | 15,5 | 21,7 | +40,0% |

Các số trên là kết quả chu trình thử chuẩn hóa của mẫu xe tại Canada. Ở tốc độ cao, lực cản không khí tăng. Nhiệt độ, tốc độ, tải trọng và điều hòa có thể thay đổi kết quả của từng chuyến. [Natural Resources Canada, 2024 Fuel Consumption Guide, bảng BEV](https://natural-resources.canada.ca/sites/nrcan/files/oee/pdf/2024%20Fuel%20Consumption%20Guide.pdf)

## Các tham số mô phỏng

VF 8 và VF 9 dùng 90% của hai mức Canada để xấp xỉ năng lượng lấy từ pin: VF 8 là 23,76/26,55 và VF 9 là 23,94/26,55 kWh/100 km (đường thường/cao tốc). Hệ số 90% là giả định về tổn thất sạc. VF 3 đặt 12/16, VF 5 đặt 15/17,25, VF 6 đặt 17/19,55 và VF 7 đặt 18/20,7 kWh/100 km. Các mức này là **tham số mô phỏng bảo thủ**, không phải số tiêu hao do hãng hoặc phép thử đường cao tốc công bố. VF 3 có tốc độ tối đa 100 km/h khi pin trên 50% theo [brochure hãng](https://shop.vinfastauto.com/on/demandware.static/-/Sites-app_vinfast_vn-Library/default/dwe450f97f/Document/VF3_Brochure_RGB_T42025.pdf#page=8); PoC chưa mô phỏng giới hạn tốc độ theo pin.

Mỗi đoạn đường có số km cao tốc trích từ chỉ dẫn OSRM theo từng chiều. Tiêu hao của đoạn là tổng phần cao tốc và đường thường theo hồ sơ xe, cộng ảnh hưởng mưa, ùn tắc, độ cao tăng và biên 8%. Khối lượng xe có tải trong mô phỏng tương ứng VF 3/5/6/7/8/9 là 1.157/1.500/1.800/2.050/2.300/2.900 kg. VF 3 lấy 857 kg không tải cộng 300 kg tải trọng từ brochure; các số còn lại là giả định. Pin còn lại đến từng điểm được làm tròn bảo thủ. Nếu điều kiện sạc và ngưỡng dự phòng không cho phép tới đích thì chuyến bị chặn.

Tầm đi hiển thị lấy phần pin trên 10% chia cho tiêu hao trung bình của tuyến. Đây là quãng đường quy đổi nếu tiếp tục ở điều kiện tương tự. Con số có thể dài hơn quãng đường đến đích. Khi quyết định có cần sạc, planner kiểm tra riêng từng chặng và từng điểm dừng.

## Bản đồ local

17 mốc chọn điểm đi/đến gồm 13 mốc ở miền Nam và 4 mốc miền Trung. Mỗi khu vực có dữ liệu đường cho hai chiều; UI chỉ cho ghép các mốc trong cùng khu vực. Snapshot Cần Thơ bổ sung 115 địa điểm OSM quanh ba vị trí sạc giả lập; xem [nguồn và phạm vi](cantho.md). Các điểm sạc khác và tiện ích của chúng được mô tả trong các hồ sơ vùng tương ứng. Tại trạm chưa có tiện ích phù hợp, giao diện hiện trạng thái thiếu dữ liệu.

Leaflet 1.9.4 đi kèm mã nguồn và giấy phép BSD. Bản nền offline dùng đường chi tiết OSM ở khu vực trạm và 373 đối tượng bản đồ khu vực từ Natural Earth. Công cụ tạo bản nền là `scripts/fetch_overview.py` (Shapely và pyshp chỉ cần lúc chuẩn bị dữ liệu). Lớp ảnh OSM trực tuyến được tải khi người dùng bấm bật. [Natural Earth](https://www.naturalearthdata.com/about/terms-of-use/) · [Chính sách bản đồ OSM](https://operations.osmfoundation.org/policies/tiles/)
