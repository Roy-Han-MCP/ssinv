"""Parse explicit Customs HWPX tables; never infer figures from prose."""

import io
import re
import xml.etree.ElementTree as ET
import zipfile

from cli_anything.korea_trade.core.common import TradeError


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def number(text: str) -> float:
    value = compact(text).strip("()")
    value = value.replace(",", "").replace("△", "-").replace("▲", "-").replace("−", "-")
    try:
        result = float(value)
    except ValueError:
        raise TradeError(f"잠정치 숫자 형식 변경: {text!r}. 원문 표를 확인하세요.") from None
    if not -1e18 < result < 1e18:
        raise TradeError(f"잠정치 숫자 범위 오류: {text!r}.")
    return result


def tables(raw: bytes) -> tuple[list[list[list[str]]], str]:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as package:
            names = sorted(n for n in package.namelist()
                           if re.fullmatch(r"Contents/section\d+\.xml", n))
            if sum(package.getinfo(n).file_size for n in names) > 32 * 1024 * 1024:
                raise TradeError("HWPX 본문이 32MiB를 초과합니다.")
            sections = [ET.fromstring(package.read(n)) for n in names]
    except (zipfile.BadZipFile, ET.ParseError):
        raise TradeError("HWPX 형식 오류. 공식 HWPX 원문을 사용하세요.") from None
    result = []
    text: list[str] = []
    for section in sections:
        text.extend("".join(node.itertext()) for node in section.iter()
                    if node.tag.endswith("}t"))
        for table in section.iter():
            if table.tag.endswith("}tbl"):
                result.append([
                    ["".join("".join(n.itertext()) for n in cell.iter() if n.tag.endswith("}t"))
                     for cell in row if cell.tag.endswith("}tc")]
                    for row in table if row.tag.endswith("}tr")
                ])
    return result, " ".join(text)


def total_rows(table: list[list[str]]) -> dict:
    result: dict[str, int | float] = {}
    columns = [compact(cell) for cell in table[1]]
    expected = ["당월", "연간누계", "전월", "당월", "연간누계"]
    if len(columns) != 5 or not all(v.startswith(e) for v, e in zip(columns, expected)):
        raise TradeError("잠정치 총괄 표 기간 열 순서가 변경됐습니다.")
    fields = {"수출": "export_usd", "수입": "import_usd", "무역수지": "balance_usd"}
    for index, row in enumerate(table):
        label = compact(row[0]) if row else ""
        field = next((v for k, v in fields.items() if label.startswith(k)), None)
        if field is None:
            continue
        if len(row) != 6:
            raise TradeError("잠정치 총괄 표 열 구성이 변경됐습니다. 원문 대사가 필요합니다.")
        result[field] = round(number(row[4]) * 1_000_000)
        if field != "balance_usd":
            rates = table[index + 1]
            if len(rates) != 5:
                raise TradeError("잠정치 증감률 표 열 구성이 변경됐습니다.")
            result[field.replace("_usd", "_yoy_pct")] = number(rates[3])
    return result


def detail_rows(table: list[list[str]], metric: str) -> list[dict]:
    result = []
    for row in table[2:]:
        if len(row) != 6:
            raise TradeError("잠정치 품목·국가 표 열 구성이 변경됐습니다.")
        result.append({
            "metric": metric, "export_name": row[0],
            "export_usd": round(number(row[1]) * 1_000_000),
            "export_yoy_pct": number(row[2]), "import_name": row[3],
            "import_usd": round(number(row[4]) * 1_000_000),
            "import_yoy_pct": number(row[5]),
        })
    return result


def parse(raw: bytes) -> dict:
    parsed, text = tables(raw)
    match = re.search(r"(20\d{2})년\s*(\d+)월\s*1일\s*[~∼～]\s*\d+월\s*(10|20)일", text)
    units = re.findall(r"\(단위[:：]([^)]+)\)", compact(text))
    if not match or not units or any(not u.startswith("백만달러") for u in units):
        raise TradeError("지원하는 관세청 1~10일·1~20일 잠정치/백만 달러 표가 아닙니다.")
    totals, details = {}, []
    for table in parsed:
        if any(row and compact(row[0]).startswith("수출(전년동기") for row in table):
            totals = total_rows(table)
        if len(table) > 2 and table[1][:3] in (
            ["주요품목", "금액", "증감률"], ["주요국가", "금액", "증감률"]
        ):
            metric = "item" if table[1][0] == "주요품목" else "country"
            details.extend(detail_rows(table, metric))
    if len(totals) != 5 or not details:
        raise TradeError("잠정치 필수 표가 누락됐습니다. 원문 구조를 확인하세요.")
    if totals["export_usd"] - totals["import_usd"] != totals["balance_usd"]:
        raise TradeError("잠정치 수출-수입과 무역수지가 일치하지 않습니다.")
    year, m, day = match.groups()
    return {
        "schema_version": 1, "kind": "provisional", "month": f"{year}{int(m):02d}",
        "day_end": int(day), "currency": "USD", "status": "provisional",
        "totals": totals, "rows": details,
    }
