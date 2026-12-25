# /// script
# requires-python = ">=3.12"
# ///
"""종목 폴더를 Drive 동기화 폴더에 원본과 정제본으로 복사하고 해시로 대조한다.

사용: uv run publish.py <종목 폴더> --name 회사명_YYYYMMDD
원본: 전체 파일. 본인만 보는 폴더에 둔다.
정제본: SHARED에 적은 파일만 공유 폴더의 종목/ 아래에 둔다.
리포트 원본, 받은 웹 페이지, 모델, 메모는 넣지 않는다.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote, unquote

CONFIG = Path.home() / ".config/ssinv/config.json"
KEYS = Path.home() / ".config/korea-trade"
SHARED = ["00_동인형패키지.json", "00_범위.md", "발표본/목차.md", "발표본/기본자료.md",
          "발표본/공백목록.md", "발표본/검증_보고.md", "발표본/보강*.md",
          "발표본/그림/*.png", "근거/**/*.md", "근거/**/*.csv",
          "원자료/공시/**/*", "원자료/공시원문/**/*"]
NOT_SHARED = ["원자료/공시/IR자료/**/*"]
JUNK = {".DS_Store", "Thumbs.db", "desktop.ini"}
TEXT = {".md", ".csv", ".json", ".txt"}
LOCAL_PATH = re.compile(r"(?<![\w.~-])(?:/(?:Users|home|Volumes)/|[A-Za-z]:\\+Users\\+)"
                        r"[^\"'`|,)\n]*")
README = """# {name} 정제본

발표 기본자료 공유용 사본이다. 학습용이며 투자 조언이 아니다.

- 먼저 볼 것: `발표본/목차.md` → `발표본/기본자료.md` → `발표본/공백목록.md`
- 뺀 것: 증권사 리포트 원본, 받은 웹 페이지와 기사, 모델, 작업 메모.
  본문에 이 파일들의 경로가 나와도 이 폴더에는 없다. 출처는 `근거/소스대장.csv`에서 확인한다.
- `[증권사 추정]`은 증권사의 추정이며 사실이 아니다.
"""


def load_targets(work):
    if not CONFIG.exists():
        sys.exit(f"설정 파일이 없음: {CONFIG}. 먼저 /ssinv:setup 을 실행하세요.")
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    original, shared = (Path(config[k]).expanduser().resolve()
                        for k in ("original_dir", "shared_dir"))
    for folder in (original, shared):
        if not folder.is_dir():
            sys.exit(f"폴더가 없음: {folder}. Drive 앱과 설정의 경로를 확인하세요.")
    if original.is_relative_to(shared) or work.is_relative_to(shared):
        sys.exit("원본이나 작업 폴더가 공유 폴더 안에 있음. 설정에서 위치를 분리하세요.")
    return original, shared


def secret_values():
    """이 컴퓨터에 저장된 인증키와 URL로 바꾼 형태."""
    values = [p.read_text(encoding="utf-8").strip() for p in KEYS.glob("*.key")]
    values += [os.environ.get(name, "").strip() for name in ("DART_API_KEY", "DATA_GO_KR_KEY")]
    forms = {f for v in values for f in (v, quote(v, safe=""), unquote(v))}
    return [f.encode() for f in forms if len(f) >= 8]


def stop_on_secrets(files):
    secrets = secret_values()
    pattern = re.compile(rb"crtfc_key=[0-9a-f]{40}|Bearer [\w.-]{20,}")
    found = [path for path in files
             if any(s in (raw := path.read_bytes()) for s in secrets) or pattern.search(raw)]
    if found:
        sys.exit("인증키가 들어 있는 파일이 있어 멈춤:\n" + "\n".join(map(str, found)))


def list_files(work, patterns):
    return {p for pattern in patterns for p in work.glob(pattern)
            if p.is_file() and p.name not in JUNK}


def unused_name(parents, name):
    """한 곳에라도 같은 이름이 있으면 _2, _3을 붙인다. 원본과 정제본은 이름이 같아야 한다."""
    candidates = [name] + [f"{name}_{n}" for n in range(2, 100)]
    return next(c for c in candidates if not any((p / c).exists() for p in parents))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def without_local_paths(text, work):
    for form in (str(work), work.as_posix(), str(work).replace("\\", "\\\\")):
        text = text.replace(form, "(종목 폴더)")
    return LOCAL_PATH.sub("(로컬 경로)", text)


def copy_file(source, target, work, clean):
    """정제본의 텍스트에서는 이 컴퓨터의 경로를 지운다."""
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = source.read_bytes()
    if clean and source.suffix.lower() in TEXT:
        raw = without_local_paths(raw.decode("utf-8"), work).encode("utf-8")
    target.write_bytes(raw)
    if target.read_bytes() != raw:
        sys.exit(f"복사한 내용이 다름: {target}")


def publish(work, files, parent, name, clean):
    target = parent / name
    target.mkdir()
    for path in sorted(files):
        copy_file(path, target / path.relative_to(work), work, clean)
    if clean:
        (target / "README.md").write_text(README.format(name=name), encoding="utf-8")
    copied = sorted(p for p in target.rglob("*") if p.is_file())
    with open(target / "매니페스트.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["경로", "크기", "sha256"])
        writer.writerows([p.relative_to(target).as_posix(), p.stat().st_size, digest(p)]
                         for p in copied)
    print(f"{'정제본' if clean else '원본'}: {len(copied)}개 파일 → {target}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="원본·정제본을 Drive 동기화 폴더에 복사")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--name", required=True, help="만들 폴더 이름: 회사명_YYYYMMDD")
    parser.add_argument("--only", choices=["original", "shared"], help="한쪽만 복사")
    args = parser.parse_args()

    work = args.folder.resolve()
    if not (work / "발표본/기본자료.md").exists():
        sys.exit(f"발표본/기본자료.md가 없음: {work}. 목차 채움까지 끝낸 뒤 실행하세요.")
    original, shared = load_targets(work)
    everything = list_files(work, ["**/*"])
    stop_on_secrets(everything)
    refined = shared / "종목"
    refined.mkdir(exist_ok=True)
    name = unused_name([original, refined], args.name)
    if args.only != "shared":
        publish(work, everything, original, name, clean=False)
    if args.only != "original":
        publish(work, list_files(work, SHARED) - list_files(work, NOT_SHARED), refined, name,
                clean=True)
    print("동기화 폴더에 복사함. 업로드가 끝났는지는 Drive 앱에서 확인하세요.")


if __name__ == "__main__":
    main()
