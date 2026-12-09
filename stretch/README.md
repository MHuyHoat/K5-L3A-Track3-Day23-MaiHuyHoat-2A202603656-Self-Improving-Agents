# Phần mở rộng (S1, S2, S5, S6)

Các script này chạy trên **bản sao workspace** (không có `.git`), để không ghi thêm dòng nào vào
`results/llm_usage.jsonl` hay `.cache/` của bài core đã khóa. `common.guard_copy()` từ chối chạy trên checkout core.

```sh
WS=$(mktemp -d)/ws
rsync -a --exclude .git --exclude .venv --exclude .cache --exclude .work ./ "$WS"/
cd "$WS"
<repo>/.venv/bin/python stretch/s1_memory.py       # -> results/s1_memory.json
<repo>/.venv/bin/python stretch/s2_search.py       # -> results/s2_search.json
<repo>/.venv/bin/python stretch/s6_reliability.py  # -> results/s6_reliability.json
cp results/s1_memory.json results/s2_search.json results/s6_reliability.json <repo>/results/
```

S5 chạy trực tiếp trên checkout (không gọi LLM):

```sh
python run.py sandbox-docker --input tests/fixtures/sandbox_input.json   # -> results/s5_sandbox.json
python run.py down
```

| ID | Tệp bằng chứng | Kết quả chính (mode mock) |
|---|---|---|
| S1 | `results/s1_memory.json` | drift: không memory 2/6, memory cũ 3/6, sau TTL 2/6, sau TTL + mới 3/6, cũ + mới không TTL 3/6 (chunk trượt lại), sau TTL + mới + gia hạn 4/6 |
| S2 | `results/s2_search.json` | val 24/25/27/29/30; chọn `s2_k5_skill_file`; val_b 15/20 so với v0 7/20; cả 5 bản đều REJECT nếu qua gate; mô phỏng lạc quan khoảng 9 pp |
| S5 | `results/s5_sandbox.json` | Docker và subprocess khớp (`match: true`) |
| S6 | `results/s6_reliability.json` | v0 pass@3 = pass^3 = 50 %, v1 = 72,5 %; cảnh báo drift tuần 3, 4 |
