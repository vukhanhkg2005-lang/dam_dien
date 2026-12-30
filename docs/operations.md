# Vận hành bản SQLite tại máy

Nếu dùng Docker Compose hoặc PostgreSQL, hãy làm theo [quy trình vận hành và phục hồi Phase 5](production.md). Các lệnh `vault.py` bên dưới chỉ dành cho SQLite.

Dùng Python 3.11 trở lên. Chạy từ thư mục gốc. Tiến trình HTTP lắng nghe loopback. Cookie HttpOnly/SameSite=Strict gắn chuyến với phiên trình duyệt. SQLite lưu băm token sở hữu, trạng thái mô phỏng và tối đa sáu lượt ngữ cảnh rút gọn. Tham số có thể gồm mã trạm, xe, mức pin và thời gian sạc. Bảo vệ cả cơ sở dữ liệu, checkpoint và bản sao lưu như dữ liệu hành trình. Trace của LangGraph ghi tên node, tên và trạng thái công cụ, thời gian, số lần thử, mã lỗi an toàn và trạng thái duyệt. Nhật ký HTTP chỉ ghi loại thao tác và mã trạng thái.

Các điểm kiểm soát gồm lọc Host và Origin, giới hạn JSON, allowlist tệp tĩnh, CSP, truy vấn tham số, kiểm tra chủ chuyến theo từng thao tác, giao dịch khóa ghi và so revision. Planner và mô hình hỏi đáp không có thông tin đăng nhập hoặc lệnh shell. Bộ giả lập có sự kiện mất API trụ sạc. Khi đó chỉ xét khả năng đi thẳng an toàn và yêu cầu duyệt, hoặc dừng nếu thiếu pin.

## Sao lưu và khôi phục

```powershell
python scripts/vault.py backup
python scripts/vault.py restore <ma-vua-in> --slot restored
python -m src.server --slot restored --port 8765
```

Dừng máy chủ cũ trước khi sử dụng lại cùng cổng. Bản sao online nằm ở `.local/backups` cùng manifest SHA-256. Khi khôi phục, CLI đối chiếu hash, kiểm tra cấu trúc SQLite và tạo slot mới. Slot đích phải chưa tồn tại. Giữ nguyên trình duyệt và địa chỉ cũ để tiếp tục với cookie phiên. Bản sao TripStore gồm trạng thái hành trình, băm quyền sở hữu và nhật ký duyệt. Với một đề xuất đang chờ, máy chủ xác thực lại đề xuất rồi tái tạo checkpoint khi có thao tác duyệt. Bảo vệ bản sao bằng quyền của tài khoản hệ điều hành. SHA-256 phát hiện hỏng dữ liệu. Bản sao cùng ổ đĩa phục vụ thử khôi phục.
