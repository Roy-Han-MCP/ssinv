"""Local official HS workbook catalog, preserving codes and source provenance."""

import io
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from cli_anything.korea_trade.core.common import TradeError, archive, read_json, write_json

REQUIRED = {"HS부호", "적용시작일자", "적용종료일자", "한글품목명", "영문품목명"}
FIELDS = {
    "HS부호": "hs", "한글품목명": "name", "영문품목명": "english_name",
    "HS부호내용": "description", "성질통합분류코드명": "classification_name",
    "수량단위코드": "quantity_unit", "중량단위코드": "weight_unit",
}


def code_text(value) -> str:
    if not isinstance(value, str):
        raise TradeError("HS부호는 선행 0을 보존한 텍스트 셀이어야 합니다.")
    text = value.strip()
    if not re.fullmatch(r"[0-9]{2,10}", text) or len(text) in (3, 5):
        raise TradeError(f"HS부호 {text!r}: 원문 분류 코드를 확인하세요.")
    return text


def date_text(value) -> str:
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    text = str(value or "").strip()
    if re.fullmatch(r"[0-9]{8}", text):
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise TradeError(f"적용일자 {text!r}: 유효한 YYYY-MM-DD 날짜가 필요합니다.") from None


def record(fields: dict, row_number: int) -> dict:
    row: dict = {target: str(fields.get(source) or "").strip()
                 for source, target in FIELDS.items()}
    row["hs"] = code_text(fields["HS부호"])
    row["code_digits"] = len(row["hs"])
    row["monthly_api_supported"] = row["code_digits"] in (2, 4, 6, 10)
    row["valid_from"] = date_text(fields["적용시작일자"])
    row["valid_to"] = date_text(fields["적용종료일자"])
    if not row["name"] or row["valid_from"] > row["valid_to"]:
        raise TradeError(f"HS부호 {row['hs']}: 품명 또는 적용기간 오류(원문 {row_number}행).")
    mapped = set(FIELDS) | {"적용시작일자", "적용종료일자"}
    row["details"] = {key: value for key, value in fields.items()
                      if key not in mapped and value is not None}
    row["source_row"] = row_number
    return row


def sheet_records(sheet) -> list[dict]:
    values = sheet.iter_rows(values_only=True)
    headers = next(values)
    named = [value for value in headers if value is not None]
    if len(named) != len(set(named)):
        raise TradeError("HS부호 원문에 중복된 열 이름이 있습니다.")
    rows, seen = [], set()
    for number, values_row in enumerate(values, 2):
        if all(value is None for value in values_row):
            continue
        fields = {key: value for key, value in zip(headers, values_row) if key is not None}
        row = record(fields, number)
        if row["hs"] in seen:
            raise TradeError(f"중복 HS부호 {row['hs']}: 원문 {number}행을 확인하세요.")
        seen.add(row["hs"])
        rows.append(row)
    if not rows:
        raise TradeError("HS부호 원문에 코드 행이 없습니다.")
    return sorted(rows, key=lambda row: row["hs"])


def parse_workbook(raw: bytes) -> tuple[list[dict], str]:
    try:
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except (BadZipFile, InvalidFileException, ValueError, KeyError):
        raise TradeError("HS부호 XLSX를 읽을 수 없습니다. 다운로드 파일을 확인하세요.") from None
    try:
        sheets = [sheet for sheet in book
                  if REQUIRED <= set(next(sheet.iter_rows(values_only=True), ()))]
        if len(sheets) != 1:
            raise TradeError("HS부호·한글품목명·적용일자 열을 가진 시트가 하나 필요합니다.")
        return sheet_records(sheets[0]), sheets[0].title
    finally:
        book.close()


def import_file(path: Path, *, root: Path, overwrite: bool = False) -> dict:
    target = root / "hs-catalog.json"
    if target.exists() and not overwrite:
        raise TradeError("HS부호가 이미 등록됐습니다. 교체하려면 hs import --overwrite를 쓰세요.")
    raw = path.read_bytes()
    rows, sheet = parse_workbook(raw)
    source = archive(raw, root=root, url=path.resolve().as_uri())
    data = {"schema_version": 1, "kind": "hs_catalog", "sheet": sheet, "rows": rows,
            "sources": [source], "valid_from_min": min(row["valid_from"] for row in rows),
            "valid_to_max": max(row["valid_to"] for row in rows)}
    write_json(target, data, overwrite=overwrite)
    return status(root)


def load(root: Path) -> dict:
    path = root / "hs-catalog.json"
    if not path.is_file():
        raise TradeError("HS부호가 없습니다. 먼저 hs import /path/to/HS부호.xlsx를 실행하세요.")
    data = read_json(path)
    if data.get("kind") != "hs_catalog":
        raise TradeError(f"HS부호 카탈로그 형식 오류: {path}")
    return data


def status(root: Path) -> dict:
    data = load(root)
    return {"catalog_path": str((root / "hs-catalog.json").resolve()),
            "row_count": len(data["rows"]),
            "hs10_count": sum(row["code_digits"] == 10 for row in data["rows"]),
            "valid_from_min": data["valid_from_min"],
            "valid_to_max": data["valid_to_max"], "sources": data["sources"]}


def search(root: Path, **options) -> dict:
    query = options.get("query", "")
    prefix, asof = options.get("prefix"), options.get("asof")
    limit, leaf_only = options.get("limit", 20), options.get("leaf_only", False)
    tokens = unicodedata.normalize("NFKC", query).casefold().split()
    if not tokens and not prefix:
        raise TradeError("검색어 또는 --prefix HS접두어를 입력하세요.")
    if prefix and not re.fullmatch(r"[0-9]{1,10}", prefix):
        raise TradeError("--prefix에는 HS부호 앞자리 숫자 1~10개를 입력하세요.")
    if asof:
        asof = date_text(asof)
    data = load(root)
    candidates = [row for row in data["rows"] if not leaf_only or row["code_digits"] == 10]
    rows = [row for row in candidates if matches(row, tokens, prefix, asof)]
    columns = ["hs", "name", "english_name", "classification_name", "valid_from", "valid_to",
               "code_digits", "monthly_api_supported"]
    return {"schema_version": 1, "kind": "hs_search", "query": query, "prefix": prefix,
            "asof": asof, "leaf_only": leaf_only,
            "total_matches": len(rows), "returned": min(len(rows), limit),
            "truncated": len(rows) > limit,
            "rows": [{key: row[key] for key in columns} for row in rows[:limit]],
            "sources": data["sources"]}


def matches(row: dict, tokens: list[str], prefix: str | None, asof: str | None) -> bool:
    if prefix and not row["hs"].startswith(prefix):
        return False
    if asof and not row["valid_from"] <= asof <= row["valid_to"]:
        return False
    text = " ".join(str(row.get(key, "")) for key in
                    ["name", "english_name", "description", "classification_name"])
    text = unicodedata.normalize("NFKC", text).casefold()
    return all(row["hs"].startswith(token) if token.isascii() and token.isdigit()
               else token in text for token in tokens)


def show(root: Path, code: str) -> dict:
    code = code_text(code)
    data = load(root)
    rows = [row for row in data["rows"] if row["hs"] == code]
    if not rows:
        raise TradeError(f"HS부호 {code}를 등록된 원문에서 찾지 못했습니다.")
    return {"schema_version": 1, "kind": "hs_detail", "rows": rows, "sources": data["sources"]}
