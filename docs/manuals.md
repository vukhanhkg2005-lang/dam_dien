# Tra tài liệu VinFast trên máy

## Thử trên giao diện

Chọn một xe và bấm **Xe này sạc DC tối đa bao nhiêu kW?**. Khi chưa lập chuyến, nút gợi ý tự điền tên xe. Sau khi lập chuyến, chatbot nhớ mẫu xe và chủ đề giữa các lượt. Có thể hỏi lần lượt “VF 8 hỗ trợ sạc AC và DC tối đa bao nhiêu?”, “Còn bản Plus?”, “Nguồn đâu?”. Tên trang và mục tham khảo nằm dưới câu trả lời. Hai đoạn trên cùng mục chỉ hiện một liên kết. Chế độ lái xe ẩn đường dẫn và giữ tối đa 24 từ.

Nếu hỏi “Tại Long Khánh cần sạc bao lâu?”, chatbot lấy lịch từ hành trình. Nếu hỏi “Theo hãng VF 8 sạc 10–70% mất bao lâu?”, chatbot tra tài liệu. Thời gian công bố, công suất xe nhận tối đa, công suất ghi trên trụ và công suất trung bình trong mô phỏng là bốn đại lượng riêng biệt.

## Khởi động

Ứng dụng vẫn dùng được BM25 với bộ phụ thuộc chính. Để bật cả hai mô hình trên CPU, chạy từ môi trường ảo của dự án. Lần chạy đã kiểm tra dùng Python 3.14 trên Windows.

```powershell
python -m pip --cache-dir .local/pip-cache install -r requirements-manuals.txt
python -B scripts/verify_manuals.py
python -B scripts/fetch_manual_models.py
python -B scripts/build_manual_index.py
python -B eval/manual_gate.py
python -B -m src.server --offline --slot phase4-review
```

Mở [bản duyệt](http://127.0.0.1:8765/). Máy chủ nạp mô hình trước khi báo địa chỉ. Kiểm tra dòng `manuals=hybrid passages=67`. Chạy gate riêng khi đã dừng server để tránh nạp hai bản mô hình trên máy ít RAM. Tùy chọn `--offline` tắt OpenRouter kể cả khi có khóa. Liên kết tham khảo chỉ mở khi người dùng bấm. Công tắc nền bản đồ trực tuyến vẫn do người dùng điều khiển.

Khi server đã chạy, mở terminal thứ hai trong cùng môi trường và chạy `python -B eval/manual_stress.py --port 8765` để kiểm tra 50 yêu cầu đồng thời. Bài thử không dùng mã chuyến của người đang duyệt.

## Nguồn và ranh giới

Kho [Markdown](../data/manuals/) gồm 67 tóm tắt ngắn từ 11 trang tiếng Việt của VinFast, đối chiếu ngày 26/12/2026. Một số trang chặn trình tải tự động. Các đoạn được biên soạn và đối chiếu theo từng mục trên trang, có thể cần kiểm tra lại nếu hãng cập nhật sản phẩm. Kho hiện tại chưa bao phủ toàn bộ sổ tay, đời xe hoặc mã lỗi.

- Sáu trang thông số [VF 3](https://vinfastauto.com/vn_vi/dat-coc-xe-dien-vf3), [VF 5](https://vinfastauto.com/vn_vi/dat-coc-xe-dien-vf5), [VF 6](https://vinfastauto.com/vn_vi/dat-coc-xe-dien-vf6), [VF 7](https://vinfastauto.com/vn_vi/dat-coc-xe-dien-vf7), [VF 8](https://vinfastauto.com/vn_vi/dat-coc-xe-vf8), [VF 9](https://vinfastauto.com/vn_vi/dat-coc-xe-vf9).
- [Trạm sạc](https://vinfastauto.com/vn_vi/tram-sac-oto-dien) và [chuẩn đầu nối](https://vinfastauto.com/vn_vi/cac-loai-cong-sac-o-to-dien).
- [Hỏi đáp về xe](https://vinfastauto.com/vn_vi/cau-hoi-thuong-gap/cau-hoi-xe-o-to), [pin và bộ sạc](https://vinfastauto.com/vn_vi/cau-hoi-thuong-gap/cau-hoi-xe-o-to/thue-pin-va-sac-pin) và [FAQ VF 9](https://vinfastauto.com/vn_vi/cau-hoi-thuong-gap/cau-hoi-xe-o-to/san-pham/vf-9). Với VF 9, bot nêu tình trạng thiếu số liệu DC thay vì suy từ thời gian sạc.

Tài liệu được lưu theo mẫu `mã | phiên bản xe | chủ đề | mục nguồn | tiêu đề`. Mỗi đoạn tự chứa điều kiện áp dụng và tối đa 24 từ. Bộ đọc chặn URL ngoài miền cho phép, phiên bản không hỗ trợ và sai khác SHA-256 với [manifest](../data/manuals/manifest.json). Manifest dùng để phát hiện sai khác so với phiên bản Git đã duyệt. Thay đổi đồng thời cả tài liệu và manifest cần được rà soát khi review mã.

## Đường đi của một câu hỏi

1. LangGraph kiểm tra phạm vi và nhận ra yêu cầu hỏi tài liệu. Xe nêu đích danh được ưu tiên. “Xe của tôi” trỏ về cấu hình chuyến. Câu tiếp nối kế thừa phiên bản vừa tra cứu. Mẫu không ghi phiên bản dùng mặc định của danh mục. Câu so sánh nhiều mẫu cần hỏi lại từng xe.
2. `lookup_manual` chỉ đọc dữ liệu đã duyệt. BM25 chuẩn hóa dấu và thêm từ khóa theo chủ đề. [BGE-M3](https://huggingface.co/onnx-community/bge-m3-ONNX) mã hóa câu gốc và các đoạn tài liệu thành vector CLS chuẩn hóa 1.024 chiều. Qdrant tìm theo cosine trong RAM. Phạm vi kết quả chỉ gồm tài liệu đúng xe và tài liệu chung.
3. Reciprocal Rank Fusion cộng `1 / (60 + hạng)` cho tối đa mười kết quả mỗi kênh. [BGE-reranker-v2-m3](https://huggingface.co/onnx-community/bge-reranker-v2-m3-ONNX) chấm lại hai ứng viên đầu với câu gốc và tối đa 20 từ đầu mỗi đoạn gồm cả tiêu đề. Câu trả lời dùng toàn văn đoạn đã kiểm tra.
4. Bộ kiểm tra chỉ nhận bằng chứng thuộc sáu ứng viên đầu, đúng loại sạc, phiên bản, chu trình thử và điều kiện liên quan. Câu hỏi ghép cần đủ cả hai bằng chứng. Khi thiếu, bot báo chưa xác nhận được. Khi người dùng hỏi lại nguồn, máy chủ mở các mã đoạn của lượt trước trong cùng chuyến.
5. Bộ tổng hợp ghép nguyên đoạn đã biên soạn và gắn nguồn. Bản local dùng cách trả lời trích xuất để giữ số liệu và điều kiện. Không gửi câu hỏi hay đoạn tài liệu cho LLM ngoài. Câu hỏi gốc chỉ tồn tại trong bộ nhớ của yêu cầu và trang đang mở. SQLite lưu chủ đề, phiên bản và mã đoạn công khai. Công cụ không ghi kế hoạch, không duyệt thay tài xế.

## Khôi phục và vận hành

Hai model INT8 và tokenizer tải tổng cộng khoảng 1,17 GB. Revision, dung lượng và SHA-256 nằm trong [manifest mô hình](../src/manual_weights.py). Cache nằm tại `.local/manuals/`. Dữ liệu vector được nạp với `allow_pickle=False`, kiểm tra phiên bản nội dung, kích thước và chuẩn vector. Qdrant khởi tạo lại trong RAM từ tệp NPZ. Cache có thể dựng lại từ Git và hai bản trọng số đã ghim.

Nếu máy thiếu mô hình, chỉ mục cũ hoặc bộ suy luận đang bận quá 200 ms, bot chuyển sang BM25 và vẫn kiểm tra bằng chứng. API trả `retrieval` bằng `hybrid`, `bm25` hoặc `reference` khi có nguồn. Nếu tài liệu hỏng, tra cứu dừng, các chức năng tính hành trình vẫn dùng được. Không tự tải tệp lúc người dùng đặt câu hỏi.

Khi cập nhật, người duyệt đối chiếu trang hãng, kiểm tra phiên bản và chỉnh tệp Markdown. Chỉ sau khi đối chiếu mới chạy `python -B scripts/verify_manuals.py --reviewed-on YYYY-MM-DD`, xem diff, dựng lại chỉ mục, chạy gate và khởi động lại máy chủ. Muốn quay về bản trước, khôi phục cùng phiên bản thư mục tài liệu và manifest đã duyệt rồi dựng lại chỉ mục. Dữ liệu chuyến dùng [quy trình sao lưu riêng](operations.md).
