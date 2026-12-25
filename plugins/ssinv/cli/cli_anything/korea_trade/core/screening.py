"""Transparent screener for the collected, uniform-grain monthly universe."""

import math
from collections import defaultdict

from cli_anything.korea_trade.core.common import TradeError, hs_code, month, months, shift


def growth(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None or previous <= 0:
        return None
    return round((current / previous - 1) * 100, 6)


def window(series: dict[str, float], end: str, length: int) -> float | None:
    required = [shift(end, -offset) for offset in range(length)]
    if any(period not in series for period in required):
        return None
    return sum(series[period] for period in required)


def metrics(series: dict[str, float], asof: str) -> dict:
    recent = window(series, asof, 3)
    base = window(series, shift(asof, -12), 3)
    previous = window(series, shift(asof, -3), 3)
    previous_base = window(series, shift(asof, -15), 3)
    yoy3 = growth(recent, base)
    previous_yoy3 = growth(previous, previous_base)
    ytd = len(months(asof[:4] + "01", asof))
    streak = 0
    for offset in range(12):
        period = shift(asof, -offset)
        rate = growth(series.get(period), series.get(shift(period, -12)))
        if rate is None or rate <= 0:
            break
        streak += 1
    average = recent / 3 if recent is not None else None
    league = None if average is None else (
        "large" if average >= 100_000_000 else "medium" if average >= 10_000_000 else "small"
    )
    return {"export_usd": series.get(asof), "recent_3m_usd": recent,
            "yoy_3m_pct": yoy3,
            "ytd_yoy_pct": growth(window(series, asof, ytd),
                                  window(series, shift(asof, -12), ytd)),
            "acceleration_pp": round(yoy3 - previous_yoy3, 6)
            if yoy3 is not None and previous_yoy3 is not None else None,
            "growth_streak_observed_max12": streak, "league": league}


def series_from(data: dict, asof: str) -> tuple[dict, dict]:
    if data.get("kind") != "monthly" or not data.get("rows"):
        raise TradeError("스크리너는 행이 있는 월간 JSON을 입력하세요.")
    series: dict = defaultdict(dict)
    names, lengths, countries = {}, set(), set()
    for row in data["rows"]:
        code = hs_code(row.get("hs", ""))
        period = month(row.get("month", ""))
        if period > asof:
            continue
        value = row.get("export_usd")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TradeError("월간 수출액 누락 또는 숫자 오류.")
        if not math.isfinite(value) or value < 0 or period in series[code]:
            raise TradeError("월간 수출액 범위 오류 또는 동일 HS·월 중복.")
        series[code][period] = value
        names[code] = row.get("name", "")
        lengths.add(len(code))
        countries.add(row.get("country"))
    if len(lengths) > 1 or len(countries) > 1:
        raise TradeError("동일 HS 자릿수·동일 국가 범위의 자료만 비교할 수 있습니다.")
    return series, names


def run(data: dict, *, asof: str, top: int = 20) -> dict:
    month(asof)
    series, names = series_from(data, asof)
    eligible, excluded = [], []
    for code, values in series.items():
        row = {"hs": code, "name": names[code], **metrics(values, asof)}
        if row["yoy_3m_pct"] is None:
            excluded.append({"hs": code, "reason": "3개월 비교자료 누락 또는 전년 기준액 0"})
        else:
            eligible.append(row)
    ranks: dict[str, int] = defaultdict(int)
    rows = []
    for row in sorted(eligible, key=lambda r: (-r["yoy_3m_pct"], r["hs"])):
        ranks[row["league"]] += 1
        if ranks[row["league"]] <= top:
            rows.append({"rank_in_league": ranks[row["league"]], **row})
    return {"schema_version": 1, "kind": "screen", "asof": asof, "currency": "USD",
            "country": data.get("country"), "universe_hs_count": len(series),
            "eligible_hs_count": len(eligible), "rows": rows, "excluded": excluded,
            "method": "규모별 최근 3개월 수출합계 YoY 내림차순. 가중 점수 없음.",
            "leagues": "3개월 월평균 USD: large>=1억, medium>=1천만, small<1천만",
            "scope": "입력한 수집 범위 내 순위. 전국 전체품목 순위/원본 프로그램 점수와 다름.",
            "vintage_note": "asof 이후 월 제외. 과거 데이터 버전을 복원한 백테스트는 아님.",
            "sources": data.get("sources", [])}
