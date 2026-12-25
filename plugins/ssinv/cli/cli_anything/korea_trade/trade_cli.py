"""CLI-Anything style entrypoint for the independent Korean trade application."""

import hashlib
import json
import shlex
import sys
from pathlib import Path

import click

from cli_anything.korea_trade import __version__
from cli_anything.korea_trade.core import (
    catalog,
    exports,
    monthly,
    provisional,
    releases,
    screening,
)
from cli_anything.korea_trade.core.common import (
    TradeError,
    archive,
    get,
    month,
    read_json,
    write_json,
)
from cli_anything.korea_trade.invest_cli import invest_group


def emit(data: dict) -> None:
    click.echo(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))


def save_result(data: dict, output: Path | None, overwrite: bool) -> None:
    if output:
        write_json(output, data, overwrite=overwrite)
    emit(data)


@click.group(invoke_without_command=True)
@click.version_option(__version__)
@click.option("--json", "as_json", is_flag=True, help="기계 처리용 JSON 출력/오류.")
@click.option("--data-dir", type=click.Path(path_type=Path),
              default=Path(click.get_app_dir("KoreaTradeCLI")), show_default=True)
@click.pass_context
def cli(ctx, as_json, data_dir):
    """한국 공식 수출입 통계 CLI. 인자가 없으면 대화형 REPL."""
    ctx.obj = {"json": as_json, "root": data_dir.expanduser()}
    if ctx.invoked_subcommand is None:
        ctx.invoke(repl)


@cli.group("releases")
def release_group():
    """인증키 없는 관세청 1~10일·1~20일 잠정치."""


@release_group.command("list")
@click.option("--month", "period_month")
@click.option("--period", type=click.Choice(["10", "20"]))
@click.option("--pages", type=click.IntRange(1, 20), default=1, show_default=True)
def list_releases(period_month, period, pages):
    """정책브리핑에 전재된 관세청 공식 발표 검색."""
    if period_month:
        month(period_month)
    rows = releases.discover(pages=pages, period=int(period) if period else None,
                             period_month=period_month)
    emit({"schema_version": 1, "kind": "release_index", "rows": rows,
          "source": releases.LIST, "searched_pages": pages})


@release_group.command("fetch")
@click.option("--news-id", type=click.IntRange(1), help="목록에 표시된 정책브리핑 news_id.")
@click.option("--month", "period_month")
@click.option("--period", type=click.Choice(["10", "20"]), default="10")
@click.option("--output", type=click.Path(path_type=Path))
@click.option("--overwrite", is_flag=True)
@click.pass_context
def fetch_release(ctx, **options):
    """잠정치 최신/지정 발표 수집. 원문은 해시별로 보관."""
    if options["period_month"]:
        month(options["period_month"])
    if options["news_id"]:
        news_id = str(options["news_id"])
    else:
        found = releases.discover(pages=3, period=int(options["period"]),
                                  period_month=options["period_month"])
        news_id = found[0]["news_id"]
    url = releases.VIEW + "?newsId=" + news_id
    page = get(url)
    download = releases.attachment(page)
    raw = get(download)
    data = provisional.parse(raw)
    if not options["news_id"] and data["day_end"] != int(options["period"]):
        raise TradeError("원문 구간과 요청 구간이 다릅니다. 발표를 확인하세요.")
    if options["period_month"] and data["month"] != options["period_month"]:
        raise TradeError("원문 월과 요청 월이 다릅니다. 발표를 확인하세요.")
    data["news_id"] = news_id
    data["sources"] = [archive(page, root=ctx.obj["root"], url=url),
                       archive(raw, root=ctx.obj["root"], url=download)]
    save_result(data, options["output"], options["overwrite"])


@release_group.command("parse")
@click.argument("hwpx", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--output", type=click.Path(path_type=Path))
@click.option("--overwrite", is_flag=True)
def parse_release(hwpx, output, overwrite):
    """로컬 HWPX 재분석. 외부 통신 없음."""
    raw = hwpx.read_bytes()
    data = provisional.parse(raw)
    data["sources"] = [{"path": str(hwpx.resolve()), "url": "local:" + hwpx.name,
                        "sha256": hashlib.sha256(raw).hexdigest()}]
    save_result(data, output, overwrite)


@cli.command("summary")
@click.argument("input_file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--ai-prompt", is_flag=True, help="분석 요청문과 근거 제한을 덧붙입니다.")
@click.pass_context
def show_summary(ctx, input_file, ai_prompt):
    """공유용 요약 문구. AI API 호출이나 메시지 발송 없음."""
    text = exports.summary(read_json(input_file))
    if ai_prompt:
        text += ("\n\n위 공식 통계만 사용해 수출 흐름을 분석하세요. 잠정치와 확정치를 구분하고 "
                 "문서에 없는 숫자를 만들지 마세요. 조업일수와 기저효과를 검토하세요. "
                 "기업 연결은 별도 공시 근거와 확신도를 붙이고, 수출 증가를 주가 수익률로 "
                 "해석하지 마세요.")
    if ctx.obj["json"]:
        emit({"text": text})
    else:
        click.echo(text)


@cli.command("export")
@click.argument("input_file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--output", required=True, type=click.Path(path_type=Path))
@click.option("--overwrite", is_flag=True)
def export_file(input_file, output, overwrite):
    """저장된 JSON을 .xlsx/.csv/.txt로 변환."""
    exports.export(read_json(input_file), output, overwrite=overwrite)
    emit({"output": str(output.resolve()), "bytes": output.stat().st_size})


@cli.group("hs")
def hs_group():
    """공식 HS부호 XLSX 가져오기·검색·상세 조회. 외부 통신 없음."""


@hs_group.command("import")
@click.argument("input_file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--overwrite", is_flag=True, help="등록된 카탈로그 교체. 원문은 계속 보관.")
@click.pass_context
def import_hs(ctx, input_file, overwrite):
    """관세청 HS부호 XLSX를 등록. 원본 파일은 변경하지 않습니다."""
    emit(catalog.import_file(input_file, root=ctx.obj["root"], overwrite=overwrite))


@hs_group.command("status")
@click.pass_context
def hs_status(ctx):
    """등록 코드 수·적용기간·원문 해시 확인."""
    emit(catalog.status(ctx.obj["root"]))


@hs_group.command("search")
@click.argument("query", required=False, default="")
@click.option("--prefix", help="HS부호 앞자리로 범위 제한.")
@click.option("--asof", help="이 날짜에 적용되는 코드만 검색: YYYY-MM-DD.")
@click.option("--limit", type=click.IntRange(1, 20000), default=20, show_default=True)
@click.option("--leaf-only", is_flag=True, help="월간 조회에 쓸 HS 10자리 코드만 표시.")
@click.pass_context
def search_hs(ctx, **options):
    """한글·영문 품명, 성질분류명 또는 코드 검색. 여러 단어는 AND 조건."""
    result = catalog.search(ctx.obj["root"], **options)
    if ctx.obj["json"]:
        emit(result)
        return
    click.echo(f"검색 {result['total_matches']}건 / 표시 {result['returned']}건")
    for row in result["rows"]:
        api_status = "월간 조회 가능" if row["monthly_api_supported"] else "상위분류·직접 조회 불가"
        click.echo(f"{row['hs']}  {row['name']}  {row['classification_name']}  "
                   f"[{row['valid_from']}~{row['valid_to']}] {api_status}")
    if result["truncated"]:
        click.echo("일부만 표시했습니다. --prefix로 좁히거나 --limit을 늘리세요.")


@hs_group.command("show")
@click.argument("code")
@click.pass_context
def show_hs(ctx, code):
    """HS부호의 품명·영문명·적용기간·규격·원문 행 확인."""
    emit(catalog.show(ctx.obj["root"], code))


@cli.command("repl")
@click.pass_context
def repl(ctx):
    """같은 명령을 대화형으로 실행. quit으로 종료."""
    from cli_anything.korea_trade.utils.repl_skin import ReplSkin

    skin = ReplSkin("korea-trade", version=__version__)
    skin.print_banner()
    while True:
        try:
            line = input("korea-trade> ").strip()
            if line in ("quit", "exit"):
                break
            if not line:
                continue
            args = ["--data-dir", str(ctx.obj["root"]), *shlex.split(line)]
            cli.main(args=args, standalone_mode=False)
        except (EOFError, KeyboardInterrupt):
            break
        except (click.ClickException, TradeError, ValueError) as error:
            skin.error(str(error))
    skin.print_goodbye()


@cli.group("monthly")
def monthly_group():
    """HS별 월간 확정 통계. 공공데이터포털 인증키 필요."""


@monthly_group.command("fetch")
@click.option("--hs", "codes", multiple=True, required=True, help="반복 지정 가능, 앞 0 보존.")
@click.option("--start", required=True, help="YYYYMM")
@click.option("--end", required=True, help="YYYYMM")
@click.option("--country", help="US/CN 등. 생략하면 품목별 API의 세계 합계.")
@click.option("--key-file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--output", type=click.Path(path_type=Path))
@click.option("--overwrite", is_flag=True)
@click.pass_context
def fetch_monthly(ctx, **options):
    """최대 12개월씩 나누어 수집. 응답의 실제 HS 자릿수 보존."""
    options["root"] = ctx.obj["root"]
    data = monthly.fetch(codes=options["codes"], start=options["start"],
                         end=options["end"], options=options)
    save_result(data, options["output"], options["overwrite"])


@cli.group("regions")
def regions_group():
    """HS 6자리·시도별 시군구 자료. 공공데이터포털 인증키 필요."""


@regions_group.command("fetch")
@click.option("--hs", "code", required=True)
@click.option("--sido", required=True, help="공식 코드표의 시도코드 2자리.")
@click.option("--start", required=True)
@click.option("--end", required=True)
@click.option("--key-file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--output", type=click.Path(path_type=Path))
@click.option("--overwrite", is_flag=True)
@click.pass_context
def fetch_regions(ctx, **options):
    """한 시도의 시군구 실적 조회. 기업별 실적으로 해석하지 마세요."""
    options["root"] = ctx.obj["root"]
    data = monthly.region_fetch(code=options["code"], start=options["start"],
                                end=options["end"], options=options)
    save_result(data, options["output"], options["overwrite"])


@cli.command("screen")
@click.argument("input_file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--asof", required=True, help="YYYYMM. 이후 월 제외.")
@click.option("--top", type=click.IntRange(1, 10000), default=20, show_default=True)
@click.option("--output", type=click.Path(path_type=Path))
@click.option("--overwrite", is_flag=True)
def screen(input_file, **options):
    """수집한 월간 품목을 규모별 최근 3개월 YoY로 정렬. 원본과 별도 계산식."""
    data = screening.run(read_json(input_file), asof=options["asof"], top=options["top"])
    save_result(data, options["output"], options["overwrite"])


cli.add_command(invest_group)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        cli.main(standalone_mode=False)
    except (TradeError, click.ClickException, OSError) as error:
        if "--json" in sys.argv:
            emit({"error": str(error), "type": type(error).__name__})
        else:
            click.echo(f"오류: {error}", err=True)
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
