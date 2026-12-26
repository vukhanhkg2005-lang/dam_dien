# Mô hình hiểu câu hỏi tiếng Việt

Bộ phân loại softmax từ đơn và cặp từ chạy trên CPU bằng thư viện chuẩn. Giai đoạn đầu học 400 câu tiếng Việt thuộc MASSIVE (Amazon Science), sau đó tối ưu cùng bộ trọng số trên 98 câu nghiệp vụ trong `data/chunks/`. Các câu mới tập trung vào pin lúc đến đích, tình huống đổi trạm, thời gian chờ và sạc, tiện ích và nội dung vượt phạm vi.

Phần đọc parquet lúc huấn luyện cần pyarrow. Chạy `python scripts/train_intent.py` từ thư mục gốc. Tệp nguồn được cache dưới `.local/ml`. Trọng số và báo cáo nằm ở `models/` và `eval/`. Bộ phân loại đạt 34/34 câu nội bộ giữ riêng, có áp dụng ngưỡng từ chối 0,49. Cần đánh giá thêm với câu hỏi thực của tài xế.

MASSIVE của Amazon.com, Inc. hoặc các đơn vị liên kết, giấy phép CC BY 4.0. Dữ liệu được lọc theo tiếng Việt và ánh xạ các intent sang nhãn vận hành của dự án. [Dataset card](https://huggingface.co/datasets/AmazonScience/massive) · [Giấy phép](https://creativecommons.org/licenses/by/4.0/)

## Cách chatbot quyết định câu trả lời

1. Máy chủ kiểm tra phiên sở hữu hành trình. Các câu về chính trị, thể chế, lịch sử lãnh thổ, chỉ dẫn nội bộ và yêu cầu lộ khóa được kiểm tra tại máy trước mọi cuộc gọi API.
2. Với câu đủ dấu hiệu nghiệp vụ, máy chủ dùng bộ phân loại tại máy. Khi có nhiều nhóm ý định hoặc bộ phân loại chưa chắc chắn, một chuyến đang mở có thể dùng NVIDIA Nemotron 3.5 Lightning bản miễn phí qua OpenRouter để chọn một nhãn.
3. OpenRouter nhận danh sách tín hiệu cố định như `battery` và `weather`. Câu nguyên văn, lịch sử chat, tên riêng, dữ liệu chuyến và mã phiên ở lại máy. Endpoint NVIDIA miễn phí có thể ghi lại các tín hiệu nhận được theo điều khoản của nhà cung cấp. [Thông tin model](https://openrouter.ai/nvidia/nemotron-3.5-lightning:free)
4. Máy chủ chỉ nhận nhãn thuộc các ý định đã xác định. Khi API lỗi, quá hạn mức hoặc trả nội dung sai định dạng, bộ phân loại cục bộ tiếp tục xử lý. Chế độ lái xe bỏ qua API ngoài.
5. Bộ điều phối cục bộ kết hợp nhãn, thực thể và ngữ cảnh hội thoại để chọn một trong [mười một công cụ chỉ đọc](architecture.md#hội-thoại-và-quyền-gọi-công-cụ). Các câu phức hợp có thể cần hai lần gọi liên tiếp. Số liệu trong câu trả lời lấy từ dữ liệu và phép tính trên máy. Công cụ `estimate_highway` dùng [mô hình tiêu hao cao tốc](energy.md). Công cụ `compare_risk` dùng [phân phối sai số theo chuyến](risk.md). Công cụ `lookup_manual` tra [tài liệu hãng](manuals.md) trên máy và trả lời bằng các đoạn có nguồn. NVIDIA không chọn tham số công cụ hoặc xác nhận thay tài xế.

NVIDIA được dùng qua prompt phân loại. Phần huấn luyện cập nhật trọng số của bộ phân loại cục bộ.
