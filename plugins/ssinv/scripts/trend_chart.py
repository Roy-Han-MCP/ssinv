# /// script
# requires-python = ">=3.12"
# dependencies = ["matplotlib>=3.9,<4"]
# ///
"""회사 제품명의 구글 트렌드 관심도(DataForSEO API 응답 JSON)를 선 그래프 PNG로 만든다.

사용: uv run trend_chart.py <응답.json> --title 제목 --out 그림.png
"""
import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402  (backend를 먼저 정해야 한다)

from chart_font import use_korean_font  # noqa: E402

use_korean_font()
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]
INK_SUB = "#666666"
KST = timezone(timedelta(hours=9))


def load(path):
    """API 작업 결과를 읽는다. 실패한 응답이나 구글 트렌드가 아닌 응답이면 멈춘다."""
    with open(path, encoding="utf-8") as f:
        task = json.load(f)["tasks"][0]
    if task["status_code"] != 20000:
        sys.exit(f"API 실패: {task['status_code']} {task['status_message']}")
    if task["data"]["se"] != "google_trends":
        sys.exit("구글 트렌드 응답이 아님. 다른 지표를 구글 트렌드로 표시할 수 없습니다.")
    return task["result"][0]


def read_series(result):
    """끝나지 않은 구간(missing_data)은 뺀다.

    값이 null은 검색량이 적어 구글이 값을 주지 않은 것.
    """
    data = result["items"][0]["data"] or []  # 검색량이 전혀 없으면 data가 null로 온다
    points = [p for p in data if not p["missing_data"]]
    dates = [datetime.strptime(p["date_from"], "%Y-%m-%d") for p in points]
    return dates, [[p["values"][i] for p in points] for i in range(len(result["keywords"]))]


def enough_data(name, values, grouped):
    """값이 없거나 1 미만인 구간이 절반을 넘으면 그래프에 쓰지 않는다."""
    empty = sum(not v for v in values) / len(values) if values else 1
    if empty > 0.5:
        note = "단독으로 다시 조회해 판정" if grouped else "그래프와 추세 해석 금지"
        print(f"{name}: 데이터 부족 (값 없는 구간 {empty:.0%}) → {note}")
        return False
    print(f"{name}: 마지막 {values[-1]}, 값 없는 구간 {empty:.0%}")
    return True


def source_line(result):
    query = parse_qs(urlparse(result["check_url"]).query)
    asked = datetime.strptime(result["datetime"], "%Y-%m-%d %H:%M:%S %z").astimezone(KST)
    return (f"출처: Google 트렌드 (DataForSEO API 경유), {asked:%Y-%m-%d} 조회, "
            f"지역 {query.get('geo', ['전 세계'])[0]}, 기간 {query['date'][0].replace(' ', ' ~ ')}")


def label_positions(values, spacing=6):
    """끝 라벨이 겹치지 않게 아래에서부터 밀어 올린다."""
    placed = {}
    floor = -spacing
    for index in sorted(range(len(values)), key=lambda i: values[i]):
        floor = max(values[index], floor + spacing)
        placed[index] = floor
    return placed


def draw(dates, series, title, source, out):
    fig, ax = plt.subplots(figsize=(13.333, 7.5), dpi=150)
    fig.subplots_adjust(left=0.06, right=0.82, top=0.84, bottom=0.14)
    positions = label_positions([values[-1] or 0 for _, values in series])
    for index, (name, values) in enumerate(series):
        ax.plot(dates, [float("nan") if v is None else v for v in values],
                color=COLORS[index], lw=2)
        ax.annotate(f"● {name}", (1.01, positions[index]), xycoords=("axes fraction", "data"),
                    va="center", fontsize=12, color=COLORS[index])
    ax.set_ylim(0, 105)
    ax.grid(axis="y", color="#e6e6e6", lw=0.8)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(colors=INK_SUB, labelsize=11, length=0)
    fig.text(0.06, 0.92, title, fontsize=22, color="#191919")
    fig.text(0.06, 0.875, "상대 관심도 (함께 조회한 검색어의 최고점 = 100). 실제 검색 횟수가 아님",
             fontsize=12, color=INK_SUB)
    fig.text(0.06, 0.04, source, fontsize=10.5, color=INK_SUB)
    fig.savefig(out, facecolor="white")
    print(f"저장: {out}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="회사 제품명 구글 트렌드 그래프")
    parser.add_argument("json")
    parser.add_argument("--title", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    result = load(args.json)
    dates, columns = read_series(result)
    names = result["keywords"]
    usable = [(name, values) for name, values in zip(names, columns)
              if enough_data(name, values, len(names) > 1)]
    if not usable:
        sys.exit("그래프를 만들지 않음: 데이터가 충분한 제품이 없음.")
    draw(dates, usable, args.title, source_line(result), args.out)


if __name__ == "__main__":
    main()
