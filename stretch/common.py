"""Tiện ích chung cho bài mở rộng. Chỉ chạy trong BẢN SAO workspace (xem stretch/README.md)."""
import json
import shutil
import sys
import uuid
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE))

from harness.agent import run_task  # noqa: E402
from harness.contracts import ROOT, read_json  # noqa: E402
from harness.llm import LabLLM  # noqa: E402


def guard_copy() -> None:
    """Từ chối chạy trên checkout core đã khóa: stretch không được đụng ledger core."""
    if (ROOT / ".git").exists() and (ROOT / "results/lock.json").exists():
        raise SystemExit("Hãy chạy trong bản sao workspace (không có .git), không chạy trên checkout core.")


def run_split(split: str, config: Path, llm=None, label=None) -> list[dict]:
    llm = llm or LabLLM(ROOT)
    run_id = f"stretch-{split}-{uuid.uuid4().hex}"
    return [run_task(path, Path(config).resolve(), label or Path(config).name, llm, run_id)
            for path in sorted((ROOT / "tasks" / split).iterdir()) if path.is_dir()]


def summary(rows: list[dict]) -> dict:
    tokens = sum(r["usage"]["prompt_tokens"] + r["usage"]["completion_tokens"] for r in rows)
    return {"passed": sum(r["passed"] for r in rows), "total": len(rows),
            "rate": round(sum(r["passed"] for r in rows) / len(rows), 4),
            "tokens_per_task": round(tokens / len(rows), 2)}


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def fresh_config(name: str) -> Path:
    target = ROOT / ".work/stretch" / name
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(ROOT / "versions/v0", target)
    return target


__all__ = ["ROOT", "LabLLM", "guard_copy", "run_split", "summary", "write", "fresh_config", "read_json"]
