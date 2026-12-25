"""Official monthly OpenAPI adapter, preserving actual response grain."""

import re
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from urllib.parse import unquote

from cli_anything.korea_trade.core.common import (
    TradeError,
    api_key,
    archive,
    get,
    hs_code,
    months,
)

ITEM = "https://apis.data.go.kr/1220000/Itemtrade/getItemtradeList"
COUNTRY = "https://apis.data.go.kr/1220000/nitemtrade/getNitemtradeList"
REGION = "https://apis.data.go.kr/1220000/sigunguperprlstperacrs/getSigunguPerPrlstPerAcrs"


def parse_xml(raw: bytes) -> list[dict[str, str]]:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise TradeError("API XML 응답 오류. 서비스 상태를 확인하세요.") from None
    code = root.findtext(".//resultCode") or root.findtext(".//returnReasonCode")
    if code not in ("00", "0"):
        raise TradeError(f"API 오류 code={code or '없음'}. 활용승인·키·호출량을 확인하세요.")
    items = root.find(".//items")
    if items is None:
        raise TradeError("API 응답에 items가 없습니다. 응답 명세를 확인하세요.")
    rows = [{node.tag: (node.text or "").strip() for node in item} for item in items]
    count = root.findtext(".//totalCount")
    if count and (not count.isdigit() or int(count) != len(rows)):
        raise TradeError("API 응답 건수가 totalCount와 다릅니다. 부분 결과를 사용하지 않습니다.")
    return rows


def numeric(row: dict, key: str) -> int | float:
    text = row.get(key, "").replace(",", "")
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise TradeError(f"API 필드 {key} 누락/숫자 오류. 원문을 확인하세요.") from None
    if not value.is_finite() or (key != "balPayments" and value < 0):
        raise TradeError(f"API 필드 {key} 범위 오류.")
    return int(value) if value == value.to_integral_value() else float(value)


def normalize(row: dict, *, country: str | None) -> dict | None:
    period = row.get("year", "")
    if period in ("총계", "합계"):
        return None
    if not re.fullmatch(r"\d{4}\.\d{2}", period):
        raise TradeError(f"API 기간 형식 변경: {period!r}.")
    code = hs_code(row.get("hsCd") or row.get("hsCode", ""))
    actual_country = row.get("statCd", "") if country else "WORLD"
    if country and actual_country != country:
        raise TradeError("API 국가코드가 요청과 다릅니다. 집계 범위를 확인하세요.")
    return {
        "month": period.replace(".", ""), "hs": code, "name": row.get("statKor", ""),
        "country": actual_country, "export_usd": numeric(row, "expDlr"),
        "import_usd": numeric(row, "impDlr"), "export_kg": numeric(row, "expWgt"),
        "import_kg": numeric(row, "impWgt"),
    }


def monthly_rows(raw: bytes, *, country: str | None) -> list[dict]:
    return [result for row in parse_xml(raw)
            if (result := normalize(row, country=country)) is not None]


def fetch(*, codes: tuple[str, ...], start: str, end: str, options: dict) -> dict:
    periods = months(start, end)
    for code in codes:
        hs_code(code)
    country = options.get("country")
    if country and not re.fullmatch(r"[A-Z]{2}", country):
        raise TradeError("국가코드는 US·CN처럼 영문 대문자 2자리로 입력하세요.")
    key = unquote(api_key(options.get("key_file")))
    url = COUNTRY if country else ITEM
    rows, sources = [], []
    seen: set[tuple[str, str, str]] = set()
    for code in dict.fromkeys(codes):
        for index in range(0, len(periods), 12):
            chunk = periods[index:index + 12]
            query = {"serviceKey": key, "strtYymm": chunk[0], "endYymm": chunk[-1],
                     "hsSgn": code}
            if country:
                query["cntyCd"] = country
            raw = get(url, query)
            receipt = archive(raw, root=options["root"], url=url, query=query)
            parsed = monthly_rows(raw, country=country)
            check_scope(parsed, chunk, code, seen)
            rows.extend(parsed)
            sources.append(receipt)
    return {"schema_version": 1, "kind": "monthly", "currency": "USD", "weight_unit": "kg",
            "status": "published_monthly_revisable", "requested_hs": list(codes),
            "start": start, "end": end, "country": country or "WORLD",
            "rows": sorted(rows, key=lambda r: (r["hs"], r["month"])), "sources": sources,
            "scope": "수집한 HS 응답 행에 한정. 누락 월은 0으로 채우지 않음."}


def check_scope(rows: list[dict], periods: list[str], code: str, seen: set) -> None:
    for row in rows:
        identity = (row["hs"], row["country"], row["month"])
        if identity in seen:
            raise TradeError("월간 응답이 중복됩니다. HS 상하위 코드를 함께 요청하지 마세요.")
        if row["month"] not in periods or not row["hs"].startswith(code):
            raise TradeError("월간 응답이 요청 범위를 벗어났습니다.")
        seen.add(identity)


def region_fetch(*, code: str, start: str, end: str, options: dict) -> dict:
    hs_code(code)
    if len(code) != 6:
        raise TradeError("시군구 API는 HS 6자리로 입력하세요.")
    periods = months(start, end)
    sido = options["sido"]
    if not re.fullmatch(r"\d{2}", sido):
        raise TradeError("시도코드는 공식 코드표의 2자리 숫자로 입력하세요.")
    key = unquote(api_key(options.get("key_file")))
    rows, sources = [], []
    for index in range(0, len(periods), 12):
        chunk = periods[index:index + 12]
        query = {"serviceKey": key, "strtYymm": chunk[0], "endYymm": chunk[-1],
                 "HsSgn": code, "sidoCd": sido}
        raw = get(REGION, query)
        sources.append(archive(raw, root=options["root"], url=REGION, query=query))
        rows.extend(parse_xml(raw))
    return {"schema_version": 1, "kind": "region", "hs": code, "sido": sido,
            "start": start, "end": end, "currency": "USD", "rows": rows, "sources": sources,
            "scope": "선택한 시도. 수출 제조장소 우편번호 기준이며 개별 기업의 수출이 아님.",
            "note": "2026-07 행정구역 개편 전후에는 공식 시군구 코드 변경 확인 필요."}
