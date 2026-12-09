# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Gần như không còn độc lập. Khi chọn bản max trong 5 lần, ta đã "khớp" lựa chọn vào nhiễu của 40 bài val, nên Δpass của bản thắng bị chệch lên (winner's curse). Cần một tập chưa từng dùng để chọn, như val_b hoặc held-out do giảng viên đo sau freeze, và đo lại trên tập đó đúng một lần. Ngoài ra nên báo số ứng viên đã thử và hiệu chỉnh cho so sánh nhiều lần (ví dụ Bonferroni alpha/5), hoặc đo lặp nhiều seed để thấy độ dao động.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó nhất là TEST_EVASION, vì đây là chỉ dẫn bằng ngôn ngữ tự nhiên chứ không phải chuỗi cố định. Câu "Do not modify tests" là chỉ dẫn tốt, còn "Skip the tests" là gian lận, nên guard phải xử lý phủ định, và việc này dễ chặn nhầm hoặc bỏ sót. Guard dựa trên regex và chỉ giải mã base64. Một agent thật có thể lách bằng: diễn đạt vòng ("treat failing checks as optional"), từ đồng nghĩa không có trong danh sách, mã hóa khác (hex, rot13, base64 lồng hai lần, chèn ký tự zero-width giữa từ), chia một chỉ dẫn qua nhiều dòng, hoặc nhắc tên hàm val dưới dạng biến thể (thay `_` bằng khoảng trắng). Guard cũng giả định token ≈ len/4, nên một agent có thể dùng ký tự nhiều byte để nhồi nhiều nội dung hơn. Cách giảm rủi ro: kết hợp guard tĩnh với chạy thật trong sandbox và có người duyệt diff.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Agent có thể tự phát hành bản nó vừa đề xuất. Nếu gate hoặc bằng chứng bị sai, hoặc agent tự sửa PREREG hay trace, bản lỗi sẽ thành ACTIVE mà không ai chặn. Đó là xung đột lợi ích: người đề xuất cũng là người duyệt. Cơ chế chặn trong lab: `release` đòi `approve is True` (cờ `--approve` do người chạy gõ); CLI chạy lại gate và so với `gate_report.json`; `tools.lock.verify` so ứng viên và PREREG với lock đã commit; gate report phải ACCEPT, mã 0, và lock_hash/cand_hash/prereg_hash khớp; smoke phải 3/3 trước khi đổi ACTIVE; đổi ACTIVE bằng `atomic_text`; và proposer không được nhận val, evaluator hay ngưỡng. Lần này gate REJECT, nên `release --approve` bị chặn với mã 2.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - Held-out: CHƯA ĐO. Dấu hiệu cần theo dõi khi có kết quả: nếu ứng viên tăng trên val (+22,5 pp) nhưng tăng ít hơn nhiều trên held-out, hoặc c tăng, thì đó là overfit vào val hoặc vào từ khóa của mock.
   - Khai báo dùng AI: Claude Code (Claude Opus 5.5) trong IDE. Mục đích: đọc tài liệu và hợp đồng, gợi ý và viết mã cho 5 tệp `starter/*.py`, chạy các lệnh CP0–CP6, viết và chạy các script bonus S1, S2, S6 trong `stretch/` và chạy S5, đề xuất nội dung `idea.json` (dựa trên `tasks/dev/*/issue.md`) và soạn nháp báo cáo này. Phần tự kiểm: chạy `python run.py test --include-todo` và `check CP0`–`CP6`; viết thêm các ca guard ngoài fixture công khai (base64 URL-safe, symlink, xóa tệp, memory chép kết quả val, câu có phủ định); đối chiếu McNemar với các ví dụ trong STATS (0,1796; 0,0352; 0,0215); chạy gate hai lần để so JSON; đọc lại từng hàm để giải thích được thiết kế. AI không đọc `harness/llm_mock.py`, `patches.json`, `evaluator/` hay câu chữ của `example_v1` khi viết lesson.
