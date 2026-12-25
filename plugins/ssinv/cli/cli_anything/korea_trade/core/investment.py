"""Read-only investment APIs, using a snapshot of the providers' official guides."""

import io
import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from importlib.resources import files
from pathlib import Path
from urllib.parse import quote, unquote
from zipfile import BadZipFile, ZipFile

from cli_anything.korea_trade.core.common import TradeError, archive, get

RESERVED = {"servicekey", "crtfc_key", "pageno", "numofrows", "resulttype", "type",
            "page_no", "page_count"}
DEFAULT_KEYS = Path.home() / ".config/korea-trade"


def services() -> list[dict]:
    resource = files("cli_anything.korea_trade").joinpath("resources/invest-services.json")
    return json.loads(resource.read_text(encoding="utf-8"))["services"]


def describe(name: str) -> dict:
    for service in services():
        if service["id"] == name:
            return service
    raise TradeError("알 수 없는 서비스. invest list로 정확한 서비스 ID를 확인하세요.")


def credentials(provider: str, path: Path | None) -> tuple[str, str]:
    env_name = "DART_API_KEY" if provider == "dart" else "DATA_GO_KR_KEY"
    default = DEFAULT_KEYS / ("dart.key" if provider == "dart" else "api.key")
    if path is None and os.getenv(env_name, "").strip():
        return os.environ[env_name].strip(), env_name
    target = path.expanduser() if path else default
    try:
        key = target.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        raise TradeError(f"키 파일 읽기 실패. --key-file 또는 {env_name}를 확인하세요.") from None
    if not key:
        raise TradeError(f"빈 키 파일. --key-file 또는 {env_name}를 확인하세요.")
    return key, str(target)


def parameters(service: dict, values: tuple[str, ...]) -> dict[str, str]:
    allowed = {p["name"]: p for p in service["parameters"]}
    result = {}
    for value in values:
        name, separator, text = value.partition("=")
        if name.lower() in RESERVED:
            raise TradeError("인증·페이지·응답형식은 --param으로 지정할 수 없습니다.")
        if not separator or name not in allowed or not text.strip():
            raise TradeError("인자 형식/이름 오류. invest describe로 확인한 이름=값을 쓰세요.")
        if name in result:
            raise TradeError(f"중복 인자: {name}. 한 번만 지정하세요.")
        validate_value(name, text)
        result[name] = text
    required = {p["name"] for p in allowed.values()
                if p.get("required") and p["name"].lower() not in RESERVED}
    # The factory guide marks the ID required; live API also accepts these search filters.
    alternatives = {"cmpnyNm", "rprsntvNm", "mainProductCn", "adresCode", "adres"}
    if service["group"] == "15087611" and alternatives.intersection(result):
        required.discard("fctryManageNo")
    missing = required - result.keys()
    if missing:
        message = "필수 인자 누락: " + ", ".join(sorted(missing))
        raise TradeError(message + ". --param으로 지정하세요.")
    return result


def validate_value(name: str, value: str) -> None:
    lengths = {"crno": 13, "corp_code": 8, "rcept_no": 14, "bizYear": 4, "bsns_year": 4}
    if name in lengths:
        parts = value.split(",") if name == "corp_code" else [value]
        if not all(re.fullmatch(r"[0-9]{" + str(lengths[name]) + "}", p) for p in parts):
            raise TradeError(f"{name}: {lengths[name]}자리 숫자로 입력하세요. 앞의 0을 유지하세요.")
    dates = {"basDt", "beginBasDt", "endBasDt", "bgn_de", "end_de"}
    if name in dates:
        try:
            if not re.fullmatch(r"[0-9]{8}", value):
                raise ValueError
            datetime.strptime(value, "%Y%m%d")
        except ValueError:
            raise TradeError(f"{name}: 유효한 YYYYMMDD 날짜를 입력하세요.") from None
    choices = {"reprt_code": {"11011", "11012", "11013", "11014"}, "fs_div": {"CFS", "OFS"}}
    if name in choices and value not in choices[name]:
        raise TradeError(f"{name}: " + ", ".join(sorted(choices[name])) + " 중 하나를 쓰세요.")


def checked_integer(value, label: str) -> int:
    if not re.fullmatch(r"[0-9]+", str(value)):
        raise TradeError(f"API {label} 형식 오류. 응답 명세를 확인하세요.")
    return int(value)


def portal_page(raw: bytes) -> dict:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise TradeError("API XML 형식 오류. 서비스 상태를 확인하세요.") from None
    code = root.findtext(".//resultCode") or root.findtext(".//returnReasonCode")
    if code not in ("00", "0"):
        raise TradeError(f"공공데이터 API code={safe_code(code)}. "
                         "활용승인·키·조회 인자를 확인하세요.")
    body = root.find(".//body")
    if body is None:
        raise TradeError("API body 누락. 부분 결과를 사용하지 않습니다.")
    rows = [{x.tag: x.text or "" for x in item} for item in body.findall("./items/item")]
    total = checked_integer(body.findtext("totalCount"), "totalCount")
    if not rows and total:
        raise TradeError("API 행 누락/totalCount 양수. 조회 페이지와 응답을 확인하세요.")
    return {"rows": rows, "total": total, "page": body.findtext("pageNo"),
            "size": body.findtext("numOfRows"), "status": code}


def safe_code(value) -> str:
    # Never echo arbitrary provider text: an error may contain the authenticated request URL.
    return str(value) if re.fullmatch(r"[0-9]{1,3}", str(value)) else "unknown"


def dart_page(raw: bytes) -> dict:
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError):
        raise TradeError("OpenDART JSON 형식 오류. 서비스 상태를 확인하세요.") from None
    if not isinstance(data, dict):
        raise TradeError("OpenDART 응답 객체가 없습니다.")
    code = data.get("status")
    if code == "013":
        return {"rows": [], "total": 0, "page": None, "size": None, "status": code}
    if code != "000":
        raise TradeError(f"OpenDART code={safe_code(code)}. "
                         "인증키·호출한도·조회 인자를 확인하세요.")
    rows = data.get("list", data.get("group"))
    if rows is None:
        rows = [{k: v for k, v in data.items() if k not in {"status", "message"}}]
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise TradeError("OpenDART 행 형식 오류. 부분 결과를 사용하지 않습니다.")
    total = checked_integer(data.get("total_count", len(rows)), "total_count")
    return {"rows": rows, "total": total, "page": data.get("page_no"),
            "size": data.get("page_count"), "status": code}


def request_query(service: dict, params: dict, key: str, *, page: int, size: int) -> dict:
    if service["provider"] == "dart":
        query = {"crtfc_key": key, **params}
        if service["id"] == "dart-list":
            query.update(page_no=str(page), page_count=str(size))
        return query
    names = {p["name"] for p in service["parameters"]}
    auth = next(n for n in names if n.lower() == "servicekey")
    query = {auth: unquote(key), "pageNo": str(page), "numOfRows": str(size), **params}
    query["type" if service["group"] == "15087611" else "resultType"] = "xml"
    return query


def ensure_no_secret(raw: bytes, key: str) -> None:
    forms = {key, unquote(key), quote(key, safe="")}
    if any(len(v) >= 8 and v.encode() in raw for v in forms):
        raise TradeError("응답에 인증키가 포함되어 저장을 중단했습니다. 제공기관에 문의하세요.")


def verify_page(page: dict, number: int, size: int, previous_total: int | None) -> int:
    if previous_total is not None and page["total"] != previous_total:
        raise TradeError("수집 중 totalCount가 변경됐습니다. 좁은 기간으로 다시 수집하세요.")
    if page["page"] is not None and checked_integer(page["page"], "pageNo") != number:
        raise TradeError("API 페이지번호 불일치. 부분 결과를 사용하지 않습니다.")
    effective = checked_integer(page["size"] or size, "numOfRows")
    if effective < 1:
        raise TradeError("API 페이지 크기가 0입니다. 부분 결과를 사용하지 않습니다.")
    expected = min(effective, max(0, page["total"] - (number - 1) * effective))
    if len(page["rows"]) != expected:
        raise TradeError("API 행 수가 페이지 명세와 다릅니다. 부분 결과를 사용하지 않습니다.")
    return effective


def fetch_pages(service: dict, params: dict, options: dict, key: str) -> dict:
    rows, sources, statuses = [], [], []
    total = None
    seen = set()
    paged = service["provider"] != "dart" or service["id"] == "dart-list"
    limit = options["max_pages"] if options["all_pages"] else 1
    for number in range(1, limit + 1):
        query = request_query(service, params, key, page=number, size=options["page_size"])
        raw = get(service["url"], query)
        ensure_no_secret(raw, key)
        page = dart_page(raw) if service["provider"] == "dart" else portal_page(raw)
        size = (verify_page(page, number, options["page_size"], total)
                if paged else len(page["rows"]))
        signature = json.dumps(page["rows"], sort_keys=True, ensure_ascii=False)
        if signature in seen:
            raise TradeError("API가 이전 페이지를 반복 반환했습니다. 수집을 중단합니다.")
        seen.add(signature)
        total = page["total"]
        rows.extend(page["rows"])
        statuses.append(page["status"])
        sources.append(archive(raw, root=options["root"], url=service["url"], query=query))
        if not paged or number * size >= total:
            break
    complete = len(rows) == total
    if options["all_pages"] and not complete:
        raise TradeError("--max-pages 한도에 도달했습니다. 필터로 범위를 좁히거나 한도를 늘리세요.")
    return {"rows": rows, "sources": sources, "total_count": total, "returned": len(rows),
            "complete": complete, "statuses": statuses}


def binary_result(raw: bytes, *, match: str | None) -> list[dict]:
    try:
        with ZipFile(io.BytesIO(raw)) as bundle:
            if sum(x.file_size for x in bundle.infolist()) > 256 * 1024 * 1024:
                raise TradeError("ZIP 해제 크기가 256MiB를 초과합니다. 원문을 별도로 확인하세요.")
            if bundle.testzip() is not None:
                raise TradeError("ZIP 무결성 오류. 다운로드를 중단합니다.")
            if match:
                return matching_corps(bundle, match)
            return [{"file": f.filename, "bytes": f.file_size} for f in bundle.infolist()]
    except (BadZipFile, RuntimeError, ET.ParseError):
        raise TradeError("OpenDART ZIP 형식/무결성 오류. 다운로드를 중단합니다.") from None


def matching_corps(bundle: ZipFile, match: str) -> list[dict]:
    names = [n for n in bundle.namelist() if n.upper() == "CORPCODE.XML"]
    if len(names) != 1:
        raise TradeError("OpenDART 고유번호 XML이 없습니다. 명세를 확인하세요.")
    rows = []
    with bundle.open(names[0]) as source:
        for _, node in ET.iterparse(source, events=("end",)):
            if node.tag != "list":
                continue
            row = {x.tag: x.text or "" for x in node}
            if match.casefold() in row.get("corp_name", "").casefold() or (
                match == row.get("stock_code") or match == row.get("corp_code")
            ):
                rows.append(row)
            node.clear()
    return rows


def fetch_binary(service: dict, params: dict, options: dict, key: str) -> dict:
    query = request_query(service, params, key, page=1, size=1)
    raw = get(service["url"], query)
    ensure_no_secret(raw, key)
    if not raw.startswith(b"PK"):
        try:
            code = ET.fromstring(raw).findtext(".//status")
        except ET.ParseError:
            code = None
        raise TradeError(f"OpenDART 파일 code={safe_code(code)}. "
                         "접수번호·키·파일 존재를 확인하세요.")
    rows = binary_result(raw, match=options.get("match"))
    receipt = archive(raw, root=options["root"], url=service["url"], query=query)
    download = options.get("download")
    if download:
        download.parent.mkdir(parents=True, exist_ok=True)
        try:
            with download.open("wb" if options.get("overwrite") else "xb") as output:
                output.write(raw)
        except FileExistsError:
            raise TradeError("다운로드 파일 존재. 새 경로 또는 --overwrite를 쓰세요.") from None
    return {"rows": rows, "sources": [receipt], "returned": len(rows), "complete": True,
            "row_kind": "corp_matches" if options.get("match") else "zip_members",
            "download": str(download.resolve()) if download else None, "statuses": ["ZIP_OK"]}


def fetch(name: str, values: tuple[str, ...], options: dict) -> dict:
    service = describe(name)
    params = parameters(service, values)
    if options.get("match") is not None and name != "dart-corpCode":
        raise TradeError("--match는 dart-corpCode 고유번호 검색에만 사용하세요.")
    if options.get("match") is not None and not options["match"].strip():
        raise TradeError("--match에 회사명·종목코드·고유번호를 입력하세요.")
    if options.get("download") and not service["binary"]:
        raise TradeError("--download는 ZIP 파일 API에만 사용하세요. JSON은 --output을 쓰세요.")
    size = options["page_size"]
    if service["provider"] == "dart" and size > 100:
        raise TradeError("OpenDART 페이지 크기는 100 이하로 지정하세요.")
    key, _ = credentials(service["provider"], options.get("key_file"))
    data = (fetch_binary(service, params, options, key) if service["binary"]
            else fetch_pages(service, params, options, key))
    return {"schema_version": 1, "kind": "investment", "service": name,
            "documentation": service["documentation"], "query": params,
            "match": options.get("match"), **data,
            "scope": "원문 필드·문자열 보존. 현재 응답이며 과거 시점 공시 가용성은 별도 검증 필요."}
