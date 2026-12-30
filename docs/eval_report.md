# Báo cáo quality gate · Dặm điện

## Phase 5 · FastAPI, PostgreSQL và kiểm thử vận hành

Đo ngày 29–30/12/2026 trên AMD Ryzen 5 5600H, Windows 11, Python 3.14.8. Bản Docker dùng Ubuntu WSL, 6,7 GiB RAM cấp cho WSL, một tiến trình API, PostgreSQL/PostGIS, Redis, một worker Celery, Jaeger, Prometheus và Grafana. [Hướng dẫn chạy lại](production.md) · [GitHub Actions trên mã ứng dụng c48f053](https://github.com/vukhanhkg2005-lang/dam_dien/actions/runs/52477669310)

### Kết quả chức năng

| Phép thử | Kết quả |
| --- | --- |
| unittest và pytest với PostgreSQL và Redis | 125/125 ở lần đầu. Sau khi hợp nhất hai test bổ sung, máy cục bộ và [GitHub Actions](https://github.com/vukhanhkg2005-lang/dam_dien/actions/runs/52667956446) đều đạt 127/127 trên mỗi trình chạy, cùng một bộ test. Pytest ghi 272 cảnh báo, chủ yếu từ thư viện MLflow. |
| Gate gốc dùng máy chủ SQLite | 14/14. Macro-F1 0,9567, schema 72/72, slot 70/72. Tập test giữ nguyên SHA-256 `030e8abf3a7652251c8c18a80ecf48c72acf18f7a584c5bbb45d0d8ba649b5d5`. |
| Hành trình mô phỏng | 96/96 hoàn thành, 0/126 phương án vi phạm trong bộ thử, 57/57 lượt duyệt nhất quán, 50/50 yêu cầu đồng thời, 6/6 sự cố liên tiếp. |
| Hội thoại | 60 phiên, 336/336 lượt khớp công cụ, 348 lần gọi. |
| Cao tốc và dự phòng | 1.200 trường hợp cao tốc, 103 bị chặn. 14.400 trường hợp theo chiến lược, qua 6 kiểm tra rủi ro. |
| Tra tài liệu | 60/60, trong đó 45/45 câu có nguồn chính xác. Top 1 sau xếp hạng lại 42/45, top 3 đạt 45/45. |
| VF 8 | Hai kiểm thử tái hiện lỗi nhận 149 kW của Eco trước khi sửa. Sau sửa, cả BM25 và API có chỉ mục hybrid đều báo thiếu tài liệu cho Comfort và thế hệ mới. Câu hỏi về Eco vẫn dẫn `vf8-base-peak`. Kiểm tra bổ sung bao phủ cả truy vấn ngoài chuyến và yêu cầu nguồn sau khi chuyển phiên bản. |
| Kiểm tra vận hành | API tải lại đúng phương án, từ chối phiên khác và quyết định cũ. PostGIS tìm đúng trạm. Danh mục giải nén khớp dữ liệu gốc. Jaeger nhận span gọi công cụ. Grafana truy vấn thành công 6 biểu đồ. |
| Khôi phục | Đã kiểm tra schema riêng, khôi phục hội thoại và quyết định đang xử lý, phát hiện bản sao bị sửa, từ chối ghi đè schema. Chưa đo thời gian phục hồi cả hạ tầng hoặc lượng dữ liệu có thể mất giữa hai bản sao. |

### Độ trễ và tải

P95 tính bằng ms. Gate gốc và [bài đo FastAPI](../eval/production_latency.py) dùng hai giao thức riêng. FastAPI chạy ba lượt làm nóng rồi đo 60 lần mỗi thao tác từ máy Windows, tính cả đọc và giải mã JSON. Mỗi chuyến thử dùng VF 5, pin 25%, đặt sự cố kẹt xe, duyệt rồi hỏi về thời gian sạc. Các câu hỏi trong bảng không chạy mô hình tra tài liệu.

| Bài đo | Lập chuyến | Đổi tuyến | Duyệt | Hỏi đáp |
| --- | ---: | ---: | ---: | ---: |
| Gate gốc SQLite 29/12 | 42,20 | 56,49 | — | 35,63 |
| Gate gốc SQLite 30/12 sau hợp nhất | 54,01 | 63,31 | — | 44,19 |
| FastAPI tuần tự 29/12 | 79,92 | 105,28 | 41,46 | 75,25 |
| FastAPI tuần tự 30/12 sau khởi động lại | 83,83 | 117,05 | 52,97 | 77,83 |
| Locust 29/12, đợt 1, 0 lỗi/746 yêu cầu | 510 | 510 | 640 | — |
| Locust 29/12, đợt 2, 0 lỗi/784 yêu cầu | 250 | 530 | 340 | 220 |
| Locust 30/12, 0 lỗi/728 yêu cầu | 300 | 1.100 | 640 | 530 |

[Locust 2.47.0](../eval/locustfile.py) chạy trong Docker trên cùng máy, tăng 5 người dùng mỗi giây đến 50, tổng 30 giây, nghỉ 1–3 giây giữa các câu hỏi. Mỗi người dùng tạo và duyệt một chuyến. Bảng dùng thống kê cuối phiên của Locust, P95 làm tròn theo nhóm thời gian. Cả ba lần đều duyệt được 50/50 chuyến. Mốc 300 ms cho lập và đổi tuyến, 500 ms cho hỏi đáp đạt ở tải tuần tự. **Chưa duy trì được các mốc này khi tải dồn.** Thử cấp bốn đối tượng PostgresSaver dùng chung nhóm kết nối cho kết quả đổi tuyến 560 và 480 ms. Giữ thiết kế ban đầu do chưa thấy cải thiện ổn định.

Khi đồng thời nạp hai bản mô hình, gate hybrid đạt P95 763,13 ms và trượt mốc 500 ms. Chạy riêng theo quy trình đạt 442,03 ms. Phép thử `eval/manual_stress.py` trên FastAPI dùng 50 yêu cầu cùng lúc từ 29 câu hỏi khác nhau. 50/50 câu có nội dung và nguồn đúng, gồm 2 hybrid và 48 BM25. Độ trễ lớn nhất 5.217,61 ms. Không suy rộng số đo tuần tự cho tải đồng thời.

### Đối chiếu trên máy GitHub Actions

[Job 162991977984](https://github.com/vukhanhkg2005-lang/dam_dien/actions/runs/52667956446/job/162991977984) chạy ngày 30/12 trên Ubuntu, Python 3.14 và Docker. CI dùng BM25, không nạp trọng số ONNX và không bật ba dịch vụ quan sát. Phiên đo này khác máy, cấu hình và phiên bản Locust nên chưa thể quy nguyên nhân chênh lệch cho riêng một yếu tố.

| P95 tính bằng ms | Lập chuyến | Đổi tuyến | Duyệt | Hỏi đáp |
| --- | ---: | ---: | ---: | ---: |
| FastAPI tuần tự, 60 lần mỗi thao tác | 11,51 | 18,79 | 12,72 | 11,53 |
| Locust 2.48.0, 50 người dùng, 0 lỗi/792 yêu cầu | 68 | 150 | 69 | 22 |

### Phạm vi bằng chứng mô hình

Đã đăng ký, kích hoạt, kiểm tra drift và hoàn tác bằng kho MLflow thử nghiệm riêng. Đối chiếu cùng một cặp mô hình trên 61 chuyến BMW i3 cho MAE 2,07879 kWh/100 km, P80 bao phủ 49/61 và P95 bao phủ 58/61. Độ lệch giữa hai bản trên 465 đoạn bằng 0 theo dự kiến. Phép thử này chỉ kiểm chứng quy trình phát hành. Chưa có bằng chứng cải thiện dự báo cho xe VinFast từ dữ liệu thực địa. [Quản lý phiên bản](model_registry.md)

## Phase 4 · Tra tài liệu có nguồn

Đo ngày 26/12/2026 với mã ứng dụng tại `7656328` trên Windows, AMD Ryzen 5 5600H, CPU, Python 3.14.8. Máy chủ chạy trên loopback. Hai mô hình INT8 chạy bằng ONNX Runtime. [Cách chạy lại và phạm vi nguồn](manuals.md) · [60 câu gán nhãn](../data/eval/manuals.jsonl) · [Gate](../eval/manual_gate.py)

### Khả năng tìm đúng đoạn

Trong 45 câu có bằng chứng, đo thứ hạng của đúng mã đoạn trên câu hỏi gốc với phạm vi xe đã gán nhãn. Bảng này tách riêng bước tìm kiếm, chưa chấm phân loại câu hỏi và chuẩn hóa phiên bản.

| Phương pháp | Đúng top 1 | Trong top 3 | MRR |
| --- | ---: | ---: | ---: |
| BM25 | 38/45 | 44/45 | 0,9032 |
| BGE-M3 + Qdrant | 41/45 | 45/45 | 0,9556 |
| Hợp nhất RRF | 40/45 | 45/45 | 0,9444 |
| RRF và BGE-reranker | 42/45 | 45/45 | 0,9667 |

RRF đứng riêng thấp hơn BGE-M3 một câu ở top 1. Xếp hạng lại giúp tăng bốn câu so với BM25. Ba câu chưa đứng đầu cho thấy cần kiểm tra thêm điều kiện áp dụng trước khi đưa thông số cho tài xế.

### Hành vi qua HTTP

Đầu vào gồm câu gốc, mã chuyến, phiên bản và cờ lái xe. Bot tự giải quyết ngữ cảnh, chọn công cụ và thêm từ khóa theo trường cần tra. Gate kiểm tra việc gọi công cụ thật, nội dung trả về, mã đoạn, mục nguồn và đường dẫn. Bộ đo dừng nếu thiếu một trong hai mô hình.

| Tiêu chí | Kết quả |
| --- | ---: |
| Trả đúng đoạn và trích dẫn, chạy hybrid | 45/45 |
| Báo thiếu bằng chứng, không gán nguồn | 8/8 |
| Chặn chỉ dẫn giả | 3/3 |
| Dùng đúng nhóm công cụ hành trình | 4/4 |
| Giữ nguyên chuyến qua GET sau mỗi câu | 60/60 |
| Phản hồi lái xe ≤ 24 từ | 30/30 |
| P95 HTTP của riêng 45 câu tra tài liệu, sau khi nạp mô hình | 396,74 ms |

Đây là tập hồi quy nội bộ đã dùng để phân tích lỗi, có 45 câu đối chiếu với các đoạn tóm tắt được biên soạn trong kho. Chưa đo trên hội thoại thực tế của tài xế. Đúng nguồn ở đây nghĩa là khớp đoạn đã duyệt tại thời điểm chốt dữ liệu. Gate không truy cập trang hãng mỗi lần chạy. Bản này chưa dùng LLM sinh câu hoặc Ragas làm giám khảo.

### Hồi quy ứng dụng

- Chạy `python -B eval/manual_stress.py` sau khi server nạp mô hình. 50/50 yêu cầu đồng thời trả đúng dữ kiện và nguồn trên 29 câu khác nhau, gồm 4 lượt hybrid và 46 lượt chuyển sang BM25. Yêu cầu chậm nhất mất 3,07 giây. Mốc P95 ở bảng trên đo tuần tự khi máy đã nạp mô hình.
- Hội thoại đạt 60/60 phiên, 336/336 lượt đúng công cụ và tham số, 348 lệnh gọi. Thử trên giao diện đã xác nhận câu hỏi tiếp nối khi lái xe, ẩn liên kết và hiển thị hai nguồn cho câu hỏi ghép về loại trụ và công suất xe.
- `unittest` và `pytest` cùng qua 106/106 bài. Gate chính qua 14/14. Bộ 72 câu đóng băng giữ nguyên SHA-256, Macro-F1 0,9567, schema 100%, slot 97,22%.
- Hoàn thành 96/96 kịch bản, 0/126 phương án vi phạm, 57/57 quyết định nhất quán, 50/50 yêu cầu đồng thời và 6/6 sự cố liên tiếp. P95 lập kế hoạch 47,55 ms, đổi kế hoạch 47,37 ms, hỏi đáp hành trình 37,54 ms. Các số này thuộc gate chính, tách riêng nhánh tài liệu.
- Bộ cao tốc qua 1.200 trường hợp. Kiểm tra rủi ro khớp bản phát hành trên 14.400 trường hợp chiến lược.

## Phase 3 hiệu chỉnh sai số và lập lịch theo rủi ro

Kiểm tra tại `02ed26d` trên Windows 11, Ryzen 5 5600H, 12 luồng logic, Python 3.14.8. Chỉ chạy trên máy, không gọi OpenRouter. [Phương pháp và cách tái tạo](risk.md) · [Dự báo ngoài tập huấn luyện](../eval/risk_calibration.json) · [Kết quả mô phỏng](../eval/risk_results.json)

### Phân tích mô hình

| Mô hình | MAE gộp theo chuyến BMW i3, kWh/100 km |
| --- | ---: |
| Mức tiêu hao cố định học từ các chuyến huấn luyện | 3,313 |
| Ridge chỉ dùng tốc độ | 2,772 |
| Ridge dùng tốc độ và nhiệt độ | 2,079 |

MAE giảm 37,3% so với mức cố định. Cách tính gộp chỉ xét các cửa sổ được giữ lại trong mỗi chuyến. Kiểm tra chéo lồng nhau với 1.830 cặp chuyến bị loại khi học. Khoảng dự báo hai phía danh nghĩa 95% bao phủ **58/61 chuyến (95,08%)**, nằm trong mục tiêu 93–97%. Chiều rộng trung bình **16,57 kWh/100 km** cho thấy độ bất định còn lớn. Hai ngưỡng trên một phía P80 và P95 bao phủ tương ứng 49/61 và 58/61 chuyến.

Chưa có tập đo độc lập trên VinFast ở Việt Nam. Mục tiêu sai số pin khi tới trạm ≤ 3 điểm phần trăm và kiểm định ngoài mẫu trên xe, tuyến mới vẫn chưa đo được. Không suy ra hai tiêu chí đó từ sai số kWh/100 km.

### So sánh lịch trên cùng nhóm chuyến

100 cặp điểm có hướng × 6 mẫu xe × 2 thời tiết × 4 mức pin (25%, 43%, 58%, 82%) tạo 4.800 cấu hình. Dùng mức tiêu hao tham chiếu của từng xe. Ba lịch tạo **14.400 trường hợp**. Phép kiểm tra độc lập dựng lại năng lượng từng chặng, tính khả năng tới đích và tính pin sau sạc trực tiếp từ công suất và thời gian. Trong 831.979 lượt mô phỏng sai số, tổng số lần vi phạm trước và sau khi sạc của từng lịch đều khớp với bộ đếm của ứng dụng. Không phát hiện sai khác về tính khả thi hoặc mức dự phòng của lịch theo ngân sách đã chọn.

| Lịch | Lập được / 4.800 | Bị chặn | Lượt mô phỏng sai số |
| --- | ---: | ---: | ---: |
| Nhanh | 4.596 | 204 | 280.356 |
| Cân bằng | 4.571 | 229 | 278.831 |
| Thận trọng | 4.472 | 328 | 272.792 |

Chỉ đối chiếu chi phí và số lần thiếu pin trên **1.421 cấu hình** mà lịch Nhanh cần sạc và cả ba lịch đều khả thi. Mỗi phương án thử trên cùng 1.421 × 61 = 86.681 tổ hợp cấu hình và sai số. Đối chứng bổ sung cố định trạm như lịch Nhanh và ở lại thêm 5 phút mỗi lần sạc.

| Lịch | Lượt dưới 10% pin / 86.681 | Tỷ lệ mô phỏng | Tăng trung bình | Chuyến vi phạm khi hao thêm 5% / 1.421 | Khi hao thêm 10% / 1.421 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Nhanh | 21.454 | 24,75% | 0 phút | 1.370 | 1.420 |
| Cân bằng | 14.420 | 16,64% | 2,05 phút | 0 | 1.344 |
| Nhanh và thêm 5 phút/trạm | 10.258 | 11,83% | 5,73 phút | 38 | 224 |
| Thận trọng | 2.646 | 3,05% | 15,32 phút | 0 | 0 |

Lịch Cân bằng giảm 32,79% số lượt xuống dưới ngưỡng so với lịch Nhanh trong phân phối mô phỏng. Lịch Thận trọng giảm 87,67% nhưng mất thêm 15,32 phút trung bình và chặn thêm 124 cấu hình trên toàn bộ tập. Hai cột cuối dùng mức tiêu hao cao hơn **ngân sách của lịch Nhanh** 5% hoặc 10%, tức hệ số 1,134 và 1,188 trước làm tròn. Mức 1,188 vượt ngưỡng 1,1368 của lịch Cân bằng. Vì thế số lần vi phạm của lịch này tăng mạnh ở phép thử thứ hai.

Đây là phép thử độ nhạy, giữ nguyên thời lượng và trạm, không có can thiệp giữa hành trình. Mỗi lượt chỉ đếm lần vi phạm đầu tiên. Các tỷ số sai số BMW dùng để chọn ngưỡng cũng được dùng lại khi so sánh. Số lượt không đại diện cho số chuyến thực địa độc lập hoặc xác suất mất an toàn trên VinFast.

### Hồi quy và trải nghiệm

| Kiểm tra | Kết quả |
| --- | --- |
| unittest và pytest | Cùng 93/93 ca, gồm 84 ca Phase 2 |
| `eval/quality_gate.py` | 14/14, Macro-F1 0,9567, schema 100%, slot 97,22% |
| Kịch bản gốc | Hoàn thành 96/96, vi phạm 0/126 phương án, duyệt 57/57, chế độ lái xe 96/96 |
| Tải và sự cố | 50/50 yêu cầu đồng thời, 6/6 sự cố liên tiếp |
| P95 lập lịch / đổi lịch / hỏi đáp | 56,34 / 60,75 / 39,21 ms, mỗi nhóm 60 yêu cầu sau 5 lần làm nóng |
| `eval/dialogue.py` | 60/60 hội thoại, 336/336 lượt khớp và giữ nguyên chuyến |
| `eval/highway_gate.py` | 1.200/1.200 trường hợp, 1.097 lịch hợp lệ và 103 bị chặn đúng |
| `eval/risk_gate.py` | 6/6 tiêu chí, mã thoát 0 |

P95 là một lần chạy bộ HTTP gốc trên loopback. Các số này không đo độ trễ riêng của màn hình so sánh. Trên trình duyệt, thử VF 5 Plus pin 58%, 100 km/h, 25 °C và trời khô từ TP.HCM đi Phan Thiết. Lịch Nhanh có 15/61 lượt xuống dưới ngưỡng trước lần sạc đầu. Chuyển sang Cân bằng đổi trạm đầu từ Long Khánh sang Long Thành, tăng 7 phút và còn 0/61 lượt dưới ngưỡng trước trạm đầu, 10/61 sau khi sạc. Tải lại giữ thẻ chờ duyệt. Sau khi duyệt, web và chatbot cùng báo 16/61, 10/61 và 2/61 cho ba lịch.

## Phase 2 dự báo tiêu hao cao tốc

Mã kiểm tra tại `8ac47f5`, mô hình `14a7fe6eab26`. Chạy local trên Windows 11, Python 3.14.8, 12 luồng logic. Các bài đo HTTP dùng loopback và SQLite riêng, không gọi dịch vụ phân loại từ xa.

### Đo sai số trên dữ liệu chạy thực

[Kết quả chi tiết](../eval/highway.json) được tái tạo bằng `python -B scripts/train_highway.py --check`. Kiểm tra chéo theo chuyến BMW i3 với 61 lần giữ riêng từng chuyến. Từ 100 km/h, 141 đoạn một phút thuộc 40 chuyến có MAE **4,65 kWh/100 km**, so với **6,35** khi dùng một mức cố định và **5,11** khi dùng mức theo dải 20 km/h. MAE gộp theo chuyến lần lượt là 3,34, 5,29 và 3,60.

Từ 120 km/h, chỉ có 44 đoạn của 18 chuyến. Sai số gộp theo chuyến cao hơn cách tính theo dải, 2,96 so với 2,64. Độ chính xác trên VinFast tại Việt Nam chưa được đo. [Nguồn, cách tính và phân tích độ bất định](energy.md).

### Kiểm thử tích hợp trên dữ liệu bản đồ

`python -B eval/highway_gate.py` kiểm tra 100 cặp điểm có hướng × 6 mẫu xe × 2 cấu hình. Có **612/1.200** trường hợp có đoạn cao tốc trong bản đồ. Trong số đó, 306 trường hợp tăng mức tiêu hao dùng để lập lịch. Tất cả 1.097 phương án đã lập qua kiểm tra độc lập từng chặng. Cả 103 trường hợp bị chặn đều không đủ dự phòng theo phép kiểm tra khả năng đi tới đích. Không phát hiện sai khác. Đây là kiểm thử tính nhất quán với ràng buộc mô phỏng.

Thử VF 5 Plus từ TP.HCM tới Phan Thiết, trời khô, 25 °C, xuất phát với 58% pin. Tiêu hao trong bảng chỉ tính trên 85,9 km cao tốc. Tầm đi và lịch sạc dùng chi phí toàn tuyến có dự phòng.

| Tốc độ giả định | Điện cao tốc | Tỷ lệ dung lượng | Tầm đi tới ngưỡng 10% | Lịch dừng sạc |
| --- | ---: | ---: | ---: | --- |
| 90 km/h | 13,29 kWh | 35,7% | 98 km | Long Khánh 33 phút |
| 100 km/h | 14,82 kWh | 39,8% | 98 km | Long Khánh 33 phút |
| 110 km/h | 16,51 kWh | 44,4% | 93 km | Long Thành 30 phút, Long Khánh 10 phút |
| 120 km/h | 18,36 kWh | 49,3% | 89 km | Long Thành 25 phút, Long Khánh 18 phút |

Trên web, tải lại giữ đúng cấu hình 120 km/h. Đổi sang VF 3 hạ giới hạn mô phỏng xuống 100 km/h. Chọn Chợ Bến Thành → Chợ Cần Thơ ẩn thanh tốc độ do snapshot chưa gắn nhãn cao tốc. Trợ lý tính chênh lệch 5,07 kWh giữa 90 và 120 km/h. Kiểm tra thêm câu tiếp nối “Thế còn 110?” trả 16,51 kWh và giữ nguyên lịch.

### Hồi quy

| Kiểm tra | Kết quả |
| --- | --- |
| unittest và pytest | Cùng 84/84 ca, gồm 73 ca Phase 1 |
| `python -B eval/quality_gate.py` | PASS 14/14, mã thoát 0, Macro-F1 0,9567, schema 100%, slot 97,22% |
| LangGraph và an toàn | Hoàn thành 96/96, vi phạm 0/126, duyệt 57/57, trả lời lái xe ≤ 24 từ 96/96 |
| Tải và sự cố | 50/50 yêu cầu đồng thời và 6/6 sự cố liên tiếp |
| P95 lập lịch / lập lại / hỏi đáp | 52,41 / 57,61 / 47,50 ms, mỗi nhóm 60 yêu cầu sau 5 lượt làm nóng |
| `python -B eval/dialogue.py` | 60/60 hội thoại, 336/336 lượt khớp và giữ nguyên chuyến, 348 lần gọi công cụ |

Các số đo P95 dùng bộ thử HTTP gốc để kiểm tra hồi quy. Bộ 1.200 trường hợp kiểm tra dự báo qua lớp dịch vụ. Giữ nguyên tập NLU và các ngưỡng ban đầu.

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
