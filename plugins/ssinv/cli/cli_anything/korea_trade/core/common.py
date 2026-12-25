"""Boundary validation, public GET requests, and immutable source receipts."""

import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


class TradeError(Exception):
    """An actionable user-facing failure."""


def month(value: str) -> str:
    if not re.fullmatch(r"\d{6}", value):
        raise TradeError(f"월 {value!r}: YYYYMM 형식으로 입력하세요.")
    try:
        datetime.strptime(value, "%Y%m")
    except ValueError:
        raise TradeError(f"유효하지 않은 월 {value!r}.") from None
    return value


def shift(value: str, offset: int) -> str:
    month(value)
    index = int(value[:4]) * 12 + int(value[4:]) - 1 + offset
    year, m = divmod(index, 12)
    return f"{year:04d}{m + 1:02d}"


def months(start: str, end: str) -> list[str]:
    month(start)
    month(end)
    if start > end:
        raise TradeError("시작월은 종료월보다 늦을 수 없습니다.")
    result = []
    while start <= end:
        result.append(start)
        start = shift(start, 1)
    return result


def hs_code(value: str) -> str:
    if not value.isascii() or not value.isdigit() or len(value) not in (2, 4, 6, 10):
        raise TradeError(f"HS {value!r}: 2·4·6·10자리 숫자로 입력하세요. 앞의 0을 유지하세요.")
    return value


def get(url: str, params: dict | None = None) -> bytes:
    host = urlsplit(url).hostname
    if host not in {"www.korea.kr", "apis.data.go.kr", "opendart.fss.or.kr"}:
        raise TradeError(f"허용되지 않은 통계 출처: {host}")
    target = url + ("?" + urlencode(params) if params else "")
    request = Request(target, headers={"User-Agent": "KoreaTradeCLI/0.1 (public statistics)"})
    try:
        with urlopen(request, timeout=60) as response:
            data = response.read(32 * 1024 * 1024 + 1)
    except HTTPError as error:
        raise TradeError(http_failure(host, error)) from None
    except (URLError, TimeoutError, OSError):
        raise TradeError(f"{host}: 연결 실패. 네트워크와 서비스 상태를 확인하세요.") from None
    if not data or len(data) > 32 * 1024 * 1024:
        raise TradeError(f"{host}: 빈 응답 또는 32MiB 초과 응답. 조회 범위를 줄이세요.")
    return data


def http_failure(host: str | None, error: HTTPError) -> str:
    message = f"{host}: HTTP {error.code}. 서비스 상태와 API 활용승인을 확인하세요."
    try:
        with error:
            root = ET.fromstring(error.read(65536))
    except (ET.ParseError, OSError):
        return message
    code = root.findtext(".//returnReasonCode") or root.findtext(".//resultCode")
    advice = {
        "20": "API 활용신청·승인 상태와 서비스키를 확인하세요.",
        "22": "일일 호출 한도 초과. 초기화 후 호출하세요.",
        "23": "초당 호출 한도 초과. 호출 간격을 늘리세요.",
        "29": "호출 IP 차단. 공공데이터포털에 확인하세요.",
        "30": "등록되지 않은 서비스키. 일반 인증키와 발급·반영 상태를 확인하세요.",
        "31": "인증키 사용기한 만료. 공공데이터포털에서 갱신하세요.",
    }
    if code not in advice:
        return message
    return f"{host}: HTTP {error.code} / API {code}. {advice[code]}"


def archive(data: bytes, *, root: Path, url: str, query: dict | None = None) -> dict:
    digest = hashlib.sha256(data).hexdigest()
    directory = root / "sources"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / digest
    try:
        with target.open("xb") as stream:
            stream.write(data)
    except FileExistsError:
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise TradeError(f"원문 해시 불일치: {target}. 파일을 보존하고 저장장치를 확인하세요.")
    return {
        "url": url,
        "query": {k: v for k, v in (query or {}).items()
                  if k.lower() not in {"servicekey", "crtfc_key"}},
        "sha256": digest,
        "path": str(target.resolve()),
        "fetched_at": datetime.now(UTC).isoformat(),
    }


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        message = f"JSON 읽기 실패: {path} ({type(error).__name__}). 파일을 확인하세요."
        raise TradeError(message) from None
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise TradeError(f"지원하지 않는 데이터 형식: {path}. 이 CLI가 만든 JSON을 사용하세요.")
    rows = data.get("rows")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise TradeError(f"JSON rows 형식 오류: {path}.")
    return data


def write_json(path: Path, data: dict, *, overwrite: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("w" if overwrite else "x", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except FileExistsError:
        message = f"이미 존재하는 파일: {path}. 새 경로 또는 --overwrite를 사용하세요."
        raise TradeError(message) from None


def api_key(path: Path | None) -> str:
    try:
        value = (path.read_text(encoding="utf-8").strip()
                 if path else os.getenv("DATA_GO_KR_KEY", ""))
    except (OSError, UnicodeError):
        raise TradeError("키 파일 읽기 실패. UTF-8 일반 텍스트 파일 경로를 확인하세요.") from None
    if not value.strip():
        raise TradeError("인증키가 없습니다. --key-file 경로 또는 DATA_GO_KR_KEY를 설정하세요.")
    return value.strip()
