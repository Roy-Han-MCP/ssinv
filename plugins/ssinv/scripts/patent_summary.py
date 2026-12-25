# /// script
# requires-python = ">=3.12"
# dependencies = ["matplotlib>=3.9,<4"]
# ///
"""공시된 등록번호로 Google Patents 상세 페이지를 읽어 발명자·출원인을 붙이고 집계한다.

사용: uv run patent_summary.py <특허목록.csv> --company 회사명 --cache 폴더 --out 접두어
      [--alias 옛이름 ...]
입력 열: 등록번호,국가,발명의명칭,등록일,source_id (국가는 KR 또는 US)
출력: <접두어>_상세.csv, <접두어>_요약.md, <접두어>_출원연도.png
"""
import argparse
import csv
import html
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402  (backend를 먼저 정해야 한다)

from chart_font import use_korean_font  # noqa: E402

use_korean_font()
KINDS = {"자체": "#257de0", "공동": "#00b894", "취득": "#f47230", "해외": "#9aa5b1"}
LABELS = {"자체": "자체 출원", "공동": "공동 출원", "취득": "취득 (다른 회사가 출원)",
          "해외": "해외 등록"}
INK_SUB = "#666666"
GRANT = {"KR": "B1", "US": "B2"}
FIELDS = ["등록번호", "국가", "발명의명칭", "등록일", "source_id", "구분", "원출원인", "발명자",
          "출원일", "만료예정", "상태_구글추정", "CPC", "확인", "url"]


def page_url(row):
    digits = re.sub(r"\D", "", row["등록번호"])
    return f"https://patents.google.com/patent/{row['국가']}{digits}{GRANT[row['국가']]}/ko"


def fetch(url, cache):
    """robots.txt가 허용하는 /patent/ 상세 페이지만 받는다. 거절(429·503)이면 전체를 멈춘다."""
    path = cache / (url.split("/")[-2] + ".html")
    if path.exists():
        return path.read_text(encoding="utf-8")
    time.sleep(5)  # 1초 간격은 119건에서 429로 거절됐다 (2026-12-23)
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            text = response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        sys.exit(f"중단: {url} 응답 {error.code}. 우회하지 말고 나중에 다시 실행하세요.")
    path.write_text(text, encoding="utf-8")
    return text


def meta(text, scheme):
    pattern = rf'<meta name="DC\.(?:contributor|date)" content="([^"]*)" scheme="{scheme}">'
    return [html.unescape(value).strip() for value in re.findall(pattern, text)]


def first(pattern, text):
    match = re.search(pattern, text, re.S)
    return html.unescape(match[1]).strip() if match else ""


def parse(text):
    expiry = r'datetime="([\d-]+)">[^<]*</time>\s*<span itemprop="title">Anticipated expiration'
    return {
        "제목": first(r'<span itemprop="title">([^<]*)', text),
        "원출원인": meta(text, "assignee"),
        "발명자": meta(text, "inventor"),
        "출원일": (meta(text, "dateSubmitted") or [""])[0],
        "만료예정": first(expiry, text),
        "상태_구글추정": first(r'itemprop="status">([^<]*)', text),
        "CPC": first(r'itemprop="Code">([A-H]\d\d[A-Z])<', text),
    }


def plain(name):
    return re.sub(r"주식회사|\(주\)|㈜|[\W_]", "", name).lower()


def classify(country, assignees, own_names):
    """해외 특허는 출원 당시가 아니라 등록 당시 권리자가 나와서 자체·취득을 가릴 수 없다."""
    if country != "KR":
        return "해외"
    own = [plain(name) in own_names for name in assignees]
    if not own:
        return "미확인"
    if all(own):
        return "자체"
    return "공동" if any(own) else "취득"


def title_check(row, title):
    if row["국가"] != "KR":
        return "명칭 대조 안 함(외국어)"
    ratio = SequenceMatcher(None, plain(row["발명의명칭"]), plain(title)).ratio()
    return "일치" if ratio >= 0.8 else f"명칭 불일치: {title}"


def enrich(row, cache, own_names):
    url = page_url(row)
    text = fetch(url, cache)
    if text is None:
        return {**row, "구분": "미확인", "확인": "조회 실패", "url": url}
    page = parse(text)
    names = {key: "; ".join(page[key]) for key in ("원출원인", "발명자")}
    return {**row, **page, **names, "구분": classify(row["국가"], page["원출원인"], own_names),
            "확인": title_check(row, page["제목"]), "url": url}


def table(header, rows):
    if not rows:
        return ["없음"]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return lines + ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]


def inventor_rows(rows):
    """한 특허에 발명자가 여럿이면 각자 1건으로 센다."""
    years = {}
    for row in rows:
        for name in row["발명자"].split("; "):
            years.setdefault(name, []).append(row["출원일"][:4])
    ranked = sorted(years.items(), key=lambda item: (-len(item[1]), item[0]))
    return [(name, len(y), f"{len(y) / len(rows):.0%}", min(y), max(y)) for name, y in ranked]


def years_left(expiry, today):
    """5년 단위 구간 번호. 이미 지난 만료일은 -1."""
    if expiry < today.isoformat():
        return -1
    return (int(expiry[:4]) - today.year) // 5


def people_section(inside, others):
    ranked = inventor_rows(inside)
    lines = ["", "## 발명자 상위 10명 (자체·공동 출원, 출원 당시 기준)", ""]
    lines += table(["발명자", "건수", "참여 비중", "첫 출원", "최근 출원"], ranked[:10])
    lines += ["", f"발명자 총 {len(ranked)}명, 특허 {len(inside)}건.", "",
              "## 내부 연구자 집계에서 뺀 특허", ""]
    keys = ["등록번호", "구분", "발명의명칭", "원출원인", "발명자"]
    return lines + table(["등록번호", "구분", "명칭", "출원인", "발명자"],
                         [[row[key] for key in keys] for row in others])


def life_section(good, today):
    left = Counter(years_left(r["만료예정"], today) for r in good if r["만료예정"])
    names = {-1: "만료일 지남"}
    rows = [(names.get(k, f"{k * 5}~{k * 5 + 4}년"), n) for k, n in sorted(left.items())]
    lines = ["", "## 만료까지 남은 기간 (구글 추정 만료일)", ""]
    lines += table(["남은 기간", "건수"], rows)
    return lines + ["", f"만료일 정보 없음: {len(good) - sum(left.values())}건"]


def summary(rows, good, company, today):
    inside = [r for r in good if r["구분"] in ("자체", "공동")]
    lines = [f"# {company} 특허 요약", "",
             f"공시 목록 {len(rows)}건 중 {len(good)}건 확인. 조회일 {today}.", "",
             "## 출원 구분", ""]
    lines += table(["구분", "건수"], Counter(r["구분"] for r in good).most_common())
    lines += people_section(inside, [r for r in good if r not in inside])
    lines += ["", "## 기술 분류 (첫 CPC)", ""]
    lines += table(["CPC", "건수"], Counter(r["CPC"] or "없음" for r in good).most_common(8))
    lines += life_section(good, today)
    lines += ["", "## 확인하지 못한 특허", ""]
    lines += table(["등록번호", "명칭", "사유"],
                   [(r["등록번호"], r["발명의명칭"], r["확인"]) for r in rows if r not in good])
    return "\n".join(lines) + "\n"


def stack_bars(ax, rows, years):
    base = [0] * len(years)
    for kind, color in KINDS.items():
        counts = Counter(int(r["출원일"][:4]) for r in rows if r["구분"] == kind)
        values = [counts[year] for year in years]
        if counts:
            ax.bar(years, values, bottom=base, color=color, width=0.7, edgecolor="white",
                   label=LABELS[kind])
            base = [a + b for a, b in zip(base, values)]
    for year, total in zip(years, base):
        if total:
            ax.text(year, total, f"{total}", ha="center", va="bottom", fontsize=11)


def draw(rows, company, today, out):
    years = range(min(int(r["출원일"][:4]) for r in rows), today.year + 1)
    fig, ax = plt.subplots(figsize=(13.333, 7.5), dpi=150)
    fig.subplots_adjust(left=0.06, right=0.95, top=0.76, bottom=0.16)
    stack_bars(ax, rows, years)
    ax.set_xticks(years[::2] if len(years) > 15 else years)
    ax.yaxis.set_visible(False)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(colors=INK_SUB, labelsize=11, length=0)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.05), ncol=4, frameon=False, fontsize=12)
    fig.text(0.06, 0.92, f"{company} 보유 등록특허의 출원연도별 건수", fontsize=22, color="#191919")
    fig.text(0.06, 0.875, "심사 중인 출원은 빠져 최근 연도는 적게 보인다. 연구 축소로 읽지 않는다",
             fontsize=12, color=INK_SUB)
    fig.text(0.06, 0.05, f"출처: 회사 공시 특허 목록, Google Patents. {today} 조회, {len(rows)}건",
             fontsize=10.5, color=INK_SUB)
    fig.savefig(f"{out}_출원연도.png", facecolor="white")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="보유 특허와 발명자 집계")
    parser.add_argument("csv")
    parser.add_argument("--company", required=True)
    parser.add_argument("--alias", nargs="*", default=[], help="옛 회사명 등 자체 출원으로 볼 이름")
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    args.cache.mkdir(parents=True, exist_ok=True)
    own_names = {plain(name) for name in [args.company, *args.alias]}
    with open(args.csv, encoding="utf-8-sig", newline="") as f:
        rows = [enrich(row, args.cache, own_names) for row in csv.DictReader(f)]
    today = date.today()
    good = [r for r in rows if r["확인"] in ("일치", "명칭 대조 안 함(외국어)")]
    if not good:
        sys.exit("확인된 특허가 없음. 등록번호와 국가를 확인하세요.")
    text = summary(rows, good, args.company, today)
    Path(f"{args.out}_요약.md").write_text(text, encoding="utf-8")
    with open(f"{args.out}_상세.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    draw([r for r in good if r["구분"] in KINDS and r["출원일"]], args.company, today, args.out)
    print(f"확인 {len(good)}/{len(rows)}건. 저장: {args.out}_요약.md, _상세.csv, _출원연도.png")


if __name__ == "__main__":
    main()
