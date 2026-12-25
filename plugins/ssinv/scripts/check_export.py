# /// script
# requires-python = ">=3.12"
# ///
"""종목 폴더가 기준 결과와 같은 수준인지 잰다. 미달이 있으면 종료 코드 1.

사용: uv run check_export.py <종목 폴더>
기준값은 2026-12-07에 만든 4종목(심텍, 지니언스, 신성이엔지, 두산테스나)의 최저치에서 정했다.
분량과 빠진 자료를 재는 도구다. 내용이 맞는지는 검증_보고.md의 원문 대조로 확인한다.
"""
import argparse
import csv
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

FILES = ["00_범위.md", "00_동인형패키지.json", "README.md", "발표본/목차.md", "발표본/기본자료.md",
         "발표본/공백목록.md", "발표본/검증_보고.md", "근거/소스대장.csv", "근거/자료수집_목록.md",
         "근거/미확보_목록.md", "근거/사이트비교_국문영문.md", "근거/해외소스_후보.csv",
         "근거/리포트_추출표.csv", "근거/컨센_편향측정.md"]
SERVICES = ["company", "list", "fnlttSinglAcntAll", "hyslrSttus", "hyslrChgSttus", "mrhlSttus",
            "majorstock", "elestock", "stockTotqySttus", "tesstkAcqsDspsSttus", "irdsSttus",
            "piicDecsn", "cprndNrdmpBlce", "alotMatter", "exctvSttus", "empSttus",
            "otrCprInvstmntSttus", "accnutAdtorNmNdAdtOpinion"]
MINIMUM = {"소절": 25, "표": 25, "숫자": 500}
SOURCES, CITED, STATEMENTS, BROKERS = 40, 15, 8, 5
ACCOUNTS = {"매출": "ifrs-full_Revenue", "영업이익": "dart_OperatingIncomeLoss",
            "순이익": "ifrs-full_ProfitLoss"}
QUARTERS = ["11013", "11012", "11014", "11011"]
BROKER_COLUMNS = ("증권사", "발행처", "발행기관", "기관")
REPORT_DATE_COLUMNS = ("작성일", "발행일")
NOT_BROKERS = ("IR협의회",)
OPINION = re.compile(r"목표주가\D{0,6}\d|적극 매수|매수 추천|저평가|고평가|유망|매력적")
SOURCE_ID = re.compile(r"(?<![\w-])(?:D|C|W|IR|F|R|N|V)\d{2}(?!\w)")

results = []


def report(ok, item, detail, level="미달"):
    results.append((("통과" if ok else level), item, detail))


def read_csv(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_responses(work):
    """CLI가 저장한 조회 결과만 (서비스, 조건, 행)으로 모은다."""
    found = []
    for path in sorted((work / "원자료/cli").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "service" in data:
            found.append((data["service"], data.get("query", {}), data.get("rows", [])))
    return found


def check_files(work):
    missing = [f for f in FILES if not (work / f).exists()]
    report(not missing, "산출물 파일", f"{len(FILES) - len(missing)}/{len(FILES)}"
           + (f", 없음: {', '.join(missing)}" if missing else ""))


def check_collection(responses):
    names = {service for service, _, _ in responses}
    missing = [s for s in SERVICES if f"dart-{s}" not in names]
    report(not missing, "DART 조회", f"{len(SERVICES) - len(missing)}/{len(SERVICES)}종"
           + (f", 없음: {', '.join(missing)}" if missing else ""))
    report("prices" in names, "시세 조회", "있음" if "prices" in names else "prices 없음")
    count = sum(s == "dart-fnlttSinglAcntAll" for s, _, _ in responses)
    report(count >= STATEMENTS, "재무제표 조회", f"{count}건 (기준 {STATEMENTS}, 연간 3년+분기)")
    report("dart-fnlttMultiAcnt" in names, "동종사 재무 조회",
           "있음" if "dart-fnlttMultiAcnt" in names else "dart-fnlttMultiAcnt 없음", "주의")


def check_document(work, text):
    counts = {"소절": len(re.findall(r"^## ", text, re.M)),
              "표": len(re.findall(r"^\|[-: |]+\|\s*$", text, re.M)),
              "숫자": len(re.findall(r"\d[\d,.]{2,}", text))}
    for name, least in MINIMUM.items():
        report(counts[name] >= least, f"기본자료 {name}", f"{counts[name]} (기준 {least})")
    for label in ("[공시]", "[회사 서술]", "[증권사 추정]", "확정 대기"):
        report(label in text, f"표시 {label}", f"{text.count(label)}회")
    opinions = [line.strip()[:80] for line in text.splitlines() if OPINION.search(line)]
    report(not opinions, "판단·목표가 문구", " / ".join(opinions) or "없음", "주의")
    slides = re.findall(r"^\| *(\d+)", (work / "발표본/목차.md").read_text(encoding="utf-8"), re.M)
    report(bool(slides) and 25 <= max(map(int, slides)) <= 30, "본편 장수",
           f"{max(map(int, slides), default=0)}장 (기준 25~30)", "주의")
    charts = len(list((work / "발표본/그림").glob("*손익흐름*.png")))
    report(charts >= 2, "손익 흐름 그림", f"{charts}개 (기준 2). 없으면 공백목록에 이유", "주의")


def check_sources(work, text):
    ids = {row.get("source_id", "").strip() for row in read_csv(work / "근거/소스대장.csv")} - {""}
    report(len(ids) >= SOURCES, "소스대장", f"{len(ids)}건 (기준 {SOURCES})")
    cited = {i for i in ids if re.search(rf"(?<![\w-]){re.escape(i)}(?!\w)", text)}
    report(len(cited) >= CITED, "인용한 소스", f"{len(cited)}건 (기준 {CITED})")
    unknown = sorted(set(SOURCE_ID.findall(text)) - ids)
    report(not unknown, "소스대장에 없는 인용", ", ".join(unknown) or "없음")


def amounts(value):
    """기본자료에서 쓰는 단위(백만원, 억원)로 바꾼 표기."""
    number = abs(int(value))
    return {f"{number / unit:,.{digits}f}"
            for unit, digits in ((10**6, 0), (10**8, 0), (10**8, 1))}


def newest(responses, annual):
    """손익이 있는 재무제표 중 가장 새것. 같은 기간이면 연결을 고른다."""
    chosen = [(q, rows) for s, q, rows in responses if s == "dart-fnlttSinglAcntAll"
              and (q["reprt_code"] == "11011") == annual
              and any(r["account_id"] == ACCOUNTS["영업이익"] for r in rows)]
    return max(chosen, default=None, key=lambda s: (
        s[0]["bsns_year"], QUARTERS.index(s[0]["reprt_code"]), s[0]["fs_div"] == "CFS"))


def income_values(statement, fields):
    """재무제표에서 (설명, 원 단위 값)을 뽑는다."""
    query, rows = statement
    for name, account_id in ACCOUNTS.items():
        row = next((r for r in rows if r["account_id"] == account_id
                    and r["sj_div"] in ("IS", "CIS")), {})
        for field in fields:
            value = (row.get(field) or "").replace(",", "")
            if re.fullmatch(r"-?\d+", value):
                yield f"{query['bsns_year']} {query['reprt_code']} {name} {field}", value


def check_income(responses, text):
    """최근 사업보고서 3개년과 최신 분기 누적 손익이 기본자료에 같은 값으로 있는지 본다."""
    annual, interim = newest(responses, True), newest(responses, False)
    if not annual or not interim:
        report(False, "손익 숫자 대조", "연간 또는 분기 재무제표에 손익이 없음")
        return
    values = [*income_values(annual, ["thstrm_amount", "frmtrm_amount", "bfefrmtrm_amount"]),
              *income_values(interim, ["thstrm_add_amount"])]
    numbers = set(re.findall(r"\d[\d,]*(?:\.\d)?", text))
    missing = [f"{name} {value}원" for name, value in values if not amounts(value) & numbers]
    report(bool(values) and not missing, "손익 숫자 대조",
           "; ".join([f"{len(values)}개 중 불일치 {len(missing)}개", *missing]))


def recent_brokers(work, rows):
    """기준일 앞 12개월에 리포트를 낸 증권사. 증권사가 아닌 기관은 빼고 센다."""
    package = work / "00_동인형패키지.json"
    if not package.exists():
        return set()
    as_of = date.fromisoformat(json.loads(package.read_text(encoding="utf-8"))["as_of"])
    since = (as_of - timedelta(days=365)).isoformat()
    name = next((c for c in BROKER_COLUMNS if rows and c in rows[0]), None)
    day = next((c for c in REPORT_DATE_COLUMNS if rows and c in rows[0]), None)
    if not name or not day:
        return set()
    return {r[name] for r in rows if r[name] and r[day] >= since
            and not any(word in r[name] for word in NOT_BROKERS)}


def check_reports(work):
    rows = read_csv(work / "근거/리포트_추출표.csv")
    report(len(rows) >= 10, "리포트 추출표", f"{len(rows)}행 (기준 10)")
    brokers = recent_brokers(work, rows)
    report(len(brokers) >= BROKERS, "최근 12개월 증권사", f"{len(brokers)}곳 (목표 {BROKERS}): "
           + ", ".join(sorted(brokers)), "주의")
    locks = sorted((work / "모델").glob("초안잠금*.md"))
    report(bool(locks), "초안 잠금", locks[0].name if locks else "없음")
    received = [p for p in (work / "원자료/리포트").rglob("*")
                if p.is_file() and not p.name.startswith(".")]
    report(bool(received), "리포트 원본", f"{len(received)}개", "주의")
    if locks and received:
        first = min(p.stat().st_mtime for p in received)
        report(locks[0].stat().st_mtime < first, "잠금이 리포트보다 먼저", "파일 시각 기준")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="종목 폴더의 수준 점검")
    parser.add_argument("folder", type=Path)
    work = parser.parse_args().folder.resolve()
    for needed in ("발표본/기본자료.md", "발표본/목차.md"):
        if not (work / needed).exists():
            sys.exit(f"{needed}가 없음: {work}")

    text = (work / "발표본/기본자료.md").read_text(encoding="utf-8")
    responses = load_responses(work)
    check_files(work)
    check_collection(responses)
    check_sources(work, text)
    check_document(work, text)
    check_income(responses, text)
    check_reports(work)

    for status, item, detail in results:
        print(f"[{status}] {item}: {detail}")
    failed = sum(status == "미달" for status, _, _ in results)
    print(f"\n미달 {failed}, 주의 {sum(s == '주의' for s, _, _ in results)}, "
          f"통과 {sum(s == '통과' for s, _, _ in results)}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
