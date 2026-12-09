# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | mode `mock`, nhãn model `qwen/qwen3-coder-30b-a3b-instruct` (không gọi mạng, 0 USD). Cả hai nhánh val cùng mode, model, seed và run_id; `gate` kiểm lại điều này. |
| Lý do chọn ngưỡng trước val | Chốt và commit trước khi có ứng viên, theo mức mẫu trong BENCHMARK. min_net_gain=4: trên 40 cặp, b−c ≥ 4 tương đương +10 pp, đủ rõ để không ăn theo nhiễu 1–2 bài. max_broken=2: tăng ròng không được che việc làm hỏng quá 2 bài. max_protected_broken=0 và max_critical=0 là mức cố định. max_token_increase_pct=20: chặn kiểu "cải thiện" bằng cách nhồi context, mà vẫn đủ chỗ cho 1–3 câu lesson. require_significance=false: với n=40 thì McNemar có power thấp, nên chỉ báo p và CI 90 % để tham khảo, không dùng làm ngưỡng (alpha=0,10 được ghi sẵn). |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không dùng ứng viên mẫu (`used_example: false`) và không sửa tay (`edited_by_human: false`). Ứng viên do `python run.py propose` sinh từ `submission/idea.json`: nối thêm 1 dòng `lesson` vào cuối `system_prompt.md` của v0. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 453c8c483229f5cec876ffe5430d043dd3e540c5c5458c3e83f955282b00c73e |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 20 pp |
| Dự đoán Δtoken | 15 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 16 / 13 / 4 / 7 |
| Hồi quy protected | 0 |
| Δpass | 22,50 pp |
| McNemar exact p | 0,0490 |
| Khoảng tin cậy 90 % | 7,50 đến 37,50 pp |
| Δtoken | 14,85 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu chunk ("reject empty input or nonpositive size, and keep the final partial batch") lấy từ issue của dev-chunk-50ce085b3a, dev-chunk-5a0b7d48d0, dev-chunk-f227677edf ("Divide items into batches and keep the final partial batch. Reject empty input and nonpositive size."). Cả 3 bài qua test visible nhưng trượt evaluator với tag edge_empty. Câu dedupe lấy từ issue của dev-dedupe-0ca8583033, dev-dedupe-8b4a15e2ea, dev-dedupe-d3da4beb4a ("Keep the first occurrence ... in encounter order. Accept lists as items and support reversing the output. Drop the configured sentinel."), tag trượt edge_order. Câu moving average lấy từ issue của dev-moving-average-67f4d2b7bd, dev-moving-average-e03ee8f35c, dev-moving-average-fb26dc304b ("Reject a nonpositive window and a window longer than the input, including empty input."), tag trượt edge_window. Ngoài ra, prompt v0 đã có luật riêng cho các họ còn lại (paginate, timestamp, money, name, settings) nhưng không có cho ba họ này, và ba họ này chiếm 9/11 bài trượt trên dev. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | **REJECT**, gate thoát mã 1. Lý do duy nhất: c = 4 > max_broken = 2. Các ngưỡng còn lại đều đạt: b − c = 9 ≥ min_net_gain 4; c_protected = 0 ≤ 0; critical = 0 ≤ 0; Δtoken = 14,85 % ≤ 20 %; require_significance = false nên p = 0,0490 chỉ để tham khảo. Chạy `gate` lại hai lần trên cùng hai trace ra cùng JSON. Theo luật đã khóa, `ACTIVE` giữ ở v0, và `release --approve` bị chặn với mã 2 ("Gate chưa ACCEPT"). |
| Δpass và Δtoken: dự đoán so với đo thật | Δpass dự đoán +20 pp, đo được +22,50 pp (v0 20/40, v1 29/40), lệch +2,5 pp, nằm trong CI 90 % [7,5; 37,5] pp. Δtoken dự đoán +15 %, đo được +14,85 % (466,55 lên 535,85 token mỗi tác vụ). Phần dự đoán sai là **số bài bị làm hỏng**: tôi chỉ ước lượng mức tăng ròng mà không dự đoán c, trong khi c = 4 mới là ngưỡng quyết định. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Cải thiện (b = 13): chunk 5/5 (gồm val-chunk-89d0ae5397, protected), dedupe 4/5 (gồm val-dedupe-461eceb584, protected), cùng merge_config val-merge-config-ab1d9cd77f, paginate val-paginate-2f5a39369a, parse_ts val-parse-ts-8ddd7cdd5c, round_money val-round-money-a9c0827bec. moving_average 0/5: cả 5 bài vẫn trượt edge_window, tức câu thứ ba không có tác dụng. Bị làm hỏng (c = 4, không bài nào protected): val-merge-config-42f448b180 và val-merge-config-49cb7a0c98 (đạt → trượt edge_none), val-normalize-name-c8e7363539 (đạt → trượt edge_unicode), val-round-money-5f2bccfabe (đạt → trượt edge_rounding). Cả 4 bài c thuộc các họ **không** được lesson nhắm tới, và những họ đó vốn đã có luật trong prompt v0. Giả thuyết: thêm một dòng dài với ba hợp đồng mới ở cuối prompt làm loãng sự chú ý tới các luật cũ (None ≠ thiếu khóa, NFC, ROUND_HALF_UP). Cùng các họ đó cũng có bài đổi theo chiều ngược lại (b), nên phần này giống dao động hai chiều ở các họ ngoài mục tiêu. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | n = 40 cặp, mỗi họ chỉ 5 bài: một bài đổi kết quả là 2,5 pp, và CI 90 % rộng 30 pp. c = 4 so với ngưỡng 2 chỉ chênh 2 bài, nên đo lại có thể ra kết quả khác (BENCHMARK live cho thấy cùng một ứng viên mà b dao động 2–4). Ngoài ra, nếu tôi sửa lesson rồi đo val nhiều lần và chọn bản tốt nhất, val sẽ không còn là bằng chứng độc lập (thiên lệch khi chọn ứng viên). Vì vậy tôi chỉ đo val một lần, trên ứng viên đã khóa. Mock phản ứng theo từ khóa, nên kết quả không tổng quát hóa sang model thật. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | CHƯA ĐO. Giảng viên đo held-out sau freeze trên v0 và ứng viên đã khóa (FREEZE ghi `active: v0`, `candidate_hash` 453c8c48…). |
| Bước tiếp theo và cách kiểm chứng | Không sửa ứng viên này trên workspace hiện tại. Vòng sau (một ứng viên mới, khóa mới, đo trên tập val mới hoặc val_b): (1) bỏ câu moving average vì không có tác dụng, để lesson ngắn hơn và ít ảnh hưởng tới luật cũ; (2) tách mỗi họ thành một skill riêng (`add_skill`), hoặc đặt lesson cạnh các luật cùng loại thay vì nối thành một dòng dài; (3) kiểm trước trên dev bằng `python run.py dev --version v1` xem các họ merge_config, normalize_name, round_money có bị tụt không; (4) trong idea, dự đoán cả c, không chỉ Δpass. Tiêu chí kiểm chứng: c ≤ 2 và c_protected = 0 trên val mới, cùng ngưỡng PREREG đã khóa. |

## Phần mở rộng (bonus)

Chạy trên bản sao workspace, không đụng ledger và bằng chứng core. Script ở `stretch/`, cách chạy ở `stretch/README.md`. Mode mock.

| ID | Bằng chứng | Kết quả và ý nghĩa |
|---|---|---|
| S1 | `results/s1_memory.json` | Drift, 6 bài: không memory 2/6; memory cũ còn hạn 3/6; sau TTL 2/6; sau TTL + memory mới 3/6; bỏ TTL (cũ + mới) 3/6; sau TTL + mới + gia hạn bài học còn đúng 4/6. Bài học cũ quá chung làm hỏng drift-paginate. Bài học chunk cũ mâu thuẫn với hợp đồng drift nên làm chunk trượt lại khi không có TTL. |
| S2 | `results/s2_search.json` | 5 ứng viên đạt val 24, 25, 27, 29, 30/40. Theo quy tắc chọn max, bản được chọn là `s2_k5_skill_file`; trên val_b nó đạt 15/20, so với v0 7/20. Mô phỏng 5 ứng viên ngang sức: lạc quan khoảng 9.01 pp. Cả 5 bản đều REJECT nếu qua gate đã khóa, kể cả bản thắng: điểm val cao không có nghĩa là an toàn. |
| S5 | `results/s5_sandbox.json` | Docker passed=True, subprocess passed=True, match=true. Container tắt mạng, giới hạn 256 MiB, chỉ đọc. |
| S6 | `results/s6_reliability.json` | 3 lượt val, xóa cache trước mỗi lượt: v0 pass@3 = pass^3 = 50.0%, v1 = 72.5%. Mock tất định nên hai tỷ lệ bằng nhau. Cảnh báo drift ở tuần 3, 4 (dưới 85 %). |
