"""CLI for the approved public-data services and OpenDART."""

import json
from pathlib import Path

import click

from cli_anything.korea_trade.core import investment
from cli_anything.korea_trade.core.common import TradeError, write_json


def emit(data: dict) -> None:
    click.echo(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))


@click.group("invest")
def invest_group():
    """기업·공장·재무·상장·시세·배당 및 OpenDART 공식 조회."""


@invest_group.command("list")
@click.argument("query", required=False, default="")
@click.option("--provider", type=click.Choice(["dart", "data-go-kr"]))
@click.pass_context
def list_services(ctx, query, provider):
    """지원하는 전체 조회 기능을 이름·ID로 검색. 인증/네트워크 불필요."""
    rows = [{"id": s["id"], "provider": s["provider"], "title": s["title"]}
            for s in investment.services()
            if (not provider or s["provider"] == provider)
            and query.casefold() in (s["id"] + " " + s["title"]).casefold()]
    if ctx.obj["json"]:
        emit({"schema_version": 1, "kind": "investment_catalog", "rows": rows,
              "returned": len(rows)})
        return
    for row in rows:
        click.echo(f"{row['id']}  {row['title']}")
    click.echo(f"{len(rows)}개 조회 기능. invest describe 서비스ID로 인자를 확인하세요.")


@invest_group.command("describe")
@click.argument("service")
@click.pass_context
def describe_service(ctx, service):
    """공식 요청 필드·필수 여부·출처 확인. 키는 표시하지 않습니다."""
    spec = investment.describe(service)
    if ctx.obj["json"]:
        emit(spec)
        return
    click.echo(f"{spec['id']}: {spec['title']}\n공식 문서: {spec['documentation']}")
    for param in spec["parameters"]:
        name = param["name"]
        if name.lower() in investment.RESERVED:
            continue
        required = "필수" if param.get("required") else "선택"
        click.echo(f"  --param {name}=값  [{required}] {param.get('description', '')}")
    if spec["group"] == "15087611":
        click.echo("공장관리번호 대신 회사명·생산품·주소 조건도 지원합니다(실조회 확인).")
    click.echo("기본 1페이지. 전체는 --all-pages. 저장 --output 결과.json; 내보내기 export.")


@invest_group.command("credentials")
def credential_status():
    """키 값 없이 현재 인증 소스만 확인. API 호출 없음."""
    rows = []
    for provider in ("data-go-kr", "dart"):
        try:
            _, source = investment.credentials(provider, None)
            rows.append({"provider": provider, "configured": True, "source": source})
        except TradeError:
            rows.append({"provider": provider, "configured": False})
    emit({"rows": rows, "note": "설정 존재 확인이며 서버 인증 검증은 fetch 결과로 확인."})


@invest_group.command("fetch")
@click.argument("service")
@click.option("--param", "values", multiple=True, help="공식 이름=값. 반복 지정 가능.")
@click.option("--key-file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--page-size", type=click.IntRange(1, 1000), default=100, show_default=True)
@click.option("--all-pages", is_flag=True, help="totalCount까지 수집. 한도 초과는 오류.")
@click.option("--max-pages", type=click.IntRange(1, 10000), default=100, show_default=True)
@click.option("--match", help="dart-corpCode ZIP에서 회사명·종목코드·고유번호 검색.")
@click.option("--download", type=click.Path(path_type=Path), help="ZIP API 원본 저장 경로.")
@click.option("--output", type=click.Path(path_type=Path), help="조회 JSON/다운로드 명세 저장.")
@click.option("--overwrite", is_flag=True)
@click.pass_context
def fetch_service(ctx, service, values, **options):
    """GET 전용 조회. 키 자동 발견, 원문 SHA-256 보관, 숫자·코드 원문 보존."""
    targets = [p for p in (options["output"], options["download"]) if p]
    if len(targets) == 2 and targets[0].resolve() == targets[1].resolve():
        raise TradeError("JSON 출력과 ZIP 다운로드는 다른 경로로 지정하세요.")
    if not options["overwrite"] and any(p.exists() for p in targets):
        raise TradeError("출력 파일이 존재합니다. 새 경로 또는 --overwrite를 사용하세요.")
    options["root"] = ctx.obj["root"]
    data = investment.fetch(service, values, options)
    if options["output"]:
        write_json(options["output"], data, overwrite=options["overwrite"])
    emit(data)
