# /// script
# requires-python = ">=3.12"
# dependencies = ["matplotlib>=3.9,<4"]
# ///
"""DART 손익 JSON(fnlttSinglAcntAll)으로 매출→순이익 흐름 그림(PNG)을 만든다.

사용: uv run income_sankey.py <손익.json> --name 회사명 --source "출처" --out 그림.png
      [--products 제품매출.csv]   (열: 항목,금액_백만원,source_id)
검산이 맞지 않으면 그림을 만들지 않고 멈춘다.
"""
import argparse
import csv
import json
import sys
from pathlib import Path as FilePath

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402  (backend를 먼저 정해야 한다)
from matplotlib.patches import PathPatch, Rectangle  # noqa: E402
from matplotlib.path import Path  # noqa: E402
from matplotlib.patheffects import withStroke  # noqa: E402

from chart_font import use_korean_font  # noqa: E402

use_korean_font()

COLORS = {"revenue": "#257de0", "profit": "#00b894", "cost": "#b4b4b4", "loss": "#ec4647",
          "income": "#6a4ce2", "pool": "#666666"}
INK, INK_SUB = "#191919", "#666666"

REVENUE = "ifrs-full_Revenue"
COGS = "ifrs-full_CostOfSales"
SGA_TOTAL = "dart_TotalSellingGeneralAdministrativeExpenses"
SGA_PARTS = ["ifrs-full_SellingExpense", "ifrs-full_GeneralAndAdministrativeExpense",
             "dart_OrdinaryDevelopmentExpenseSellingGeneralAdministrativeExpenses"]
OPERATING = "dart_OperatingIncomeLoss"
PRETAX = "ifrs-full_ProfitLossBeforeTax"
TAX = "ifrs-full_IncomeTaxExpenseContinuingOperations"
DISCONTINUED = "ifrs-full_ProfitLossFromDiscontinuedOperations"
NET = "ifrs-full_ProfitLoss"
NONOP_PLUS = ["ifrs-full_FinanceIncome", "dart_OtherGains", "dart_NonOperatingIncome"]
NONOP_MINUS = ["ifrs-full_FinanceCosts", "dart_OtherLosses", "dart_NonOperatingExpense"]
EQUITY_WORDS = ("지분법", "관계기업", "공동기업", "종속기업")
EQUITY_EXCLUDE = ("자본변동", "포괄")
REPORT_NAMES = {"11011": "연간", "11012": "상반기 누적", "11013": "1분기", "11014": "1~3분기 누적"}


def load_statement(path):
    """손익 행을 읽는다. 분기·반기 보고서는 3개월 값이 아니라 누적 값을 쓴다."""
    data = json.loads(FilePath(path).read_text(encoding="utf-8"))
    query = data["query"]
    interim = query["reprt_code"] != "11011"
    rows = {}
    for section in ("IS", "CIS"):
        for row in data["rows"]:
            if row.get("sj_div") != section:
                continue
            raw = (row.get("thstrm_add_amount") if interim else "") or row.get("thstrm_amount")
            if not raw:
                continue
            key = (row["account_id"], row["account_nm"])
            rows.setdefault(key, int(raw.replace(",", "")))
    if not rows:
        sys.exit(f"손익 행이 없음: {path} ({query}). 연결이 비어 있으면 별도(OFS) 파일을 쓰세요.")
    return query, rows


def by_id(rows, account_id):
    return next((value for (aid, _), value in rows.items() if aid == account_id), None)


def require(rows, account_id, label):
    value = by_id(rows, account_id)
    if value is None:
        sys.exit(f"'{label}' 계정({account_id})이 없음. 계정 목록: {sorted(n for _, n in rows)}")
    return value


def check(label, calculated, reported):
    """원 단위로 비교한다. 공시의 반올림 표시 차이만 허용한다."""
    if abs(calculated - reported) > 1_000_000:
        sys.exit(f"검산 실패: {label} 계산 {calculated:,}원 ≠ 공시 {reported:,}원 "
                 f"(차이 {calculated - reported:,}원). 빠진 계정이 있는지 확인하세요.")
    print(f"검산 통과: {label} {reported:,}원 (차이 {calculated - reported:,})")


def is_equity_method(account_id, name):
    if "Comprehensive" in account_id or any(w in name for w in EQUITY_EXCLUDE):
        return False
    return any(w in name for w in EQUITY_WORDS)


def nonoperating_items(rows):
    """영업외 항목을 (이름, 손익에 더할 값) 목록으로 만든다."""
    items = []
    for (account_id, name), value in rows.items():
        if account_id in NONOP_MINUS:
            items.append((name, -value))
        elif account_id in NONOP_PLUS:
            items.append((name, value))
        elif is_equity_method(account_id, name):
            # 손상차손은 비용을 양수로 적는다(신성이엔지 2025 별도)
            items.append((name, -value if "손상차손" in name and "환입" not in name else value))
    return [(name, value) for name, value in items if value]


def fix_tax_sign(pretax, tax, discontinued, net):
    """법인세수익을 양수로 적은 공시가 있다(두산테스나 2025). 부호만 다르면 바로잡고 알린다."""
    if tax and pretax - tax + discontinued != net and pretax + tax + discontinued == net:
        print(f"주의: 법인세 {tax:,}원의 부호가 순이익과 맞지 않아 뒤집어 계산함. 원문 확인 필요")
        return -tax
    return tax


def extract(rows):
    revenue = require(rows, REVENUE, "매출액")
    operating = require(rows, OPERATING, "영업이익")
    pretax = require(rows, PRETAX, "세전이익")
    tax = by_id(rows, TAX) or 0
    net = require(rows, NET, "당기순이익")
    cogs = require(rows, COGS, "매출원가")
    sga = by_id(rows, SGA_TOTAL)
    if sga is None:
        sga = sum(by_id(rows, part) or 0 for part in SGA_PARTS)
    items = nonoperating_items(rows)
    discontinued = by_id(rows, DISCONTINUED) or 0

    check("영업이익", revenue - cogs - sga, operating)
    check("세전이익", operating + sum(v for _, v in items), pretax)
    tax = fix_tax_sign(pretax, tax, discontinued, net)
    check("순이익", pretax - tax + discontinued, net)
    if discontinued:
        items.append(("중단영업손익", discontinued))
    return {"revenue": revenue, "cogs": cogs, "sga": sga, "operating": operating,
            "tax": tax, "net": net, "items": items}


def read_products(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [(r["항목"], float(r["금액_백만원"].replace(",", "")), r["source_id"])
                for r in csv.DictReader(f)]


def load_products(path, revenue):
    rows = read_products(path)
    if any(amount < 0 for _, amount, _ in rows):
        sys.exit("제품 매출에 음수(연결조정 등)가 있음. 조정 후 금액으로 합쳐서 넣으세요.")
    if not all(source for _, _, source in rows):
        sys.exit("제품 매출 CSV에 source_id가 빈 행이 있음.")
    total = sum(amount for _, amount, _ in rows)
    if abs(total - revenue / 1e6) > len(rows):
        sys.exit(f"제품 합계 {total:,.0f} ≠ 매출 {revenue / 1e6:,.0f} (백만원). "
                 "기간과 연결/별도 기준이 같은지 확인하세요.")
    print(f"검산 통과: 제품 합계 {total:,.0f} = 매출 {revenue / 1e6:,.0f} (백만원)")
    return [(name, amount * 1e6) for name, amount, _ in rows if amount]


def build_graph(s, products):
    """노드 {이름: (열, 금액, 색)}와 연결 [(출발, 도착, 금액)]을 만든다.

    손실은 음수 띠로 그릴 수 없으므로, 비용을 메우는 유입 노드로 넣는다.
    """
    gross = s["revenue"] - s["cogs"]
    op = s["operating"]
    nodes = {"매출": (1, s["revenue"], "revenue"), "매출원가": (2, s["cogs"], "cost"),
             "판관비": (3, s["sga"], "cost")}
    links = []
    for name, amount in products:
        label = f"{name} "  # 뒤 공백: 제품명이 '매출' 같은 손익 항목명과 같아도 구분된다
        nodes[label] = (0, amount, "revenue")
        links.append((label, "매출", amount))

    if gross >= 0:
        nodes["매출총이익"] = (2, gross, "profit")
        links += [("매출", "매출총이익", gross), ("매출", "매출원가", s["cogs"]),
                  ("매출총이익", "판관비", min(gross, s["sga"]))]
    else:
        links += [("매출", "매출원가", s["revenue"]), ("영업손실", "매출원가", -gross)]
    if op >= 0:
        nodes["영업이익"] = (3, op, "profit")
        links.append(("매출총이익", "영업이익", op))
    else:
        nodes["영업손실"] = (2 if gross >= 0 else 1, -op, "loss")
        links.append(("영업손실", "판관비", s["sga"] - max(gross, 0)))
    add_bottom(nodes, links, s)
    return nodes, [link for link in links if link[2] > 0]


def positive(rows):
    return [row for row in rows if row[1] > 0]


def add_bottom(nodes, links, s):
    """영업이익 아래(영업외·법인세·순이익)를 한 지점에 모았다가 나눈다."""
    op, tax, net = s["operating"], s["tax"], s["net"]
    plus = sum(v for _, v in positive(s["items"]))
    minus = plus - sum(v for _, v in s["items"])
    sources = positive([("영업이익", op, "profit"), ("영업외수익", plus, "income"),
                        ("법인세수익", -tax, "income"), ("순손실", -net, "loss")])
    sinks = positive([("순이익", net, "profit"), ("영업손실 반영", -op, "loss"),
                      ("영업외비용", minus, "cost"), ("법인세", tax, "cost")])
    pool = "영업외·세금 반영"
    nodes[pool] = (4, sum(value for _, value, _ in sources), "pool")
    nodes.update({name: (3, value, color) for name, value, color in sources})
    nodes.update({name: (5, value, color) for name, value, color in sinks})
    links += [(name, pool, value) for name, value, _ in sources]
    links += [(pool, name, value) for name, value, _ in sinks]


ORDER = ["매출총이익", "영업이익", "순이익", "영업손실", "영업손실 반영", "영업외수익",
         "법인세수익", "순손실", "영업외비용", "법인세", "판관비", "매출원가"]


def group_columns(nodes):
    columns = {}
    for name, (col, value, _) in nodes.items():
        columns.setdefault(col, []).append((name, value))
    for members in columns.values():
        members.sort(key=lambda m: ORDER.index(m[0]) if m[0] in ORDER else -1)
    return columns


def layout(nodes, label_height=0.105, gap=0.016, usable=0.98):
    """열마다 위에서 아래로 쌓는다. 얇은 노드도 라벨이 겹치지 않게 간격을 둔다."""
    columns = group_columns(nodes)

    def height(members, scale):
        return sum(max(v * scale + gap, label_height) for _, v in members)

    biggest = max(sum(v for _, v in m) for m in columns.values())
    scale = usable / biggest
    while max(height(m, scale) for m in columns.values()) > usable:
        scale *= 0.97
    boxes = {}
    for col, members in columns.items():
        y = usable
        for name, value in members:
            size = value * scale
            slot = max(size + gap, label_height)
            boxes[name] = (col, y - (slot - size) / 2, size)
            y -= slot
    return boxes


def draw_band(ax, x0, x1, top0, top1, size0, size1, color):  # noqa: PLR0913  (좌표)
    mid = (x0 + x1) / 2
    points = [(x0, top0), (mid, top0), (mid, top1), (x1, top1), (x1, top1 - size1),
              (mid, top1 - size1), (mid, top0 - size0), (x0, top0 - size0), (x0, top0)]
    codes = [Path.MOVETO, Path.CURVE4, Path.CURVE4, Path.CURVE4, Path.LINETO,
             Path.CURVE4, Path.CURVE4, Path.CURVE4, Path.CLOSEPOLY]
    ax.add_patch(PathPatch(Path(points, codes), facecolor=color, alpha=0.32, lw=0))


def draw_links(ax, nodes, links, boxes, width):
    """노드 안에서는 상대 노드의 높이 순서대로 띠를 붙여 교차를 줄인다."""
    starts, ends = {}, {}
    for a, b, v in sorted(links, key=lambda k: -boxes[k[1]][1]):
        used = starts.get(a, 0)
        starts[a] = used + v
        starts[(a, b)] = used
    for a, b, v in sorted(links, key=lambda k: -boxes[k[0]][1]):
        used = ends.get(b, 0)
        ends[b] = used + v
        ends[(a, b)] = used
    for a, b, v in links:
        (ca, ta, ha), (cb, tb, hb) = boxes[a], boxes[b]
        ra, rb = ha / nodes[a][1], hb / nodes[b][1]
        tone = nodes[a][2] if nodes[b][2] == "pool" else nodes[b][2]
        draw_band(ax, ca + width, cb, ta - starts[(a, b)] * ra, tb - ends[(a, b)] * rb,
                  v * ra, v * rb, COLORS[tone])


def format_won(value):
    if value >= 1e11:
        return f"{value / 1e8:,.0f}억"
    if value >= 1e7:
        return f"{value / 1e8:,.1f}억"
    return f"{value / 1e6:,.0f}백만원"


def render(nodes, links, revenue, title, note, out):  # noqa: PLR0913  (그림 요소)
    boxes = layout(nodes)
    width = 0.07
    fig, ax = plt.subplots(figsize=(13.333, 7.5), dpi=150)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.86, bottom=0.1)
    draw_links(ax, nodes, links, boxes, width)
    for name, (col, top, size) in boxes.items():
        value, kind = nodes[name][1], nodes[name][2]
        ax.add_patch(Rectangle((col, top - size), width, size, facecolor=COLORS[kind],
                               edgecolor=COLORS[kind], lw=0.8))
        if kind == "pool":
            ax.text(col + width / 2, top + 0.02, name, ha="center", va="bottom",
                    fontsize=11, color=INK_SUB)
            continue
        text = f"{name.strip()}\n{format_won(value)} ({value / revenue:.1%})"
        ax.text(col + width + 0.04, top - size / 2, text, va="center", fontsize=12.5, color=INK,
                linespacing=1.35, path_effects=[withStroke(linewidth=3.5, foreground="white")])
    first = min(col for col, _, _ in boxes.values())
    ax.set_xlim(first - 0.03, 5.95)
    ax.set_ylim(-0.02, 1.02)
    ax.axis("off")
    fig.text(0.025, 0.93, title, fontsize=22, weight="bold", color=INK)
    guide = "괄호는 매출 대비 비율. 띠 두께는 금액에 비례"
    if any(kind == "loss" for _, _, kind in nodes.values()):
        guide += ". 빨간색은 손실: 수익으로 비용을 다 메우지 못해 모자란 금액"
    fig.text(0.025, 0.885, guide, fontsize=12, color=INK_SUB)
    fig.text(0.025, 0.03, note, fontsize=10.5, color=INK_SUB, linespacing=1.5)
    fig.savefig(out, facecolor="white")


def describe_items(items):
    def join(sign):
        return " + ".join(f"{n} {abs(v) / 1e8:,.1f}" for n, v in items if v * sign > 0) or "없음"
    return f"영업외수익(억원) = {join(1)}   |   영업외비용(억원) = {join(-1)}"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="손익 Sankey 그림 생성")
    parser.add_argument("statement")
    parser.add_argument("--name", required=True)
    parser.add_argument("--source", required=True, help="그림 아래에 적을 출처")
    parser.add_argument("--out", required=True)
    parser.add_argument("--products", help="제품·부문별 매출 CSV")
    args = parser.parse_args()

    query, rows = load_statement(args.statement)
    statement = extract(rows)
    products = load_products(args.products, statement["revenue"]) if args.products else []
    nodes, links = build_graph(statement, products)
    basis = {"CFS": "연결", "OFS": "별도"}[query["fs_div"]]
    period = f"{query['bsns_year']}년 {REPORT_NAMES[query['reprt_code']]}"
    note = f"{describe_items(statement['items'])}\n출처: {args.source}"
    render(nodes, links, statement["revenue"], f"{args.name} {period} 손익 흐름 ({basis})",
           note, args.out)
    print(f"저장: {args.out}")


if __name__ == "__main__":
    main()
