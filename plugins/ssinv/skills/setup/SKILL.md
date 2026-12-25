---
name: setup
description: 투자스터디 발표자료 Export를 처음 쓰기 전에 환경을 점검하고 설정한다. "ssinv 설정", "export 설치", "DART 키 등록", "Drive 폴더 바꿔줘"라고 하거나 export가 설정이 없다고 멈췄을 때 사용한다.
---

# Export 설정

아래를 순서대로 확인하고, 이미 된 것은 건너뛴다. 설치나 계정 만들기는 회원에게 방법을 알려 주고 회원이 한다.
**API 키를 채팅에 붙여 넣으라고 하지 않는다.** 키 값을 출력하거나 키 파일의 내용을 읽지 않는다.

플러그인 폴더: `${CLAUDE_PLUGIN_ROOT}`

## 1. uv

`uv --version`을 실행한다. 없으면 설치 방법을 알려 주고, 설치 뒤 Claude Code를 다시 켜게 한다.

- macOS: `brew install uv` 또는 `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Windows: `winget install --id=astral-sh.uv -e`

Python은 uv가 알아서 받는다.

## 2. 인증키 두 개 (필수, 모두 무료)

```bash
uvx --from "${CLAUDE_PLUGIN_ROOT}/cli" cli-anything-korea-trade invest credentials
```

`dart`와 `data-go-kr`의 `configured`가 모두 `true`여야 한다. 아니면 아래를 안내한다.

**DART** (공시, 재무, 배당, 지분)

1. <https://opendart.fss.or.kr> 에서 회원 가입 후 "인증키 신청"을 한다. 무료다.
2. 받은 40자리 키만 적은 텍스트 파일을 `~/.config/korea-trade/dart.key`로 저장한다.
   폴더는 Claude가 만들어 주고, 키는 회원이 편집기로 직접 넣는다.
   Windows 경로는 `C:\Users\<사용자>\.config\korea-trade\dart.key`다. 메모장이 `.txt`를 붙이지 않았는지 확인한다.

**공공데이터포털** (주가, 시가총액, 공장, 수출입 통계)

1. <https://www.data.go.kr> 에서 회원 가입 후 아래 서비스마다 "활용신청"을 누른다. 신청하지 않은 서비스는 키가 있어도 조회되지 않는다.

   | 서비스 | 주소 |
   |---|---|
   | 금융위원회_주식시세정보 | <https://www.data.go.kr/data/15094808/openapi.do> |
   | 금융위원회_KRX상장종목정보 | <https://www.data.go.kr/data/15094775/openapi.do> |
   | 금융위원회_기업기본정보 | <https://www.data.go.kr/data/15043184/openapi.do> |
   | 금융위원회_기업 재무정보 | <https://www.data.go.kr/data/15043459/openapi.do> |
   | 한국산업단지공단_공장등록생산정보조회서비스 | <https://www.data.go.kr/data/15087611/openapi.do> |
   | 관세청_품목별 수출입실적(GW) | <https://www.data.go.kr/data/15101609/openapi.do> |

2. 마이페이지의 일반 인증키만 적은 텍스트 파일을 `~/.config/korea-trade/api.key`로 저장한다. 방법은 위와 같다.

저장한 뒤 실제로 조회되는지 하나씩 확인한다. 방금 신청했다면 키가 적용될 때까지 시간이 걸릴 수 있다.
출력이 길 수 있으니 오류인지만 보고, 실패한 서비스 이름과 신청 주소를 회원에게 알린다.

```bash
uvx --from "${CLAUDE_PLUGIN_ROOT}/cli" cli-anything-korea-trade --json invest fetch dart-company --param corp_code=00126380
uvx --from "${CLAUDE_PLUGIN_ROOT}/cli" cli-anything-korea-trade --json invest fetch prices --param likeSrtnCd=005930 --param beginBasDt=<7일 전 YYYYMMDD> --param endBasDt=<오늘 YYYYMMDD>
uvx --from "${CLAUDE_PLUGIN_ROOT}/cli" cli-anything-korea-trade --json invest fetch listings --param likeSrtnCd=005930 --param basDt=<최근 거래일 YYYYMMDD>
uvx --from "${CLAUDE_PLUGIN_ROOT}/cli" cli-anything-korea-trade --json invest fetch company-subsidiaries --param crno=1301110006246
uvx --from "${CLAUDE_PLUGIN_ROOT}/cli" cli-anything-korea-trade --json invest fetch financial-summary --param crno=1301110006246
uvx --from "${CLAUDE_PLUGIN_ROOT}/cli" cli-anything-korea-trade --json invest fetch factories --param cmpnyNm=삼성전자
uvx --from "${CLAUDE_PLUGIN_ROOT}/cli" cli-anything-korea-trade --json monthly fetch --hs 854232 --start 202601 --end 202601 --key-file ~/.config/korea-trade/api.key
```

## 3. 폴더 세 곳

회원에게 묻는다. Google Drive 데스크톱 앱이 설치되어 있어야 한다.

| 설정 | 뜻 | 조건 |
|---|---|---|
| `work_dir` | 작업 폴더. 아래에 `종목/<회사명>/`이 생긴다 | Drive 밖 |
| `original_dir` | 원본을 둘 Drive 폴더 | **본인만 볼 수 있어야 한다** |
| `shared_dir` | 스터디 공유자료 폴더. `리포트/`와 `종목/`이 바로 아래에 있다 | 원본 폴더를 이 안에 두지 않는다. 정제본을 저장하려면 편집 권한이 필요하다 |

- 동기화 폴더에서는 공유 상태가 보이지 않는다. 원본 폴더를 아무에게도 공유하지 않았는지 회원에게 확인받는다.
  작업 중 받은 자료와 메모가 모두 들어가므로 공유하면 안 된다.
- 다른 사람이 만든 공유 폴더는 Drive 웹에서 "바로가기 추가 → 내 드라이브"를 해야 컴퓨터에 보인다.
- 폴더의 공유 설정은 바꾸지 않는다. 필요하면 회원이 Drive에서 직접 한다.

확인한 절대 경로를 `~/.config/ssinv/config.json`에 저장한다. Windows 경로도 `/`로 쓴다.

```json
{
  "work_dir": "/절대/경로/투자스터디",
  "original_dir": "/절대/경로/내 드라이브/종목 원본",
  "shared_dir": "/절대/경로/내 드라이브/스터디 공유자료"
}
```

## 4. 선택 도구

아래는 있으면 쓰고, 없으면 건너뛴다. 설치를 권하지 않는다.

- `treg`: 구글 트렌드 (유료 API, 호출당 약 $0.011)
- `ego-browser`: 본인이 로그인한 사이트에서 자료 받기

## 5. 마침

세 폴더가 있는지, `shared_dir` 아래에 `리포트/`와 `종목/`이 보이는지 확인한 뒤 결과를 표로 보여 주고, `/ssinv:export 회사명`으로 시작하면 된다고 알린다.
