# ssinv — 투자스터디 발표 기본자료 Export

종목명을 넣으면 DART 공시를 모아 발표 목차와 기본자료를 만들고, 내 Google Drive에 저장하는 Claude Code 플러그인입니다.
사실만 채웁니다. 투자 판단은 발표자가 합니다. 학습용이며 투자 조언이 아닙니다.

## 준비물

- **Claude Code를 쓸 수 있는 Claude 유료 요금제**
- [uv](https://docs.astral.sh/uv/getting-started/installation/) (파이썬 실행 도구)
- [OpenDART](https://opendart.fss.or.kr) 인증키 (무료, 본인 것)
- Google Drive 데스크톱 앱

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
/ssinv:export 회사명 전체
```

| 모드 | 내용 |
|---|---|
| 기본 | DART 공시, 재무, 배당, 손익 흐름 그림 |
| 전체 | 기본 + 회사 사이트, 해외 자료, 증권사 리포트, 특허, 트렌드. 사용량이 크니 한도에 여유가 있을 때 쓰세요 |

## 결과

| 저장 위치 | 내용 | 공개 범위 |
|---|---|---|
| 원본 폴더 | 모은 자료 전부 | **본인만** |
| 공유 폴더 | 정제본: 목차, 기본자료, 그림, 근거 표, DART 공시 | 스터디 회원 |

증권사 리포트 원본은 공유 폴더에 들어가지 않습니다. 원본 폴더는 다른 사람에게 공유하지 마세요.

## 업데이트

`/plugin marketplace update ssinv`를 입력한 뒤, `/plugin` → Installed → ssinv → Update now를 누르고 `/reload-plugins`를 입력합니다.

## 알아 둘 점

- 유형 판정은 틀릴 수 있습니다. 보고에 나온 확인 질문을 꼭 보세요.
- 은행·보험·증권사와 영업비용만 공시하는 회사는 손익 흐름 그림을 만들지 못합니다.
- 0.1.0은 macOS에서 기본 모드의 각 단계를 시험한 버전입니다. 전체 모드와 Windows는 아직 시험하지 않았습니다.
- `plugins/ssinv/cli/cli_anything/korea_trade/utils/repl_skin.py`는
  [CLI-Anything](https://github.com/HKUDS/CLI-Anything)의 파일이며 Apache-2.0 라이선스를 따릅니다(같은 폴더에 동봉).
