# /// script
# requires-python = ">=3.12"
# ///
"""DART 배당 JSON(alotMatter, 사업보고서)으로 최근 3개년 배당 실적표(md)를 출력한다.

사용: uv run dividend_table.py <alotMatter.json> [--separate-only] > 표.md
연결재무제표가 없는 회사는 DART가 별도 값을 연결 칸에 넣는다. 이때 --separate-only를 쓴다.
공시된 배당성향을 총액 ÷ 순이익으로 다시 계산해 0.5%p 넘게 다르면 표시한다.
"""
import argparse
import json
import sys
from pathlib import Path


def number(text):
    text = (text or "").replace(",", "").strip()
    return None if text in ("", "-") else float(text)


def load(path):
    """항목별 [전전기, 전기, 당기] 값을 만든다. 종류가 나뉜 항목은 보통주만 쓴다."""
    rows = json.loads(Path(path).read_text(encoding="utf-8"))["rows"]
    table = {}
    for row in rows:
        if row.get("stock_knd") in (None, "", "-", "보통주"):
            values = [number(row.get(k)) for k in ("lwfr", "frmtrm", "thstrm")]
            table.setdefault(row["se"], values)
    year = int(rows[0]["stlm_dt"][:4])
    return table, [year - 2, year - 1, year]


def net_income(table, separate_only):
    """연결 순이익을 쓰고, 연결이 비어 있는 해만 별도를 쓴다."""
    if separate_only:
        return [(value, "별도") for value in table["(연결)당기순이익(백만원)"]]
    pairs = zip(table["(연결)당기순이익(백만원)"], table["(별도)당기순이익(백만원)"])
    return [(c, "연결") if c is not None else (s, "별도") for c, s in pairs]


def payout_cell(disclosed, total, income, basis):
    if income is None:
        return "순이익 공시 없음"
    if income <= 0:
        return "산출 안 함 (순손실)"
    if total is None:
        return "-"
    calculated = total / income * 100
    if disclosed is None:
        return f"{calculated:.1f}% (계산, {basis})"
    if abs(calculated - disclosed) > 0.5:
        return f"**상충**: 공시 {disclosed:.1f}% / 계산 {calculated:.1f}% ({basis})"
    return f"{disclosed:.1f}% ({basis})"


def average_line(totals, incomes):
    if None in totals or any(not i or i < 0 for i, _ in incomes):
        return "3개년 평균 배당성향: 산출 안 함 (순손실·무배당·미기재 연도 포함)"
    if len({basis for _, basis in incomes}) > 1:
        return "3개년 평균 배당성향: 산출 안 함 (연결·별도 순이익이 섞여 있음)"
    simple = sum(t / i for t, (i, _) in zip(totals, incomes)) / 3 * 100
    pooled = sum(totals) / sum(i for i, _ in incomes) * 100
    return (f"3개년 평균 배당성향(계산): 연도별 단순평균 {simple:.1f}% / "
            f"3년 총액 기준 {pooled:.1f}%")


def show(value, form="{:,.0f}"):
    return "-" if value is None else form.format(value)


def split_rows(table):
    """액면가가 바뀌었으면(분할·병합) 주당 배당을 최근 액면가 기준으로 환산한다."""
    pars = table["주당액면가액(원)"]
    if None in pars or len(set(pars)) == 1:
        return []
    dividends = table["주당 현금배당금(원)"]
    adjusted = [None if d is None else d * pars[-1] / p for d, p in zip(dividends, pars)]
    return [("액면가(원)", [show(p) for p in pars]),
            ("주당 배당, 최근 액면가 기준(계산)", [show(v, "{:,.1f}") for v in adjusted])]


def build_rows(table, years, incomes):
    totals = table["현금배당금총액(백만원)"]
    disclosed = table["(연결)현금배당성향(%)"]
    payouts = [payout_cell(d, t, i, b) for d, t, (i, b) in zip(disclosed, totals, incomes)]

    return [
        ("구분", [f"{y}" for y in years]),
        ("---", ["---"] * 3),
        ("주당 현금배당(원, 보통주)", [show(v) for v in table["주당 현금배당금(원)"]]),
        *split_rows(table),
        ("현금배당 총액(백만원)", [show(v) for v in totals]),
        ("순이익(백만원)", [f"{show(i)} ({b})" for i, b in incomes]),
        ("배당성향", payouts),
        ("시가배당률(보통주)", [show(v, "{:.2f}%") for v in table["현금배당수익률(%)"]]),
    ]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="3개년 배당 실적표")
    parser.add_argument("json")
    parser.add_argument("--separate-only", action="store_true", help="연결재무제표가 없는 회사")
    args = parser.parse_args()

    table, years = load(args.json)
    incomes = net_income(table, args.separate_only)
    for label, cells in build_rows(table, years, incomes):
        print(f"| {label} | " + " | ".join(cells) + " |")
    print(f"\n- {average_line(table['현금배당금총액(백만원)'], incomes)}")
    print("- `-`는 공시에 값이 없다는 뜻이다. 무배당인지는 배당결정 공시로 확인한다.")


if __name__ == "__main__":
    main()
