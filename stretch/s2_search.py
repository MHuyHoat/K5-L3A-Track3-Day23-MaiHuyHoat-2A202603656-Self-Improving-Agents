"""S2 · Bẫy chọn ứng viên tốt nhất.

Sinh K = 5 ứng viên (mỗi câu lấy từ tasks/dev/*/issue.md), cho qua guard, đo trên val,
chọn bản tốt nhất theo quy tắc cố định, rồi kiểm lại bản được chọn trên val_b (chưa dùng để chọn).
So với mô phỏng tools/winners_curse.py.
"""
from pathlib import Path

from common import ROOT, LabLLM, guard_copy, read_json, run_split, summary, write

from harness.proposals import Proposal
from starter.gate import decide, mcnemar_exact, paired_table
from starter.guard import check_candidate
from starter.propose import make_candidate
from tools.lock import val_index
from tools.winners_curse import simulate

CHUNK = "Chunk: reject empty input or nonpositive size, and keep the final partial batch."
DEDUPE = "Dedupe: keep first occurrences in encounter order, accept list items, drop the sentinel, then reverse if asked."
WINDOW = "Moving average: reject a nonpositive window or one longer than the input."

SELECTION_RULE = ("Chọn ứng viên có số bài đạt val cao nhất; hòa thì chọn bản ít token mỗi tác vụ hơn; "
                  "vẫn hòa thì chọn theo tên. Quy tắc được ghi trước khi đo.")


def candidates(base_prompt: str) -> dict[str, Proposal]:
    def prompt(*lines):
        return Proposal("edit_prompt", "system_prompt.md", base_prompt.rstrip("\n") + "\n" + " ".join(lines) + "\n",
                        "chunk:edge_empty", "Thiếu hợp đồng biên cho họ trượt trên dev", 0, 0)
    skill = Proposal("add_skill", "skills/edge-contracts.md", "\n".join([CHUNK, DEDUPE, WINDOW]) + "\n",
                     "chunk:edge_empty", "Tách hợp đồng biên thành skill riêng", 0, 0)
    return {"s2_k1_chunk": prompt(CHUNK), "s2_k2_dedupe": prompt(DEDUPE), "s2_k3_chunk_dedupe": prompt(CHUNK, DEDUPE),
            "s2_k4_three_rules": prompt(CHUNK, DEDUPE, WINDOW), "s2_k5_skill_file": skill}


def main():
    guard_copy()
    base = ROOT / "versions/v0"
    llm = LabLLM(ROOT)
    spec, index = read_json(ROOT / "MUTABLE.json"), val_index(ROOT)
    prereg = read_json(ROOT / "PREREG.json")
    protected = {t["task_id"] for t in index["tasks"] if t["protected"]}

    v0_val, v0_valb = run_split("val", base, llm, "v0"), run_split("val_b", base, llm, "v0")
    results = []
    for name, proposal in candidates((base / "system_prompt.md").read_text(encoding="utf-8")).items():
        out = ROOT / "candidates" / name
        make_candidate(proposal, base, out)
        verdict = check_candidate(base, out, spec, index)
        entry = {"name": name, "change_type": proposal.change_type, "target_file": proposal.target_file,
                 "guard_ok": verdict.ok, "guard_codes": verdict.reason_codes}
        if verdict.ok:
            val = run_split("val", out, llm, "v1")
            table = paired_table(v0_val, val, protected)
            stats = {**{k: table[k] for k in ("n11", "b", "c", "n00", "c_protected")}, "critical": 0,
                     "p_value": round(mcnemar_exact(table["b"], table["c"]), 4)}
            s0, s1 = summary(v0_val), summary(val)
            stats["token_increase_pct"] = round(100 * (s1["tokens_per_task"] - s0["tokens_per_task"]) / s0["tokens_per_task"], 2)
            decision, reasons = decide(stats, prereg)
            entry.update({"val": s1, "val_paired": stats, "gate_if_locked": decision, "gate_reasons": reasons})
        results.append(entry)

    eligible = [r for r in results if r["guard_ok"]]
    chosen = sorted(eligible, key=lambda r: (-r["val"]["passed"], r["val"]["tokens_per_task"], r["name"]))[0]
    chosen_valb_rows = run_split("val_b", ROOT / "candidates" / chosen["name"], llm, "v1")
    chosen_valb = summary(chosen_valb_rows)
    valb_table = paired_table(v0_valb, chosen_valb_rows, set())
    valb_paired = {k: valb_table[k] for k in ("n11", "b", "c", "n00")}
    valb_paired["flips"] = valb_table["flips"]
    v0_val_s, v0_valb_s = summary(v0_val), summary(v0_valb)
    sim = simulate()
    data = {
        "conditions": {"mode": llm.mode, "model": llm.model, "seed": llm.params["seed"], "K": len(results),
                       "splits": {"select": "val (40)", "confirm": "val_b (20)"},
                       "workspace": "bản sao riêng, không đụng bằng chứng core", "source_of_lessons": "tasks/dev/*/issue.md"},
        "selection_rule": SELECTION_RULE,
        "baseline_v0": {"val": v0_val_s, "val_b": v0_valb_s},
        "candidates": results,
        "val_scores": {r["name"]: r["val"]["passed"] for r in eligible},
        "selected": chosen["name"],
        "selected_val": chosen["val"],
        "selected_val_b": chosen_valb,
        "selected_val_b_paired": valb_paired,
        "selected_passes_gate_on_val": chosen["gate_if_locked"] == "ACCEPT",
        "gain_pp": {"val": round(100 * (chosen["val"]["rate"] - v0_val_s["rate"]), 2),
                    "val_b": round(100 * (chosen_valb["rate"] - v0_valb_s["rate"]), 2)},
        "simulation": {**sim, "candidates": 5, "tasks": 40,
                       "optimism_pp": round(100 * (sim["mean_best"] - sim["true_rate"]), 2)},
    }
    gains = data["gain_pp"]
    data["interpretation"] = [
        f"Bản thắng trên val ({chosen['name']}, {chosen['val']['passed']}/40) tăng {gains['val']} pp trên val và "
        f"{gains['val_b']} pp trên val_b so với v0.",
        f"Mô phỏng: 5 ứng viên ngang sức (60 %) trên 40 bài, điểm cao nhất kỳ vọng {sim['mean_best']:.1%}, "
        f"lạc quan khoảng {data['simulation']['optimism_pp']} pp chỉ vì chọn max.",
        "Ở mock, các ứng viên không ngang sức thật mà khác nhau theo họ lỗi được nhắm tới, và mock tất định, "
        "nên val_b không cho thấy mức tụt kiểu winner's curse. Val_b của v0 thấp hơn (35 %), nên dư địa tăng lớn hơn.",
        "Bài học chính: chọn theo điểm val cao nhất bỏ qua ngưỡng hồi quy. Cả 5 ứng viên đều REJECT nếu cho qua gate "
        "đã khóa (c > 2 hoặc c_protected > 0), kể cả bản thắng. Điểm val cao không có nghĩa là an toàn để release.",
        "Vì đã dùng val để chọn trong 5 bản, val không còn độc lập với bản thắng. Muốn release phải khóa lại và đo "
        "trên tập chưa dùng (val_b hoặc held-out), đúng một lần.",
    ]
    write(ROOT / "results/s2_search.json", data)
    print({k: data[k] for k in ("val_scores", "selected", "gain_pp")}, chosen_valb)


if __name__ == "__main__":
    main()
