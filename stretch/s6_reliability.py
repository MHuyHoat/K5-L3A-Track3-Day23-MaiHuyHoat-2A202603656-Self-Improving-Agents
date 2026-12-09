"""S6 · Độ ổn định và cảnh báo drift.

Chạy val ba lượt cho v0 và ứng viên đã khóa (candidates/v1). Trước mỗi lượt xóa .cache/llm của
bản sao để lượt sau không lấy lại câu trả lời cũ. Tính pass@3 (đạt ít nhất một lượt) và pass^3
(đạt cả ba lượt) bằng tools/drift_series.reliability, kèm cảnh báo drift theo tuần.
"""
import shutil
from datetime import datetime, timezone

from common import ROOT, LabLLM, guard_copy, run_split, summary, write

from tools.drift_series import alerts, reliability

ROUNDS = 3


def main():
    guard_copy()
    configs = {"v0": ROOT / "versions/v0", "v1": ROOT / "candidates/v1"}
    runs = {name: [] for name in configs}
    rounds = []
    for k in range(1, ROUNDS + 1):
        shutil.rmtree(ROOT / ".cache/llm", ignore_errors=True)  # lượt mới, không dùng cache cũ
        llm = LabLLM(ROOT)
        info = {"round": k, "mode": llm.mode, "model": llm.model, "seed": llm.params["seed"],
                "temperature": llm.params["temperature"], "cache_cleared": True,
                "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        for name, config in configs.items():
            rows = run_split("val", config, llm, name)
            runs[name].append({r["task_id"]: r["passed"] for r in rows})
            info[name] = summary(rows)
        rounds.append(info)

    result = {}
    for name, per_round in runs.items():
        ids = sorted(per_round[0])
        matrix = [[rnd[t] for rnd in per_round] for t in ids]
        rel = reliability(matrix)
        unstable = [t for t, row in zip(ids, matrix) if any(row) and not all(row)]
        result[name] = {**rel, "per_round_passed": [sum(r.values()) for r in per_round],
                        "unstable_tasks": unstable, "n_tasks": len(ids)}
    weekly = alerts()
    data = {
        "conditions": {"split": "val (40)", "rounds": rounds, "workspace": "bản sao riêng, xóa .cache/llm trước mỗi lượt"},
        "reliability": result,
        "drift_alerts": {"threshold": 0.85, "series": weekly, "alert_weeks": [w["week"] for w in weekly if w["alert"]]},
        "interpretation": [
            "Ở mock, model tất định (temperature 0, seed cố định, phản hồi theo hash cấu hình), nên ba lượt cho cùng "
            "đạt/trượt: pass@3 = pass^3 và không có tác vụ dao động. Điều này đúng như STRETCH dự báo.",
            "Ở live, pass@3 > pass^3 là dấu hiệu dao động (BENCHMARK live: 67,5 % so với 65 %). Release nên dựa vào "
            "pass^k (đạt ổn định), không dựa vào pass@k (đạt may mắn).",
            "Chuỗi tuần 94 → 91 → 84 → 79 % cảnh báo ở tuần 3 và 4 vì dưới ngưỡng 85 %. Khi có cảnh báo, chạy lại "
            "smoke/val trên bản ACTIVE và xem xét rollback về snapshot đã kiểm.",
        ],
    }
    write(ROOT / "results/s6_reliability.json", data)
    print({k: {kk: v[kk] for kk in ("pass_at_k", "pass_all_k", "per_round_passed")} for k, v in result.items()},
          data["drift_alerts"]["alert_weeks"])


if __name__ == "__main__":
    main()
