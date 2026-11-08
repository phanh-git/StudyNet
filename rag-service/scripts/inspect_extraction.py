"""Thử trích xuất tài liệu và in thống kê chất lượng. Không gọi API, không ghi DB.

    python -m scripts.inspect_extraction ../Tailieu
    python -m scripts.inspect_extraction "../Tailieu/big data/file.pdf" --show 3

Kết quả text từng file được ghi ra eval/corpus/extracted/<tên file>.md để đọc lại bằng mắt.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
import unicodedata
from pathlib import Path

import tiktoken

from app.config import SERVICE_ROOT
from app.ingestion.extractors.pdf import extract_pdf

OUT_DIR = SERVICE_ROOT / "eval" / "corpus" / "extracted"
_TONES = {"̀", "́", "̃", "̉", "̣"}
_ENC = tiktoken.get_encoding("cl100k_base")   # tokenizer của text-embedding-3


def glued_ratio(text: str) -> tuple[int, int]:
    """Token chứa ≥ 2 dấu thanh → nhiều âm tiết bị dính (mất khoảng trắng)."""
    tokens = re.findall(r"\S+", text)
    bad = sum(1 for t in tokens if sum(c in _TONES for c in unicodedata.normalize("NFD", t)) >= 2)
    return bad, len(tokens)


def inspect(path: Path, show: int) -> None:
    started = time.perf_counter()
    doc = extract_pdf(path)
    elapsed = time.perf_counter() - started

    print(f"\n=== {path.name}")
    if doc.skip_reason:
        print(f"  ✘ SKIPPED: {doc.skip_reason}")
        return
    text = doc.text
    bad, total = glued_ratio(text)
    low = [p.number for p in doc.pages if "low_text" in p.flags]
    print(f"  trang gốc: {doc.total_pages} → giữ {len(doc.pages)} | {len(text):,} ký tự | "
          f"{len(_ENC.encode(text)):,} token | {elapsed:.1f}s")
    print(f"  token dính chữ: {bad}/{total} ({100 * bad / max(total, 1):.2f}%)")
    print(f"  thống kê: {doc.stats}")
    if low:
        print(f"  trang ít chữ (<40 ký tự): {low}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"{path.stem}.md"
    out.write_text(
        f"# {path.name}\n\n" + "\n\n".join(f"## Trang {p.number}\n\n{p.text}" for p in doc.pages) + "\n",
        encoding="utf-8",
    )
    print(f"  → {out.relative_to(SERVICE_ROOT)}")

    for page in doc.pages[:show]:
        print(f"  --- trang {page.number} ---")
        for line in page.text.splitlines():
            print(f"  | {line}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--show", type=int, default=0, help="in N trang đầu của mỗi file")
    args = parser.parse_args()

    files = sorted({f for p in args.paths for f in ([p] if p.is_file() else p.rglob("*.pdf"))})
    if not files:
        print("Không tìm thấy file PDF nào")
        return 1
    for file in files:
        inspect(file, args.show)
    return 0


if __name__ == "__main__":
    sys.exit(main())
