# Dặm điện · vận hành bản kiểm duyệt Phase 5

Dùng một ứng dụng FastAPI chia theo mô-đun. Chuyến đi, phê duyệt và hội thoại cần nhất quán nên đi thẳng vào cùng cơ sở dữ liệu. Tác vụ Celery chỉ làm mới danh mục công khai. Dữ liệu trạm và sự cố vẫn là mô phỏng.

## Mở và dừng

Chạy từ thư mục dự án với Python 3.14, Docker Engine và Compose v2 trở lên. Trên Windows, có thể chạy lệnh Python trong PowerShell rồi chạy Docker trong Ubuntu WSL ở cùng checkout. Với máy này thư mục tương ứng là `/mnt/d/IndividualProJect`.

```sh
python scripts/prepare_local.py
docker compose --env-file .local/phase5/runtime.env -f compose.yaml -f compose.observe.yaml build api
docker compose --env-file .local/phase5/runtime.env -f compose.yaml -f compose.observe.yaml up -d --wait
```

Lần đầu chương trình tạo mật khẩu ngẫu nhiên dưới `.local/phase5/runtime.env`. Giữ kín tệp này và giữ bản sao an toàn cùng thông tin khôi phục. Không chạy lệnh in toàn bộ cấu hình đã nội suy. Nếu chỉ cần ứng dụng, bỏ `-f compose.observe.yaml`. Thêm `-f compose.host.yaml` khi chạy kiểm thử tích hợp hoặc sao lưu bằng Python trên máy chủ. Chỉ cấu hình này mở PostgreSQL và Redis cho máy chủ ở 127.0.0.1, cổng 55432 và 56379. Dùng cùng tổ hợp tệp cho các lệnh sau. Bản chạy thử trên máy phát triển bật cả hai tùy chọn.

```sh
docker compose --env-file .local/phase5/runtime.env -f compose.yaml -f compose.host.yaml -f compose.observe.yaml ps
docker compose --env-file .local/phase5/runtime.env -f compose.yaml -f compose.host.yaml -f compose.observe.yaml stop
```

Dùng `up -d --wait` để mở lại. Giữ volume `trips` để bảo toàn dữ liệu. Với Docker Engine trong WSL, giữ một phiên WSL khi xem thử. Khởi động lại WSL có thể cần chạy lại lệnh mở.

| Màn hình | Cách kiểm tra |
| --- | --- |
| [Bản đồ và chatbot](http://127.0.0.1:8765) | Tạo chuyến, thử kẹt đường, tải lại và duyệt. Giữ nguyên địa chỉ và phiên trình duyệt. |
| [Trạng thái API](http://127.0.0.1:8765/readyz) | Kiểm tra `storage=postgres` và phiên bản `energy`. `/healthz` chỉ cho biết tiến trình còn đáp ứng. |
| [Grafana](http://127.0.0.1:3000/d/damdien) | Đăng nhập bằng `admin` và giá trị `GRAFANA_PASSWORD` trong tệp cục bộ. Tạo vài chuyến rồi xem độ trễ theo API và từng bước xử lý. |
| [Jaeger](http://127.0.0.1:16686) | Chọn dịch vụ `damdien-api`, tìm `POST /api/ask` và bước `lookup_manual`. Trace nằm trong RAM. |
| [Prometheus](http://127.0.0.1:9090/alerts) | Kiểm tra mất kết nối API, phản hồi 5xx và sự cố cache. Lưu ba ngày. Cảnh báo hiển thị tại máy, chưa gửi thông báo ra ngoài. |

Cấu hình chi phí tùy chọn bằng cách thêm `COMPUTE_USD_HOUR` với giá máy thực theo USD/giờ vào tệp runtime rồi tạo lại container API. Grafana lấy tổng thời gian phân loại và tra cứu nhân đơn giá chia cho 3.600, sau đó chia cho số chuyến mới cùng cửa sổ 15 phút. Đây là ước tính phân bổ theo thời gian, có cả câu hỏi ngoài chuyến và có thể đếm trùng khi chạy đồng thời. Biểu đồ để trống nếu thiếu giá hoặc chưa tạo chuyến. Không dùng để tính hóa đơn.

## Quyền và khôi phục khi lỗi

* API giới hạn JSON 2 KiB, kiểm tra Host, Origin, kiểu dữ liệu, cookie và chủ chuyến. Đường dẫn trace dùng mẫu, không đưa nội dung câu hỏi, tọa độ, ID chuyến hay cookie vào nhãn. Không mở cho mạng ngoài. Bản này chưa có TLS và xác thực danh tính nhiều người dùng.
* PostgreSQL khóa bản ghi chuyến khi thay đổi. Revision cũ nhận 409, phiên khác nhận 404. PostgresSaver dùng nhóm kết nối riêng để tránh chờ chính kết nối đang giữ khóa chuyến. Khi mất PostgreSQL, thao tác chuyến trả lỗi. Không ghi kép sang SQLite, không tự nhập dữ liệu SQLite cũ. Bản đồ truy vấn PostGIS qua `GET /api/stations/nearby?lat=10.8&lon=106.7&radius_m=15000`. Khoảng cách là đường chim bay.
* Worker không có mật khẩu PostgreSQL. Khi sẵn sàng và sau mỗi 300 giây, worker tạo snapshot gzip có chữ ký HMAC, TTL 900 giây. Redis dùng cơ sở 0 cho cache, 1 cho hàng đợi. Hai cơ sở này dùng cùng mật khẩu. Chỉ chạy một worker kèm Beat. Cache thiếu hoặc sai chữ ký sẽ dùng snapshot cục bộ. Nếu Redis mất kết nối, API tạm ngừng truy vấn cache 30 giây rồi thăm dò lại.
* Compose chỉ đọc `.local/manuals` và `.local/releases`. Nếu thiếu trọng số hoặc chỉ mục, chatbot dùng BM25. Với VF 8 Comfort hoặc thế hệ mới, bước chọn phiên bản dừng trước truy xuất khi kho chưa có nguồn phù hợp. Bản Compose không dùng API từ xa. Máy chủ Python chỉ đọc cấu hình OpenRouter nếu bật `--remote-intent`.
* [Quản lý mô hình](model_registry.md) dùng CLI MLflow riêng. Chạy đánh giá ngoại tuyến và kiểm tra drift trước khi duyệt. Sau khi đổi hoặc hoàn tác phiên bản, khởi động lại API và kiểm tra `/readyz`. Lưu riêng metadata MLflow, artifact và thư mục `.local/releases`. Không có máy chủ MLflow công khai.

<a id="kiem-thu"></a>
## Kiểm thử tích hợp

Dùng môi trường ảo riêng trong checkout. Lệnh sau dành cho PowerShell với cả ba tệp Compose đã chạy. Không dán giá trị biến ra log.

```powershell
python -m pip --cache-dir .local/pip-cache install -r requirements-prod.txt -r requirements-ops.txt -r requirements-energy.txt pytest
Get-Content .local/phase5/runtime.env | ForEach-Object {
    $name, $value = $_ -split '=', 2
    Set-Item -Path "Env:$name" -Value $value
}
$env:TEST_DATABASE_URL = $env:DATABASE_URL
$env:TEST_REDIS_URL = $env:REDIS_URL
python -B -m unittest discover -s tests -v
python -B -m pytest -q -p no:cacheprovider
python -B eval/quality_gate.py
python -B eval/production_smoke.py
python -B eval/observability_smoke.py
python -B eval/production_latency.py
python -B -m locust -f eval/locustfile.py --headless -u 50 -r 5 -t 30s --stop-timeout 12 --only-summary --exit-code-on-error 1
```

Chạy từng phép đo riêng. Bộ kiểm thử tích hợp dùng schema tạm. Smoke test, đo độ trễ và Locust tạo chuyến tổng hợp trên bản đang chạy. Nên dùng dữ liệu kiểm duyệt riêng. Khi đo `eval/manual_gate.py`, cần cài `requirements-manuals.txt`, dùng chỉ mục có sẵn và dừng API để tránh nạp hai bản mô hình. Xem [kết quả và giới hạn](eval_report.md).

## Sao lưu và diễn tập phục hồi

Dùng môi trường PowerShell trên, với `DATABASE_URL` trỏ vào bản cục bộ cần sao lưu. Hạn chế quyền đọc thư mục sao lưu. Tệp JSON chứa lịch trình, mã chủ chuyến đã băm và thông tin hội thoại rút gọn. Tệp chưa mã hóa. SHA-256 kiểm tra sai lệch so với manifest, không xác thực nguồn nếu cả hai cùng bị thay.

```powershell
$tag = python -B -m scripts.pg_vault backup
python -B -m scripts.pg_vault restore $tag --schema restore_review_01
```

Backup tạo ảnh nhất quán của bảng chuyến, nhật ký duyệt và hội thoại trong `.local/pg-backups/<tag>`. Mỗi lần phục hồi phải chọn tên schema mới. Quá trình nạp là một giao dịch. Không ghi đè schema đang chạy. Danh mục trạm được dựng lại lúc khởi động. LangGraph có thể tạo lại điểm chờ từ nhật ký sau khi kiểm tra phương án. Kiểm thử `tests/test_pg_store.py` diễn tập chuyến đang chờ duyệt, đã ghi quyết định, đã hoàn tất và dữ liệu bị hỏng.

Để kiểm tra schema khôi phục độc lập, dùng phiên PowerShell riêng, đặt `$env:PGOPTIONS = '-c search_path=restore_review_01,public'` rồi chạy `python -B -m src.api --port 8766`. Kiểm tra lại số chuyến, revision, trạng thái duyệt và chủ sở hữu trước khi quyết định chuyển đổi. Không tự chuyển lưu lượng sang bản khôi phục. Đây là sao lưu logic tại thời điểm chạy, chưa có lưu WAL liên tục hay khôi phục tới một thời điểm bất kỳ.

## GitHub Actions

[Workflow kiểm duyệt](../.github/workflows/review.yml) chạy khi push lên main hoặc mở pull request. CI tạo dữ liệu và mật khẩu tạm, chạy hai bộ test, bốn cổng đánh giá và thử ảnh Docker bằng BM25, FastAPI và Locust. Chỉ khi gọi thủ công mới xuất ảnh nén kèm SHA-256, lưu ba ngày. Workflow không triển khai hoặc đẩy ảnh lên registry.
