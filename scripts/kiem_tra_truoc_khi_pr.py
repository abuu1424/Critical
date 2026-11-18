"""Chạy trên máy mình đúng các bước CI "Offline quality" trước khi push / mở Pull Request.

Script đọc thẳng `.github/workflows/offline-quality.yml` và chạy lần lượt các bước `run:` của job,
với cùng biến môi trường (thay `${{ runner.temp }}` bằng một thư mục tạm), nên luôn khớp với CI kể cả khi
workflow đổi. Bước cài thư viện (`pip install`) được bỏ qua: hãy cài trước bằng
`python -m pip install -r requirements.txt -r requirements-dev.txt`.

Ngoài các bước của CI, script kiểm tra thêm:
  - không có `.env`, `secrets.toml`, file -wal/-shm của SQLite hay `evaluation/results/` trong các file đã `git add`;
  - chạy xong không làm đổi file dữ liệu trong git (`data/`).

Cách chạy ở thư mục gốc repo (Git Bash trên Windows, hoặc terminal macOS/Linux):
    python scripts/kiem_tra_truoc_khi_pr.py
Kết thúc bằng "SẴN SÀNG MỞ PR" nếu mọi bước đạt; mã thoát khác 0 nếu có bước trượt.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "offline-quality.yml")
FORBIDDEN_SUFFIX = (".env", "secrets.toml", ".db-wal", ".db-shm")
FORBIDDEN_PREFIX = ("evaluation/results/", "venv/", ".venv/")

results: List[bool] = []


def report(ok: bool, title: str, detail: str = "") -> None:
    results.append(ok)
    print(f"[{'ĐẠT ' if ok else 'TRƯỢT'}] {title}" + (f"\n        {detail}" if detail else ""), flush=True)


def git(*args: str) -> str:
    try:
        out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    except FileNotFoundError:
        return ""
    return out.stdout if out.returncode == 0 else ""


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def read_workflow_steps(path: str) -> List[Tuple[str, Dict[str, str], str]]:
    """Đọc các bước (tên, env, lệnh run) của workflow. Chỉ cần đủ cho cú pháp YAML mà workflow dùng."""
    lines = open(path, encoding="utf-8").read().splitlines()
    steps: List[Tuple[str, Dict[str, str], str]] = []
    try:
        start = next(i for i, ln in enumerate(lines) if ln.strip() == "steps:")
    except StopIteration:
        return steps
    item_indent = None
    cur = None
    i = start + 1
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            i += 1
            continue
        ind = _indent(ln)
        if item_indent is None and ln.lstrip().startswith("- "):
            item_indent = ind
        if item_indent is not None and ind < item_indent:
            break
        body = ln.strip()
        if ind == item_indent and body.startswith("- "):
            if cur:
                steps.append((cur["name"], cur["env"], cur["run"]))
            cur = {"name": "", "env": {}, "run": ""}
            body = body[2:].strip()
            ind += 2
        if cur is None:
            i += 1
            continue
        key, _, value = body.partition(":")
        key, value = key.strip(), value.strip()
        if key == "name":
            cur["name"] = value.strip("'\"")
        elif key == "run":
            if value in ("|", "|-", ">", ">-"):
                block, j = [], i + 1
                while j < len(lines) and (not lines[j].strip() or _indent(lines[j]) > ind):
                    block.append(lines[j])
                    j += 1
                pad = min((_indent(b) for b in block if b.strip()), default=0)
                cur["run"] = "\n".join(b[pad:] for b in block).strip()
                i = j
                continue
            cur["run"] = value
        elif key == "env":
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or _indent(lines[j]) > ind):
                k, _, v = lines[j].strip().partition(":")
                if k:
                    cur["env"][k.strip()] = v.strip().strip("'\"")
                j += 1
            i = j
            continue
        i += 1
    if cur:
        steps.append((cur["name"], cur["env"], cur["run"]))
    return [s for s in steps if s[2]]


def check_staged_files() -> None:
    staged = [ln.strip() for ln in git("diff", "--cached", "--name-only").splitlines() if ln.strip()]
    bad = [f for f in staged if f.endswith(FORBIDDEN_SUFFIX) or f.startswith(FORBIDDEN_PREFIX)]
    report(not bad, f"Không có file bí mật / tạm trong các file đã git add ({len(staged)} file)",
           ("Bỏ khỏi commit: " + ", ".join(bad) + "  →  git restore --staged <tên file>") if bad else "")


def run_ci_steps() -> None:
    steps = read_workflow_steps(WORKFLOW)
    if not steps:
        report(False, "Đọc workflow CI", f"Không đọc được bước nào trong {WORKFLOW}")
        return
    bash = shutil.which("bash")
    if bash is None:
        report(False, "Tìm bash để chạy lệnh CI", "Cài Git for Windows (có Git Bash) hoặc chạy trên macOS/Linux.")
        return
    tmp = tempfile.mkdtemp(prefix="ci_offline_")
    try:
        for name, env_map, script in steps:
            if "pip install" in script:
                print(f"\n--- (bỏ qua) {name or 'cài thư viện'}: chạy tay nếu chưa cài ---")
                continue
            env = dict(os.environ)
            for key, value in env_map.items():
                env[key] = re.sub(r"\$\{\{\s*runner\.temp\s*\}\}", tmp.replace("\\", "/"), value)
            script = re.sub(r"\$\{\{\s*runner\.temp\s*\}\}", tmp.replace("\\", "/"), script)
            script = script.replace("python ", f'"{sys.executable}" ').replace("python -m", f'"{sys.executable}" -m')
            print(f"\n--- {name} ---", flush=True)
            out = subprocess.run([bash, "-e", "-c", script], cwd=ROOT, env=env, capture_output=True, text=True,
                                 encoding="utf-8", errors="replace")
            tail = [ln for ln in (out.stdout + out.stderr).splitlines() if ln.strip()][-12:]
            print("\n".join(tail))
            report(out.returncode == 0, name or "bước CI", "" if out.returncode == 0 else "Xem các dòng ở trên.")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    print(f"Kiểm tra repo: {ROOT}\nPython {sys.version.split()[0]}\n")
    check_staged_files()
    before = git("status", "--porcelain", "--", "data")
    run_ci_steps()
    after = git("status", "--porcelain", "--", "data")
    report(after == before, "Chạy xong không làm thay đổi file dữ liệu trong git (data/)",
           "" if after == before else "Thay đổi:\n" + after + "\n        Trả lại: git checkout -- data")
    ok = all(results)
    print("\n" + ("SẴN SÀNG MỞ PR" if ok else f"CHƯA ĐẠT: {results.count(False)} bước trượt, sửa rồi chạy lại."))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
