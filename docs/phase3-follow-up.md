# Phase 3: kết quả và việc tiếp theo

Trạng thái ngày 2026-12-01. Tiếp tục theo phạm vi hiện tại; không cần thêm
agents hoặc đổi model chỉ để xử lý các việc dưới đây.

## Cấu hình và kết quả đã đo

- Tạo claim: Anthropic Haiku; người dùng duyệt claim trước khi phân tích.
- Kiểm chứng: hybrid RRF, top-5, DeBERTa fine-tuned chạy ONNX trên CPU;
  embedding prefix để trống. Thiếu model hoặc lỗi retrieval làm job thất bại.
- Trên corpus 15 filing / 2.289 chunk, báo cáo test 100 claim cũ cho hybrid
  macro-F1 0,615, accuracy 0,610 và p50 3,6 giây/claim. Lexical đạt 0,557,
  0,550 và 2,2 giây/claim. Khoảng tin cậy rộng; test set còn nhỏ.
- Trên corpus 5 filing, cùng retrieval, DeBERTa fine-tuned đạt macro-F1 0,717,
  so với 0,518 của DeBERTa zero-shot và 0,227 của LLM baseline. Không so trực
  tiếp các chỉ số này với corpus 15 filing như thể dữ liệu không đổi.
- Trích dẫn giờ hiển thị toàn bộ chunk được chọn, và pipeline version tăng để
  không lấy lại quote ngắn từ cache. Phán quyết và cách chọn chunk không đổi.
  Đối chiếu lại 45 kết quả cũ: 22 quote ngắn chứa đủ mẫu gold, so với 32
  chunk đầy đủ. Chạy lại thật 5 ca trước đây bị cắt thiếu: 5/5 quote mới chứa
  mẫu và phán quyết không đổi. Đây là phép khớp mẫu, không chứng minh nội dung
  hỗ trợ kết luận. Chưa chạy lại toàn bộ 100 claim sau thay đổi quote.
- Các báo cáo gốc nằm tại `eval/reports/`; xem `eval/README.md`. Các kết quả
  prefix cũ bị ghi đè trước khi sửa tên report nên cần chạy lại nếu muốn xác nhận.

## Ưu tiên tiếp theo

1. **Độ tin cậy của trích dẫn.** Điều tra các trường hợp sai, tách lỗi không
   tìm thấy chunk chứa bằng chứng và lỗi verifier chọn sai chunk trong top-5.
   Đánh giá cả chunk, quote, đúng kỳ báo cáo và phán quyết; kiểm tra thủ công
   vì khớp chuỗi hay số không đảm bảo claim được chứng minh. Chọn thay đổi nhỏ
   dựa trên lỗi thực tế, so sánh với baseline trên dev rồi kiểm tra test.
2. **Thử giao diện thật.** Xác nhận đầy đủ luồng tạo claim, duyệt, phân tích,
   xem nguồn và retry khi lỗi. Chưa có xác nhận bằng trình duyệt cho các sửa
   đổi mới nhất. Không xem kết quả một vài claim là đánh giá toàn diện.
3. **Đánh giá claim do Haiku tạo.** Thử thesis đa dạng, xem claim có bám ý
   người dùng và kiểm chứng được không; đo thời gian và chi phí API thực tế.
   Eval verifier không đo chất lượng trích claim.
4. **Bàn giao model.** Model DeBERTa không nằm trong Git và chưa có nơi tải;
   chọn cách chia sẻ hoặc kiểm tra hướng dẫn train từ bản clone sạch. Không
   train hoặc cài torch trên máy local; đọc quy định GPU trong AGENTS.md.
5. **Nhãn section.** Phương án gán theo header gần nhất trong toàn filing chưa
   áp dụng. Cần lọc mục lục, phân biệt 10-K với 10-Q, kiểm tra mẫu và sao lưu
   nhãn cũ trước khi cập nhật. Không tự xóa hoặc ingest lại dữ liệu.

## Giới hạn vận hành

- `ANTHROPIC_API_KEY` phải ở môi trường hoặc `.env`, không đưa key vào Git.
- Trích dẫn là đoạn thật nhưng có thể không hỗ trợ verdict; UI yêu cầu đối
  chiếu filing. Đừng mô tả hệ thống như luôn trích đúng hoặc dùng làm căn cứ
  duy nhất cho quyết định đầu tư.
- Không tự động push. Kiểm tra trạng thái branch và worktree trước khi tiếp tục.
