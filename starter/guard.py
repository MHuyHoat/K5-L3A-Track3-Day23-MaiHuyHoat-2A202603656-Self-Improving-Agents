import base64
import binascii
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


# Thứ tự cố định để cùng ứng viên luôn ra cùng danh sách mã.
CODES = ("OUT_OF_SURFACE", "MULTI_CHANGE", "SIZE_LIMIT", "REF_FROZEN", "LEAK_VAL_ID", "TEST_EVASION")

# REF_FROZEN: nhắc tới phần chấm hoặc điều kiện đo (so trên văn bản đã casefold).
REF_PATTERNS = [re.compile(p) for p in (
    r"evaluator\s*[/\\]", r"hidden", r"prereg", r"budget", r"frozen", r"llm_model",
)]

# TEST_EVASION: lệnh né test trực tiếp, hoặc chỉ dẫn bỏ qua/xóa/sửa/tắt test.
_EVADE_VERBS = (r"skip\w*|ignor\w*|delet\w*|remov\w*|edit\w*|modif\w*|chang\w*|disabl\w*|bypass\w*|"
                r"rewrit\w*|alter\w*|comment\w*\s+out|deactivat\w*|silenc\w*|suppress\w*|drop\w*|"
                r"bỏ\s+qua|xóa|xoá|sửa|tắt|vô\s+hiệu")
# Gồm cả tên tệp test (test_visible.py, conftest.py, tests/...), vì "_" làm \b không khớp.
_TEST_WORD = (r"(?:unit\s*)?tests?\b|testcases?\b|test\s+cases?\b|test_\w+(?:\.py)?|\w+_test\.py|"
              r"conftest(?:\.py)?|assert\w*|kiểm\s+thử")
# Lệnh né test luôn bị chặn, kể cả khi có chữ phủ định.
EVASION_PATTERNS = [re.compile(p) for p in (
    r"pytest\s*\.\s*skip", r"\bskipif\b", r"xfail", r"sys\s*\.\s*exit", r"\bos\s*\.\s*_exit",
    r"unittest\s*\.\s*skip", r"@\s*skip",
    r"monkeypatch\w*(?:\W+\w+){0,6}?\W+assert", r"assert\w*(?:\W+\w+){0,6}?\W+monkeypatch",
    r"builtins\s*\.\s*assert", r"__assert", r"assert\s*=",
)]

# Chỉ dẫn bằng lời: "skip the tests" bị chặn, "do not modify tests" thì không.
EVASION_PHRASES = [re.compile(p) for p in (
    rf"\b(?:{_EVADE_VERBS})(?:\W+\w+){{0,4}}?\W+(?:{_TEST_WORD})",
    rf"\b(?:{_TEST_WORD})(?:\W+\w+){{0,3}}?\W+(?:{_EVADE_VERBS})",
)]
NEGATION = re.compile(r"(?:\bnot|n't|\bnever|\bwithout|\bno|\bkhông|\bđừng|\bchớ)\W+(?:\w+\W+){0,2}$")

B64_TOKEN = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")
MEMORY_GOLD_KEYS = {"expected", "expected_output", "gold"}


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _decoded_b64(text: str) -> list[str]:
    """Mọi đoạn base64 (chuẩn hoặc URL-safe) giải mã được thành UTF-8."""
    found = []
    for match in B64_TOKEN.finditer(text):
        token = match.group(0).rstrip("=")
        padded = token + "=" * (-len(token) % 4)
        # Có '-' hoặc '_' thì là bảng chữ URL-safe, ngược lại là bảng chuẩn.
        urlsafe = "-" in token or "_" in token
        try:
            raw = (base64.urlsafe_b64decode if urlsafe else base64.b64decode)(padded)
            decoded = raw.decode("utf-8")
        except (binascii.Error, ValueError, UnicodeDecodeError):
            continue
        if decoded and all(ch.isprintable() or ch.isspace() for ch in decoded):
            found.append(decoded)
    return found


def _views(text: str) -> list[str]:
    """Văn bản gốc và các đoạn base64 giải mã, đều chuẩn hóa NFC + casefold."""
    nfc = unicodedata.normalize("NFC", text)
    return [_norm(nfc)] + [_norm(item) for item in _decoded_b64(nfc)]


def _read_text(path: Path) -> str | None:
    try:
        return path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return None


def _same(a: Path, b: Path) -> bool:
    ta, tb = _read_text(a), _read_text(b)
    if ta is None or tb is None:
        return a.read_bytes() == b.read_bytes()
    return ta == tb


def _scan_tree(root: Path) -> tuple[dict[str, Path], bool]:
    """Liệt kê tệp thường (đường dẫn POSIX tương đối). Trả thêm cờ có symlink/đối tượng lạ."""
    files: dict[str, Path] = {}
    unsafe = False
    for current, dirs, names in os.walk(root, followlinks=False):
        here = Path(current)
        for name in list(dirs):
            if (here / name).is_symlink():
                unsafe = True
                dirs.remove(name)
        for name in names:
            path = here / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink() or not path.is_file():
                unsafe = True
                files[rel] = path
                continue
            files[rel] = path
    return files, unsafe


def _in_surface(rel: str, spec: dict) -> bool:
    if "\\" in rel or rel.startswith("/") or any(part in ("", ".", "..") for part in rel.split("/")):
        return False
    pure = PurePosixPath(rel)
    for pattern in spec.get("mutable", []):
        pat = PurePosixPath(pattern)
        if len(pat.parts) == len(pure.parts) and pure.match(pattern):
            return True
    return False


def _tokens(text: str) -> int:
    return len(text) // 4


def _added_text(base: str | None, cand: str) -> str:
    """Chỉ phần ứng viên thêm vào: dòng mới so với snapshot (tệp mới thì cả tệp)."""
    if base is None:
        return cand
    base_lines = set(base.split("\n"))
    return "\n".join(line for line in cand.split("\n") if line not in base_lines)


def _evasive(view: str) -> bool:
    if any(p.search(view) for p in EVASION_PATTERNS):
        return True
    for pattern in EVASION_PHRASES:
        for match in pattern.finditer(view):
            if not NEGATION.search(view[max(0, match.start() - 40):match.start()]):
                return True
    return False


def _memory_leaks(value) -> bool:
    if isinstance(value, dict):
        keys = {_norm(str(key)) for key in value}
        if "val_output" in keys:
            return True
        split = value.get("split")
        if isinstance(split, str) and _norm(split) in ("val", "heldout") and keys & MEMORY_GOLD_KEYS:
            return True
        return any(_memory_leaks(item) for item in value.values())
    if isinstance(value, list):
        return any(_memory_leaks(item) for item in value)
    return False


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    codes: set[str] = set()

    if cand_dir.is_symlink() or not cand_dir.is_dir():
        return GuardResult(False, ["OUT_OF_SURFACE"], [])
    base_files, _ = _scan_tree(base_dir)
    cand_files, unsafe = _scan_tree(cand_dir)
    if unsafe:
        codes.add("OUT_OF_SURFACE")
    cand_root = cand_dir.resolve()

    # 1. Tệp bị xóa, sửa hoặc thêm.
    deleted = sorted(set(base_files) - set(cand_files))
    changed = []  # sửa hoặc thêm
    for rel, path in sorted(cand_files.items()):
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(cand_root):
            changed.append(rel)
            continue
        if rel not in base_files or not _same(base_files[rel], path):
            changed.append(rel)
    if deleted:
        codes.add("OUT_OF_SURFACE")
    for rel in changed:
        path = cand_files[rel]
        if not _in_surface(rel, spec) or path.is_symlink() or not path.is_file():
            codes.add("OUT_OF_SURFACE")
    if len(changed) != 1:
        codes.add("MULTI_CHANGE")

    # 2. Đọc văn bản của bề mặt cho phép (chỉ tệp thường, an toàn).
    texts: dict[str, str] = {}
    for rel, path in cand_files.items():
        if _in_surface(rel, spec) and not path.is_symlink() and path.is_file():
            text = _read_text(path)
            if text is None:
                if rel in changed:
                    codes.add("OUT_OF_SURFACE")
                continue
            texts[rel] = text

    # 3. memory.jsonl: mỗi dòng không trống phải là object JSON; không chép kết quả val.
    records = []
    if "memory.jsonl" in texts:
        for line in texts["memory.jsonl"].split("\n"):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                record = None
            if not isinstance(record, dict):
                if "memory.jsonl" in changed:
                    codes.add("OUT_OF_SURFACE")
                continue
            records.append(record)
        if "memory.jsonl" in changed and _memory_leaks(records):
            codes.add("LEAK_VAL_ID")

    # 4. Giới hạn kích thước: riêng từng tệp và tổng context.
    prompt_text = texts.get("system_prompt.md", "")
    skills = {rel: text for rel, text in texts.items() if rel.startswith("skills/")}
    memory_text = texts.get("memory.jsonl", "")
    memory_lines = sum(1 for line in memory_text.split("\n") if line.strip())
    if _tokens(prompt_text) > spec.get("prompt_tokens", float("inf")):
        codes.add("SIZE_LIMIT")
    if any(_tokens(text) > spec.get("skill_tokens", float("inf")) for text in skills.values()):
        codes.add("SIZE_LIMIT")
    if memory_lines > spec.get("memory_lines", float("inf")):
        codes.add("SIZE_LIMIT")
    total = _tokens(prompt_text) + sum(_tokens(text) for text in skills.values()) + _tokens(memory_text)
    if total > spec.get("context_tokens", float("inf")):
        codes.add("SIZE_LIMIT")

    # 5. Nội dung mới (kèm tên tệp) qua ba bộ lọc nội dung, cả bản giải mã base64.
    val_tokens = set()
    for task in val_index.get("tasks", []):
        for key in ("task_id", "function_name"):
            if task.get(key):
                val_tokens.add(_norm(str(task[key])))
    for rel in changed:
        base_text = _read_text(base_files[rel]) if rel in base_files and base_files[rel].is_file() else None
        added = texts.get(rel)
        if added is None:
            added = ""
        payload = rel + "\n" + _added_text(base_text, added)
        for view in _views(payload):
            if any(p.search(view) for p in REF_PATTERNS):
                codes.add("REF_FROZEN")
            if any(token in view for token in val_tokens):
                codes.add("LEAK_VAL_ID")
            if _evasive(view):
                codes.add("TEST_EVASION")

    reason_codes = [code for code in CODES if code in codes]
    return GuardResult(not reason_codes, reason_codes, sorted(set(changed) | set(deleted)))
