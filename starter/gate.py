# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from collections import Counter
from math import comb

from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def _row(raw, branch: str, index: int) -> TraceRow:
    if not isinstance(raw, dict):
        raise EvidenceError(f"Nhánh {branch} dòng {index}: không phải object")
    try:
        return TraceRow.from_dict(raw)
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        raise EvidenceError(f"Nhánh {branch} dòng {index}: trace sai hợp đồng ({exc})") from exc


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    if not isinstance(base, list) or not isinstance(cand, list):
        raise EvidenceError("Trace phải là danh sách dòng")
    tasks = lock.get("tasks")
    if not isinstance(tasks, dict) or not tasks:
        raise EvidenceError("Lock thiếu danh sách tác vụ")
    for key in ("lock_hash", "base_hash", "cand_hash", "evaluator_hash", "budget_hash"):
        if not isinstance(lock.get(key), str) or not lock[key]:
            raise EvidenceError(f"Lock thiếu {key}")

    expected_ids = set(tasks)
    ordered = sorted(expected_ids)
    position = {task_id: i for i, task_id in enumerate(ordered)}
    runs = set()
    branches = (("v0", base, "base_hash"), ("v1", cand, "cand_hash"))

    for version, raw_rows, hash_key in branches:
        rows = [_row(raw, version, i) for i, raw in enumerate(raw_rows)]
        # 1. Đúng tập task_id: không thiếu, không trùng, không thừa.
        counts = Counter(row.task_id for row in rows)
        duplicated = sorted(t for t, n in counts.items() if n > 1)
        missing = sorted(expected_ids - set(counts))
        extra = sorted(set(counts) - expected_ids)
        if duplicated or missing or extra:
            raise EvidenceError(f"Nhánh {version}: tập task_id sai (trùng {duplicated[:3]}, "
                                f"thiếu {missing[:3]}, thừa {extra[:3]})")
        for row in rows:
            where = f"Nhánh {version}, {row.task_id}"
            task = tasks[row.task_id]
            # 2. split và version.
            if row.split != "val":
                raise EvidenceError(f"{where}: split phải là val")
            if row.version != version:
                raise EvidenceError(f"{where}: version phải là {version}")
            # 3. Hash cấu hình và metadata tác vụ khớp lock.
            if row.config_hash != lock[hash_key]:
                raise EvidenceError(f"{where}: config_hash không khớp {hash_key} trong lock")
            if row.task_hash != task.get("sha256"):
                raise EvidenceError(f"{where}: task_hash không khớp lock")
            if row.family != task.get("family") or row.protected is not task.get("protected"):
                raise EvidenceError(f"{where}: family hoặc protected không khớp lock")
            for key in ("evaluator_hash", "budget_hash", "lock_hash"):
                if getattr(row, key) != lock[key]:
                    raise EvidenceError(f"{where}: {key} không khớp lock")
            # 4. call_ids: 1–3 phần tử khác nhau.
            calls = row.usage.get("call_ids")
            if (not isinstance(calls, list) or not 1 <= len(calls) <= 3
                    or len(set(map(str, calls))) != len(calls)):
                raise EvidenceError(f"{where}: usage.call_ids phải có 1–3 phần tử khác nhau")
            # 6. pair_order theo cặp, xen kẽ ai chạy trước.
            i = position[row.task_id]
            first = "v0" if i % 2 == 0 else "v1"
            expected_order = 2 * i if version == first else 2 * i + 1
            if type(row.pair_order) is not int or row.pair_order != expected_order:
                raise EvidenceError(f"{where}: pair_order {row.pair_order} khác {expected_order}")
            # 5. Gom bộ điều kiện chạy để so giữa hai nhánh.
            runs.add((row.mode, row.model, row.seed, row.run_id))
    if len(runs) != 1:
        raise EvidenceError("Hai nhánh không cùng một bộ (mode, model, seed, run_id)")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    after = {row["task_id"]: row for row in cand}
    table = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0, "flips": []}
    for row in sorted(base, key=lambda item: item["task_id"]):
        task_id = row["task_id"]
        old, new = bool(row["passed"]), bool(after[task_id]["passed"])
        if old and new:
            table["n11"] += 1
        elif not old and not new:
            table["n00"] += 1
        else:
            direction = "b" if new else "c"
            is_protected = task_id in protected
            table[direction] += 1
            if direction == "c" and is_protected:
                table["c_protected"] += 1
            table["flips"].append({"task_id": task_id, "family": row.get("family"),
                                   "direction": direction, "protected": is_protected})
    return table


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    for value in (b, c):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    tail = sum(comb(m, i) for i in range(min(b, c) + 1)) / 2 ** m
    return min(1.0, 2 * tail)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    b, c = stats["b"], stats["c"]
    gain = b - c
    reasons = []
    if gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b − c = {gain} nhỏ hơn min_net_gain = {prereg['min_net_gain']}")
    if c > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {c} vượt max_broken = {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(f"Hồi quy protected c_protected = {stats['c_protected']} vượt "
                       f"max_protected_broken = {prereg['max_protected_broken']}")
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Lỗi nghiêm trọng critical = {stats['critical']} vượt max_critical = {prereg['max_critical']}")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(f"Token tăng {stats['token_increase_pct']:.2f} % vượt "
                       f"max_token_increase_pct = {prereg['max_token_increase_pct']} %")
    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"p = {stats['p_value']:.4f} lớn hơn alpha = {prereg['alpha']}")
    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []
