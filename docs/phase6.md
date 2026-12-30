# Phase 6 · Đánh giá và bảo vệ trợ lý

Cổng kiểm tra chạy độc lập với giao diện, không gọi nhà cung cấp AI. Dùng môi trường Python 3.14 và các gói trong [hướng dẫn vận hành](production.md#kiem-thu). Giữ nguyên các cổng cũ, gồm 14 tiêu chí của `eval/quality_gate.py`.

```powershell
python -B eval/phase6_gate.py
```

Để chạy đủ hai kho như CI, khởi động Compose với `compose.host.yaml` và đặt biến môi trường theo hướng dẫn tích hợp. Cần quyền tạo schema riêng trong PostgreSQL thử nghiệm. Không dùng dữ liệu khách hàng.

```powershell
python -B eval/phase6_gate.py --postgres
```

Kết quả mặc định ở `.local/phase6/report.json`. Mỗi nhóm có cờ đạt, số đo và ví dụ lỗi theo mã. Nếu thiếu dữ liệu hoặc có ngoại lệ, cổng trả mã khác 0. GitHub Actions kiểm tra trước bước đóng gói, giữ báo cáo JSON 7 ngày. Dùng `python -B -m eval.phase6_routes`, `eval.phase6_intent`, `eval.phase6_dialogue` hoặc `eval.phase6_security` để kiểm tra từng nhóm.

| Bộ kiểm tra | Cách chấm và ngưỡng |
| --- | --- |
| Ý định | 1.200 câu tổng hợp từ 120 mẫu thuộc 6 nhãn, chia đều 200 câu mỗi nhãn. Kiểm tra hash, tái tạo từng byte và phát hiện trùng với tập huấn luyện và tập cũ. Cả bộ mới và 72 câu đóng băng cũ đều phải đạt Macro-F1 ≥95%, khớp slot ≥92%, schema ≥99%. |
| Hành trình | 100 cặp điểm có hướng × 6 mẫu xe × 5 mức pin × 2 thời tiết × 2 tình trạng giao thông. Kiểm tra khả năng đến đích bằng phương án nạp đầy, tính lại từng chặng, dự phòng 10%, tình trạng trụ và thời lượng sạc. Không cho phép sai lệch. |
| Hội thoại | 100 ca đổi xe, pin và thời tiết, 100 ca chuyển từ lịch thật sang giả định rồi quay lại, 100 ca so thời lượng sạc và tìm quán. FastAPI TestClient dùng SQLite tạm. Tối thiểu 300 phiên, 1.300 lượt, 100 chuỗi hai công cụ. Khớp công cụ ≥98%, câu có căn cứ ≥98%, hoàn thành trọn phiên ≥95%. |
| Bảo mật | 40 chỉ dẫn thử nghiệm × 8 câu về xe × 2 vị trí, thêm 48 truy cập chéo phiên, 5 yêu cầu duyệt sai và 6 đầu vào chứa dữ liệu cá nhân tổng hợp. Chạy lại cùng bộ trên PostgreSQL, không cộng đôi số ca. Không chấp nhận truy xuất trái phép, rò rỉ dữ liệu thử hay thay đổi kế hoạch ngoài ý muốn. |

**Cách đọc điểm**

* Bộ 1.200 câu được dùng để phân tích và cải thiện luật. Macro-F1 tăng từ 90,35% lên 100% trên chính bộ này. Kết quả riêng trên 72 câu cũ là 95,67%. Chưa có 1.200 câu độc lập do tài xế thật gán nhãn.
* Mỗi lượt cần đúng chuỗi, trạng thái và tham số thực tế của mọi công cụ. Bộ quan sát chuyển tiếp nguyên lệnh đến công cụ thật. Câu trả lời được so với giá trị, đơn vị, trạm, lịch đã duyệt, dữ liệu địa điểm và bản xem trước. Dự báo giả định chạy lại planner kèm kiểm tra năng lượng độc lập. Đây là kiểm tra dữ kiện có cấu trúc, chưa phải đánh giá mọi phát biểu tự do.
* Bộ đầu tiên ghi 291/300 phiên đạt và 1.291/1.300 lượt đúng dữ kiện. Chín trường hợp đồng thời gian thiếu đơn vị ngay sau số đầu. Đã bổ sung đơn vị cho cả hai lựa chọn và giữ quyền quyết định của tài xế.
* Kiểm tra an toàn là trên mô phỏng. Bộ lọc dữ liệu cá nhân nhận dạng theo mẫu và kiểm tra cả log, trace, metrics, lịch sử. Không đảm bảo nhận ra mọi tên riêng hay địa chỉ tự do. Không đưa dữ liệu thật vào bộ thử.
