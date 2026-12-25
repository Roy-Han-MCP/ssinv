# /// script
# requires-python = ">=3.12"
# ///
"""DART 공시 원문 ZIP을 읽기 쉬운 텍스트(md)로 바꾼다. 표는 | 로 나눈 행이 된다.

사용: uv run dart_text.py <공시.zip> [<공시.zip> ...] --out 폴더
출력: 폴더/<zip이름>__<문서이름>.md
"""
import argparse
import html
import re
import sys
from pathlib import Path
from zipfile import ZipFile

SKIP = r"(?is)<(style|script|head)\b.*?</\1>|<!--.*?-->"
CELL = r"(?is)<(td|th|te|tu)\b[^>]*>(.*?)</\1>"


def decode(raw):
    for encoding in ("utf-8", "cp949"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    sys.exit("문자 인코딩을 알 수 없음 (utf-8, cp949 아님).")


def plain(fragment):
    """태그를 지우고 공백을 한 칸으로 줄인다."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def table_row(match):
    cells = [plain(cell[1]) for cell in re.findall(CELL, match[1])]
    return "\n| " + " | ".join(cells) + " |\n" if any(cells) else "\n"


def to_text(source):
    text = re.sub(SKIP, " ", source)
    text = re.sub(r"(?is)<tr\b[^>]*>(.*?)</tr>", table_row, text)
    text = re.sub(r"(?is)<title\b[^>]*>(.*?)</title>", lambda m: f"\n\n## {plain(m[1])}\n", text)
    text = re.sub(r"(?i)</?(p|div|br|table|h\d|span)\b[^>]*>", "\n", text)
    text = html.unescape(re.sub(r"</?[A-Za-z][^>]*>|<[?!][^>]*>", " ", text))
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in text.splitlines()]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"
    return re.sub(r"\|\n+(?=\|)", "|\n", text)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="DART 공시 ZIP → 텍스트")
    parser.add_argument("zips", nargs="+", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    for path in args.zips:
        with ZipFile(path) as bundle:
            names = [n for n in bundle.namelist() if n.lower().endswith((".xml", ".html", ".htm"))]
            if not names:
                sys.exit(f"문서가 없는 ZIP: {path}")
            for name in names:
                target = args.out / f"{path.stem}__{Path(name).stem}.md"
                text = to_text(decode(bundle.read(name)))
                target.write_text(text, encoding="utf-8")
                print(f"{target} ({len(text):,}자)")


if __name__ == "__main__":
    main()
