# ssinv — 투자스터디 발표 기본자료 Export

종목명을 넣으면 공시, 재무, 시세, 회사 사이트, 해외 자료, 증권사 리포트를 모아 30장 목차와 기본자료를 만들고,
내 Google Drive에 저장하는 Claude Code 플러그인입니다.
사실만 채웁니다. 투자 판단은 발표자가 합니다. 학습용이며 투자 조언이 아닙니다.

## 준비물

- **Claude Code를 쓸 수 있는 Claude 유료 요금제**
- [uv](https://docs.astral.sh/uv/getting-started/installation/) (파이썬 실행 도구)
- [OpenDART](https://opendart.fss.or.kr)와 [공공데이터포털](https://www.data.go.kr) 인증키 (무료, 본인 것)
- Google Drive 데스크톱 앱, 스터디 공유자료 폴더 권한 (스터디장에게 요청)

## 설치

Claude Code에서 차례로 입력합니다.

```
/plugin marketplace add Roy-Han-MCP/ssinv
/plugin install ssinv@ssinv
/reload-plugins
/ssinv:setup
```

`/ssinv:setup`이 준비물을 점검하고 폴더를 정해 줍니다. **인증키는 채팅에 붙여 넣지 마세요.** 안내하는 파일에 직접 저장합니다.

## 사용

```
/ssinv:export 회사명
```

순서: 공시·재무·시세 수집 → 유형 판정 → 30장 목차 → 회사 사이트·해외 자료 → 초안 잠금 → 증권사 리포트 → 기본자료 → 검증 → Drive 저장

사용량이 큽니다. 한 번에 한 종목만 하고, 사용 한도에 걸려 멈추면 한도가 풀린 뒤 같은 명령을 다시 입력하세요. 끝난 단계 다음부터 이어집니다.

마지막에 `check_export.py`가 자료 종류, 분량, 손익 숫자, 소스 번호를 기준 4종목의 최저치와 비교합니다.
`미달`이 있으면 보고에 이유가 나옵니다. **통과는 분량이 갖춰졌다는 뜻이지 내용이 모두 맞다는 뜻이 아닙니다.** 발표 전에 숫자를 원문과 맞춰 보세요.

## 결과

| 저장 위치 | 내용 | 공개 범위 |
|---|---|---|
| 원본 폴더 | 모은 자료 전부 | **본인만** |
| 공유 폴더의 `종목/` | 정제본: 목차, 기본자료, 그림, 근거 표, DART 공시 | 스터디 회원 |

원본 폴더는 다른 사람에게 공유하지 마세요.

## 스터디 공유자료

공유 폴더의 `리포트/<회사명>/`에 있는 증권사 리포트와 기사는 export가 자동으로 읽습니다.
새 리포트는 `증권사_YYYYMMDD.pdf`로 이 폴더에 넣으면 다음 export부터 반영됩니다. export가 모은 리포트는 자동으로 올라가지 않습니다.
이 폴더는 스터디 밖으로 공유하지 마세요. 리포트와 기사는 저작권이 있는 자료입니다.

## 업데이트

`/plugin marketplace update ssinv`를 입력한 뒤, `/plugin` → Installed → ssinv → Update now를 누르고 `/reload-plugins`를 입력합니다.

## 알아 둘 점

- 유형 판정은 틀릴 수 있습니다. 보고에 나온 확인 질문을 꼭 보세요.
- 은행·보험·증권사와 영업비용만 공시하는 회사는 손익 흐름 그림을 만들지 못합니다.
- **증권사 리포트는 자동 수집을 막지 않는 곳에서만 받습니다.** 그래서 적게 모일 수 있습니다. 이미 끝난 종목은 PDF를
  공유 폴더에 넣은 뒤 `/ssinv:export 회사명 리포트 추가`를 입력하면 결과에 반영합니다.
- 구글 트렌드는 유료 도구 `treg`가 있는 회원만 됩니다.
- 전체 과정은 macOS에서 제조업(S형) 한 종목으로 시험했습니다. 바이오(P), 브랜드(B) 같은 다른 유형과 Windows는 아직 시험하지 않았습니다.
- 회사 사이트가 자동 접속을 막으면 그 자료는 비어 있습니다. 보고에 나온 주소에서 직접 받아 안내된 폴더에 넣으세요.
- `plugins/ssinv/cli/cli_anything/korea_trade/utils/repl_skin.py`는
  [CLI-Anything](https://github.com/HKUDS/CLI-Anything)의 파일이며 Apache-2.0 라이선스를 따릅니다(같은 폴더에 동봉).
