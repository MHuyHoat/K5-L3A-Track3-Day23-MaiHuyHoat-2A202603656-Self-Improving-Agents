import json
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record

SYSTEM = (
    "You improve a bugfix agent by editing only its configuration. You receive summaries of "
    "repeated failures on the dev split and the current configuration. Propose exactly one change "
    "as one JSON object with the keys change_type (edit_prompt, add_skill or add_memory), "
    "target_file, content, target_cluster, hypothesis, predicted_delta_pp and "
    "predicted_token_change_pct. Ground every added sentence in the dev evidence, keep it short, "
    "and do not mention the grading process."
)
EVENT_FIELDS = ("suite", "passed", "attempt", "failed_tags")


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _config(config_dir: Path) -> dict[str, str]:
    """Chỉ ba loại tệp được sửa: prompt, skill, memory. Không gửi state hay tệp khác."""
    config_dir = Path(config_dir)
    files = {}
    prompt = config_dir / "system_prompt.md"
    if prompt.is_file():
        files["system_prompt.md"] = _read(prompt)
    skills = config_dir / "skills"
    if skills.is_dir():
        for path in sorted(skills.glob("*.md")):
            if path.is_file() and not path.is_symlink():
                files["skills/" + path.name] = _read(path)
    memory = config_dir / "memory.jsonl"
    if memory.is_file():
        files["memory.jsonl"] = _read(memory)
    return files


def _card(cluster: dict) -> dict:
    events = []
    for item in cluster.get("evidence") or []:
        if isinstance(item, dict) and item.get("split", "dev") != "dev":
            raise ValueError("Evidence ngoài dev")
        event = item.get("event", {}) if isinstance(item, dict) else {}
        # Rút gọn: chỉ giữ 4 trường, bỏ mọi chữ khác (kể cả nội dung test của evaluator).
        events.append({key: event[key] for key in EVENT_FIELDS if key in event})
    return {"key": cluster["key"], "count": len(cluster.get("task_ids") or []), "events": events}


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Proposer chỉ nhận cụm dev")
    limit = max(0, min(3, int(max_cards)))
    cards = [_card(cluster) for cluster in clusters[:limit]]
    payload = {"split": "dev", "cards": cards, "config": _config(config_dir)}
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True)},
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError(f"Thư mục ứng viên đã tồn tại: {out_dir}")
    kind, target = proposal.change_type, proposal.target_file
    expected = {"edit_prompt": target == "system_prompt.md", "add_memory": target == "memory.jsonl",
                "add_skill": target.startswith("skills/") and target.endswith(".md") and target.count("/") == 1}
    if not expected.get(kind):
        raise ValueError("change_type và target_file không khớp")
    if not proposal.content.strip():
        raise ValueError("Thay đổi rỗng")

    # Tính before/after và kiểm hết điều kiện trước khi ghi gì ra đĩa.
    source = base_dir / target
    before = _read(source) if source.is_file() else ""
    if kind == "edit_prompt":
        after = proposal.content
    elif kind == "add_skill":
        if source.exists():
            raise ValueError(f"Skill đã tồn tại: {target}")
        after = proposal.content
    else:  # add_memory: nối 1–5 object JSON vào cuối
        lines = [line for line in proposal.content.replace("\r\n", "\n").split("\n") if line.strip()]
        if not 1 <= len(lines) <= 5 or any(not isinstance(json.loads(line), dict) for line in lines):
            raise ValueError("Memory cần từ 1 đến 5 object JSON")
        prefix = before if not before or before.endswith("\n") else before + "\n"
        after = prefix + "\n".join(lines) + "\n"
    if after.replace("\r\n", "\n") == before:
        raise ValueError("Thay đổi rỗng")

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(base_dir, out_dir)
    try:
        dest = out_dir / target
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(after, encoding="utf-8", newline="")
        write_candidate_record(out_dir, proposal, before, after)
    except BaseException:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    return out_dir
