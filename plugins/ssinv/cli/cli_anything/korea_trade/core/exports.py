"""File outputs and source-backed summaries."""

import csv
import io
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from cli_anything.korea_trade.core.common import TradeError


def summary(data: dict) -> str:
    if data.get("kind") != "provisional":
        raise TradeError("요약 문구는 잠정치 JSON을 입력하세요.")
    total = data.get("totals", {})
    required = {"export_usd", "import_usd", "balance_usd", "export_yoy_pct", "import_yoy_pct"}
    if not required <= total.keys() or "month" not in data or "day_end" not in data:
        raise TradeError("잠정치 JSON의 총괄·기간 필드가 누락됐습니다.")
    lines = [f"관세청 {data['month']} 1~{data['day_end']}일 수출입 잠정치",
             f"수출 {total['export_usd'] / 1e8:,.2f}억 달러 "
             f"(YoY {total['export_yoy_pct']:+.1f}%)",
             f"수입 {total['import_usd'] / 1e8:,.2f}억 달러 "
             f"(YoY {total['import_yoy_pct']:+.1f}%)",
             f"무역수지 {total['balance_usd'] / 1e8:+,.2f}억 달러"]
    lines.extend(f"· {row['export_name']}: {row['export_usd'] / 1e8:,.2f}억 달러, "
                 f"YoY {row['export_yoy_pct']:+.1f}%"
                 for row in data["rows"] if row["metric"] == "item")
    lines.append("잠정치는 정정될 수 있으며, 조업일수 차이가 반영된 증가율이 아닙니다.")
    lines.extend(f"출처: {source['url']}" for source in data.get("sources", []))
    return "\n".join(lines)


def workbook(data: dict) -> bytes:
    book = Workbook()
    book.remove(book.worksheets[0])
    sheets = {"data": data.get("rows", [])}
    if "totals" in data:
        sheets["totals"] = [data["totals"]]
    sheets["metadata"] = [{"key": key, "value": value}
                          for key, value in data.items() if key not in ("rows", "totals")]
    for name, rows in sheets.items():
        fill_sheet(book.create_sheet(name), rows)
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def fill_sheet(sheet, rows: list[dict]) -> None:
    headers = list(dict.fromkeys(key for row in rows for key in row))
    sheet.append(headers)
    for row in rows:
        values = [row.get(key) for key in headers]
        sheet.append([json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                      for v in values])
    for row in sheet:
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"  # Source strings must never become spreadsheet formulas.
    for cell in sheet[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = PatternFill("solid", fgColor="17365D")
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        sheet.column_dimensions[column[0].column_letter].width = 24


def export(data: dict, path: Path, *, overwrite: bool = False) -> None:
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        payload = workbook(data)
    elif suffix == ".csv":
        rows = data.get("rows", [])
        if not rows:
            raise TradeError("CSV로 내보낼 행이 없습니다.")
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
        payload = ("\ufeff" + stream.getvalue()).encode("utf-8")
    elif suffix == ".txt":
        payload = summary(data).encode("utf-8")
    else:
        raise TradeError("출력 확장자는 .xlsx, .csv, .txt 중 하나를 사용하세요.")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("wb" if overwrite else "xb") as output:
            output.write(payload)
    except FileExistsError:
        message = f"이미 존재하는 파일: {path}. 새 경로 또는 --overwrite를 사용하세요."
        raise TradeError(message) from None
