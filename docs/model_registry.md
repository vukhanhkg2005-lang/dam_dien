# Quản lý phiên bản tiêu hao và dự phòng

Một phiên bản MLflow `damdien-energy` chứa hai mô hình JSON và hai báo cáo có checksum. CLI dùng `mlflow-skinny`. Khi khởi động, API chỉ cần đọc tệp đã kích hoạt. Giá trị mặc định vẫn lấy từ checkout nếu chưa có `.local/releases/active.json`. Giữ thư mục phát hành chỉ đọc ở phía API và dành quyền ghi cho người phát hành.

## Chạy trên máy

Mặc định CLI dùng kho MLflow dạng tệp trong `.local/mlruns` để thử độc lập. Trong Docker Compose, đặt `MLFLOW_TRACKING_URI` tại dịch vụ MLflow nội bộ có lưu artifact và dùng chung volume `.local/releases` với API. Chỉ xuất cổng trên loopback. Hãy tạo bản sao lưu riêng cho metadata, artifact và toàn bộ thư mục phát hành.

```powershell
python -B scripts/model_release.py status
python -B scripts/model_release.py stage
python -B scripts/model_release.py promote 1
python -B scripts/model_release.py status
python -B scripts/model_release.py rollback
```

Thay `1` bằng `version` trả về từ `stage`. Không truyền `--source` sẽ đăng ký cặp có sẵn, hữu ích để kiểm tra đối chiếu một phiên bản với chính nó. Nếu muốn thử biệt lập, đặt `--root .local/thu-nghiem/releases` trước tên lệnh và trỏ `MLFLOW_TRACKING_URI` đến kho riêng.

Để chạy ứng viên đã huấn luyện, dùng `stage --source .local/candidate`. Thư mục cần chứa `models/highway.json`, `models/risk.json`, `eval/highway.json` và `eval/risk_calibration.json` được sinh cùng đợt theo [pipeline cao tốc](energy.md) và [hiệu chỉnh](risk.md). Dùng nguồn tin cậy đã qua kiểm tra huấn luyện, đánh giá lịch và an toàn. CLI kiểm tra sự nhất quán của báo cáo mà không tự huấn luyện lại. Chỉ số của mô hình được lưu cùng hash dữ liệu, thuật toán, thư viện, mã đánh giá và gói phát hành trong MLflow. Tệp JSON thuần được nạp không qua giải tuần tự mã thực thi.

## Đối chiếu và cảnh báo

* `stage` đối chiếu nguồn, nhãn tính lại theo quãng đường và tỷ số sai số của 61 chuyến BMW i3. Với từng chuyến, so sai số tuyệt đối của hai dự báo khi chuyến đó bị giữ ngoài tập huấn luyện. Để qua cổng, MAE trung bình theo chuyến không được tăng và số chuyến nằm dưới ngưỡng p80, p95 không được giảm so với bản đang dùng.
* Hai đường cong đã huấn luyện trên toàn bộ dữ liệu chạy song song ngoại tuyến trên cùng 465 đoạn. Chênh lệch tương đối tối đa cho phép là 10%. Các đoạn này chỉ dùng để so đầu ra. Ứng viên không truy cập trạng thái chuyến. Một lần đối chiếu chính nó phải cho chênh lệch 0 và chưa chứng minh lợi ích dự báo.
* `promote` kiểm tra trạng thái run và phiên bản, hash tải về, hash bản đối chứng, chạy lại cổng và kiểm tra cảnh báo drift trước khi thay con trỏ nguyên tử. `stage` trượt cổng hoặc `drift` cảnh báo trả mã 2. Không tự động kích hoạt.

Theo dõi sai số thực bằng lệnh sau.

```powershell
python -B scripts/model_release.py drift --labels .local/observations.json
```

Truyền mảng JSON, mỗi chuyến một mã ẩn danh duy nhất `trip`, số đo `observed`, dự báo đã lưu `point`, `p80`, `p95` theo kWh/100 km. Chỉ ghép nhãn sau khi có số đo độc lập, dùng cùng phạm vi đoạn, cách gộp theo quãng đường và đúng phiên bản hiện hành. CLI cũng nhận trường `outer` của báo cáo hiệu chỉnh. Chỉ dùng lại báo cáo đó khi diễn tập trong kho riêng. MLflow lưu số liệu gộp cùng hash tệp quan sát.

Yêu cầu ít nhất 30 chuyến. MAE cao hơn 1,25 lần tham chiếu kiểm định chéo hoặc tỷ lệ vượt p95 trên 10% sẽ chặn nâng cấp đến khi có đợt đo mới đạt ngưỡng. Đây là ngưỡng vận hành đề xuất cho PoC. Đối chiếu trên BMW chưa đủ kết luận cho VinFast tại Việt Nam. Khi cảnh báo, kiểm tra chất lượng nhãn, phân bố xe, tốc độ và nhiệt độ trước khi quyết định hoàn tác.

## Hoàn tác

Sau `promote` hoặc `rollback`, khởi động lại các tiến trình API rồi kiểm tra `/api/preview` với tốc độ cao tốc. Trường `highway.version` là 12 ký tự đầu của SHA-256 mô hình, khác số phiên bản MLflow. Chuyến cũ tiếp tục dùng hệ số và mức dự phòng đã duyệt. Nếu chưa chọn mức dự phòng và phiên bản cao tốc đã đổi, yêu cầu so sánh mới bị từ chối với HTTP 503.

`rollback` xác thực và đổi lại cặp trước trên đĩa ngay cả khi MLflow mất kết nối. Lịch sử nằm trong `active.json`. Không xóa tệp theo hash khi còn được tham chiếu. Nếu mất điện giữa lúc thay con trỏ, kiểm tra `status` và xác nhận không còn tiến trình phát hành trước khi gỡ khóa `.local/releases/.switch` bị bỏ lại.
