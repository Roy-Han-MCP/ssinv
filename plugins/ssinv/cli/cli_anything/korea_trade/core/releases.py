"""Discover Customs press releases through the official korea.kr republication."""

import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit

from cli_anything.korea_trade.core.common import TradeError, get

BASE = "https://www.korea.kr"
LIST = BASE + "/briefing/pressReleaseList.do"
VIEW = BASE + "/briefing/pressReleaseView.do"


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self.href: str | None = None
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.parts = []

    def handle_data(self, data):
        if self.href:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.links.append((self.href, " ".join(" ".join(self.parts).split())))
            self.href = None


def links(raw: bytes) -> list[tuple[str, str]]:
    parser = Links()
    parser.feed(raw.decode("utf-8"))
    return parser.links


def parse_list(raw: bytes) -> list[dict]:
    result = []
    seen = set()
    for href, text in links(raw):
        if "pressReleaseView.do?" not in href:
            continue
        match = re.search(r"(20\d{2})년\s*(\d+)월\s*1일\s*[~∼～]\s*\d+월\s*(10|20)일", text)
        news = parse_qs(urlsplit(href).query).get("newsId", [""])[0]
        if not match or "관세청" not in text or news in seen:
            continue
        seen.add(news)
        year, m, day = match.groups()
        result.append({
            "news_id": news, "month": f"{year}{int(m):02d}", "day_end": int(day),
            "title": f"{year}년 {int(m)}월 1일 ~ {int(m)}월 {day}일 수출입 현황 [잠정치]",
            "url": VIEW + "?newsId=" + news,
        })
    return result


def discover(*, pages: int = 1, period: int | None = None, period_month: str | None = None):
    query = "수출입 현황" if not period_month else (
        f"{period_month[:4]}년 {int(period_month[4:])}월 1일"
    )
    found = {}
    for page in range(1, pages + 1):
        for row in parse_list(get(LIST, {"srchWord": query, "pageIndex": page})):
            if period is not None and row["day_end"] != period:
                continue
            if period_month is not None and row["month"] != period_month:
                continue
            found[row["news_id"]] = row
    if not found:
        raise TradeError("잠정치 보도자료가 없습니다. 월·구간 또는 --pages를 확인하세요.")
    return sorted(found.values(), key=lambda r: (r["month"], r["day_end"]), reverse=True)


def attachment(raw: bytes) -> str:
    matches = [urljoin(BASE, href) for href, text in links(raw)
               if ".hwpx" in text.lower() and "/common/download.do?" in href]
    if not matches:
        raise TradeError("공식 보도자료에 HWPX 첨부가 없습니다. 원문 형식을 확인하세요.")
    return matches[0]
