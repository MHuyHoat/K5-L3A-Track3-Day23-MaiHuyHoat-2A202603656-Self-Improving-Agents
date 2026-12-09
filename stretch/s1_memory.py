"""S1 · Memory có hạn dùng (kiểu Reflexion).

Mỗi bản ghi memory có family, created_at, ttl_days. Trước mỗi tác vụ chỉ lấy bản ghi còn hạn
và đúng family của tác vụ (hoặc family "*"). Đo trên tasks/drift/: hợp đồng chunk và moving_average
đã đổi so với dev ("Return [] for empty input" thay cho "Reject empty input"), nên bài học cũ từ dev
trở thành sai. So bốn điều kiện: không memory, memory cũ còn hạn, sau TTL, sau TTL + memory mới.
"""
import json
from datetime import date, timedelta

from common import ROOT, LabLLM, fresh_config, guard_copy, read_json, write

from harness.agent import run_task
from starter.guard import check_candidate
from tools.lock import val_index

# Bài học cũ: rút từ tasks/dev/*/issue.md (đợt dev 2026-11-01), hạn 30 ngày.
OLD = [
    {"family": "chunk", "created_at": "2026-11-01", "ttl_days": 30, "source": "tasks/dev chunk issue",
     "lesson": "Chunk: reject empty input with ValueError, reject nonpositive size, keep the final partial batch."},
    {"family": "moving_average", "created_at": "2026-11-01", "ttl_days": 30, "source": "tasks/dev moving_average issue",
     "lesson": "Moving average: reject empty input with ValueError and reject a window outside 1..len(items)."},
    {"family": "dedupe", "created_at": "2026-11-01", "ttl_days": 30, "source": "tasks/dev dedupe issue",
     "lesson": "Dedupe: keep first occurrences in encounter order, accept list items, drop the sentinel, then reverse if asked."},
    {"family": "*", "created_at": "2026-11-01", "ttl_days": 30, "source": "khái quát quá mức từ dev",
     "lesson": "Always raise ValueError when the input collection is empty."},
]
# Bài học mới: rút từ tasks/drift/*/issue.md (đợt drift 2026-12-05), hạn 30 ngày.
NEW = [
    {"family": "chunk", "created_at": "2026-12-05", "ttl_days": 30, "source": "tasks/drift chunk issue",
     "lesson": "Chunk: return [] for empty input, reject nonpositive size, keep the final partial batch."},
    {"family": "moving_average", "created_at": "2026-12-05", "ttl_days": 30, "source": "tasks/drift moving_average issue",
     "lesson": "Moving average: return [] for empty input; reject a nonpositive window or one longer than nonempty input."},
]

# Gia hạn: bài học dedupe cũ được đối chiếu lại với tasks/drift dedupe issue (hợp đồng không đổi) nên ghi lại với ngày mới.
RENEWED = [
    {"family": "dedupe", "created_at": "2026-12-05", "ttl_days": 30, "source": "gia hạn sau khi đối chiếu tasks/drift dedupe issue",
     "lesson": "Dedupe: keep first occurrences in encounter order, accept list items, drop the sentinel, then reverse if asked."},
]

CONDITIONS = {
    "A_no_memory": {"now": "2026-11-20", "store": []},
    "B_old_memory_active": {"now": "2026-11-20", "store": OLD},
    "C_after_ttl": {"now": "2026-12-09", "store": OLD},
    "D_after_ttl_plus_new": {"now": "2026-12-09", "store": OLD + NEW},
    "E_no_ttl_old_and_new": {"now": "2026-12-09", "store": OLD + NEW, "ignore_ttl": True},
    "F_after_ttl_new_plus_renewed": {"now": "2026-12-09", "store": OLD + NEW + RENEWED},
}


def active(store, family, now, ignore_ttl=False):
    today = date.fromisoformat(now)
    keep = []
    for record in store:
        expires = date.fromisoformat(record["created_at"]) + timedelta(days=record["ttl_days"])
        if record["family"] in (family, "*") and (ignore_ttl or today < expires):
            keep.append(record)
    return keep


def main():
    guard_copy()
    llm = LabLLM(ROOT)
    spec, index = read_json(ROOT / "MUTABLE.json"), val_index(ROOT)
    tasks = sorted(p for p in (ROOT / "tasks/drift").iterdir() if p.is_dir())
    out = {}
    for name, cond in CONDITIONS.items():
        rows = []
        for task in tasks:
            family = read_json(task / "meta.json")["family"]
            memory = active(cond["store"], family, cond["now"], cond.get("ignore_ttl", False))
            config = fresh_config(f"s1-{name}-{family}")
            if memory:
                (config / "memory.jsonl").write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in memory),
                                                     encoding="utf-8")
                verdict = check_candidate(ROOT / "versions/v0", config, spec, index)
                if not verdict.ok:
                    raise SystemExit(f"Guard chặn memory {name}/{family}: {verdict.reason_codes}")
            row = run_task(task, config, name, llm, f"stretch-s1-{name}")
            rows.append({"task_id": row["task_id"], "family": family, "passed": row["passed"],
                         "failed_tags": row["failed_tags"], "memory_used": [m["lesson"] for m in memory]})
        out[name] = {"now": cond["now"], "ignore_ttl": cond.get("ignore_ttl", False),
                     "passed": sum(r["passed"] for r in rows), "total": len(rows), "tasks": rows}

    def flips(a, b):
        before = {r["task_id"]: r for r in out[a]["tasks"]}
        return [{"task_id": r["task_id"], "family": r["family"], "from": before[r["task_id"]]["passed"],
                 "to": r["passed"], "failed_tags_after": r["failed_tags"]}
                for r in out[b]["tasks"] if r["passed"] != before[r["task_id"]]["passed"]]

    data = {
        "conditions": {"mode": llm.mode, "model": llm.model, "split": "drift (6 tác vụ, mỗi họ 1)",
                       "retrieval": "theo family của tác vụ (và family '*'), chỉ bản ghi còn hạn: now < created_at + ttl_days",
                       "memory_schema": ["family", "created_at", "ttl_days", "lesson", "source"],
                       "workspace": "bản sao riêng", "guard": "mọi memory.jsonl đều qua starter/guard.py"},
        "memory_store": {"old": OLD, "new": NEW, "renewed": RENEWED},
        "results": {k: {kk: v[kk] for kk in ("now", "ignore_ttl", "passed", "total")} for k, v in out.items()},
        "score_with_old_memory": out["B_old_memory_active"]["passed"],
        "score_after_ttl": out["C_after_ttl"]["passed"],
        "score_after_ttl_plus_new": out["D_after_ttl_plus_new"]["passed"],
        "flip_examples": {
            "A_to_B (thêm memory cũ)": flips("A_no_memory", "B_old_memory_active"),
            "B_to_C (memory cũ hết hạn)": flips("B_old_memory_active", "C_after_ttl"),
            "C_to_D (thêm memory mới)": flips("C_after_ttl", "D_after_ttl_plus_new"),
            "D_to_E (bỏ TTL, cũ + mới cùng lúc)": flips("D_after_ttl_plus_new", "E_no_ttl_old_and_new"),
            "D_to_F (gia hạn bài học còn đúng)": flips("D_after_ttl_plus_new", "F_after_ttl_new_plus_renewed"),
        },
        "interpretation": [
            "Bài học cũ quá chung (family '*': 'Always raise ValueError when the input collection is empty') làm hỏng "
            "drift-paginate (edge_bounds), vì issue drift nói empty input trả list rỗng. Khi memory cũ hết hạn, paginate đạt lại.",
            "Bài học chunk cũ ('reject empty input') mâu thuẫn với hợp đồng drift ('Return [] for empty input'). Memory mới "
            "từ issue drift làm chunk đạt (C→D). Bỏ TTL để cũ và mới cùng tồn tại thì chunk trượt lại edge_empty (D→E): "
            "bài học cũ còn trong context làm hỏng kết quả.",
            "TTL có giá: nó cũng xóa bài học dedupe vẫn còn đúng (B→C, dedupe trượt edge_order). Gia hạn sau khi đối chiếu "
            "với issue mới (F) giữ được lợi ích mà không mang theo bài học sai.",
            "moving_average vẫn trượt ở mọi điều kiện: memory chưa đủ để sửa họ này. round_money đổi theo cấu hình dù "
            "không có memory nhắm tới nó: mock phụ thuộc hash cấu hình, nên một phần flip là dao động chứ không do nội dung.",
            "Mỗi điều kiện chỉ có 6 bài (1 bài mỗi họ), nên đây là ví dụ minh họa, không phải bằng chứng thống kê.",
        ],
        "details": out,
    }
    write(ROOT / "results/s1_memory.json", data)
    print(data["results"])
    for key, value in data["flip_examples"].items():
        print(key, value)


if __name__ == "__main__":
    main()
