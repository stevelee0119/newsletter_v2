# newsletter_v2 — 국방·법무 뉴스레터 자동 발송 시스템

국방·군 법무 및 법조 분야 종사자를 위한 **일간 뉴스 브리핑을 완전 자동으로 생성·발송**하는 프로그램입니다.

매일 **06:20 KST에 실행을 시작**해 생성이 끝나는 대로 즉시 텔레그램으로 뉴스레터 전문을 발송하고 저장소 `newsletters/`에 아카이브를 커밋합니다. 이 저장소의 발송은 **토·일요일에 쉬고, 월요일 호가 금요일 아침부터 월요일 아침까지의 기사를 함께 정리**합니다(2026-12-26, 설정 `rest_weekdays` — 기본 설정은 매일 발행). 2027년 신정(1월 1일)에도 쉬고 1월 4일 월요일 호가 그 몫까지 함께 정리합니다(2026-12-27, 설정 `rest_dates`). (생성은 보통 수 분 — GitHub Actions `schedule` 이벤트 자체가 지연되면 그만큼 늦게 시작될 수 있음). GitHub Actions에서 클라우드로 자동 실행되므로 **로컬 PC를 켜둘 필요가 없고, 인프라 비용도 들지 않습니다.**

### 한눈에 보기

| | |
|---|---|
| **무엇을** | 국방·군 법무·법조 뉴스를 매일 모아 중복·과거 기사를 걸러내고, 섹션별로 정리한 브리핑 한 통을 만듭니다 |
| **어떻게** | Google News RSS 171개 키워드 수집 → 3단계 중복·과거 기사 필터링 → 섹션 분류·중요도 정렬 → 신선도 검증 |
| **어디로** | 텔레그램으로 발송하고, 저장소 [`newsletters/`](newsletters/)와 **[웹 아카이브](https://stevelee0119.github.io/newsletter_v2/)**([RSS 구독](https://stevelee0119.github.io/newsletter_v2/rss.html))에 매일 공개합니다 |
| **비용** | GitHub Actions에서 실행 — 서버·PC 불필요. AI 분류에 Gemini API 키가 필요하며 그 비용은 키를 등록한 사람이 부담([비용](#비용)) |

### 실제 발송본 예시

최신 발송본: **[웹 아카이브(키워드 검색·카톡/SNS 복사·RSS 구독)](https://stevelee0119.github.io/newsletter_v2/)** 또는 **[newsletters/](newsletters/)** 폴더에서 날짜별로 바로 읽을 수 있습니다.

```
🗞️ ['26. 12. 25.(금) 국방·법무 주요 뉴스 브리핑] 🗞️

1️⃣ 특검 분야
 • [판결] '여론조사 무상 수수' 尹 전 대통령·명태균 무죄 확정(법률신문)
 • '내란가담' 김명수 前합참의장 1심 무죄…특검 "납득안돼 항소"(연합)
 • 수사기록 민간 AI에 맡긴다는 특검… 기밀 유출·위법 소지 우려(국민)

2️⃣ 국방·군 법무 분야
 …
```

> 위는 [2026-12-25 발송본](newsletters/2026-12-25.md)의 앞부분입니다. 기사 선별·분류는 변호사 수작업본의 편집 기준을 따릅니다.

## 주요 기능

- **자동 뉴스 수집**: Google News RSS(한국판)에서 지정 키워드 171개로 검색(결과가 100건 상한에 걸린 키워드는 날짜별로 나눠 재검색), 네이버 뉴스 검색 API는 키가 있으면 함께 사용. **발송 시각 기준 24시간 이내 작성된 주요 매체 기사만** 수집 — 통신 3사·전국 일간지·경제지·방송사·법률신문·국방일보 등 50개 매체 외(해외·지역·소규모 매체)는 제외(군 관련 제목에 한해 인천일보·경기일보·강원일보 추가). 해외 국제법 전문 블로그(Articles of War·Just Security) 새 글도 블로그마다 매일 1건씩 수록
- **3단계 중복·과거 기사 필터링**:
  1. 로컬 유사도 클러스터링(무료) — 제목 편집거리·핵심어 겹침으로 판단, 진행 단계(청문보고서 채택→임명 재가 등)가 다르면 묶지 않음. 보도 매체 수·단독·제목의 분야 어휘를 합친 점수 순으로 후보 선정
  2. Gemini(선택) — 원문 본문 전체를 분석해 제목이 크게 달라도 같은 사건인 기사를 묶고, 새 진전 없이 재보도된 과거 기사를 걸러냄
  3. 분류 모델 — 섹션 분류·중요도 정렬과 동시에 앞 두 단계를 놓친 경우를 잡는 마지막 안전망. 이 저장소의 매일 발송은 Claude Opus 5.6(실패하면 Gemini 4 Neon으로 대체), 불러 쓰는 기본 설정은 Gemini 4 Neon(사고 수준 MEDIUM)
- **자동 분류·조판**: 분류 모델이 변호사 수작업본의 편집 기준(단독·'오늘 선고' 예고·분석 기사 선호, 결산(법률신문의 법조·판례 결산은 예외)·지역 단신 제외, 최근 발송본과 같은 사건은 새 진전이 있을 때만)으로 기사를 섹션(특검 / 국방·군 법무 / 법조·공직·사법·수사기관 / 평석·칼럼 / 판결)에 배치하고 중요도순 정렬, 수작업본과 같은 포맷으로 조판
- **오늘의 주요 일정**: 뉴시스 법조·사회, 뉴스1 국회·정치·정부, 경향 인사, (월) 법률신문 이번주 법조 일정을 제목 형식으로 직접 찾아 링크(못 찾으면 "확인 못 함")
- **국방·특검 주제 누락 점검**: 분류 뒤 싣지 않은 국방·특검 기사 제목을 Gemini로 다시 훑어, 한 매체만 보도했더라도 다뤄지지 않은 주제를 1건씩 보탬. 국방일보는 다른 매체의 국방 기사가 3건 미만일 때만 보충
- **기사 엄선(선택, 이 저장소 운영은 켬)**: `curation`을 켜면 각 분야의 주요 뉴스·관심 뉴스만 고르고 같은 쟁점은 핵심 진전 1~2건만 남기며, 뉴스 섹션 총량이 상한(운영 60건)을 넘으면 각 섹션의 순위가 낮은 기사부터 섹션 크기에 비례해 뺍니다. 섹션별 수는 정하지 않습니다. 기본 설정은 꺼져 있어 기준을 통과한 기사를 모두 싣습니다
- **신선도 검증**: 수집 시 Google News 발행 시각으로 1차 필터링 → 원문 페이지의 실제 발행 시각(메타태그·JSON-LD `datePublished`/`uploadDate`·`입력 YYYY.MM.DD HH:MM` 표기, 없으면 네이버 API `pubDate` → URL 날짜 순)으로 분류 전·최종 2회 재검증. 발행일 표기가 아예 없는 매체 기사는 분류 전에 제외(fail-closed). Google이 재크롤링한 과거 기사의 `pubDate`를 최신으로 갱신하는 경우를 막음
- **재수록 금지**: 최근 7일 발송본에 이미 실린 기사 URL은 다시 싣지 않음
- **텔레그램 발송**: 전문을 4,000자 이내 기사·섹션 경계 단위로 나눠 발송(청크별 자동 재시도). 발송 시 기사가 아닌 제목·대제목·소제목·끝 표시(`//끝//`)는 진하게 표시(HTML)
- **주말·날짜 쉼(선택, 2026-12-26·27)**: 설정 `rest_weekdays`에 적은 요일과 `rest_dates`에 적은 날짜(YYYY-MM-DD)에는 생성·발송하지 않고(강제 재생성으로도 만들지 않음), 쉰 다음 첫 호가 쉰 날의 수집 범위까지 맡습니다 — 수집 시효, 구글 검색 기간, 네이버 쪽 수, 분류 지시문의 과거 기사 기준이 함께 넓어지고, 하루 넘게 떨어져 나온 같은 사건 기사는 1단계에서 묶지 않아 나중 소식(예: 영장 청구 뒤의 기각)이 앞 소식에 묻히지 않게 합니다. 기본은 꺼짐(매일 발행)이고 이 저장소는 토·일요일과 2027년 신정을 쉽니다. 쉬는 날에도 내려면 수동 실행에서 `run_on_rest_day`를 켭니다. 법정 공휴일을 자동으로 쉬지는 않으므로, 쉬려는 날짜는 `rest_dates`에 직접 적습니다
- **06:20 트리거 + 즉시 발송**: 매일 06:20 KST 1회 트리거(06:30 아침 브리핑 전에 생성되도록 2026-12-21 변경 — 이전 06:47, 그 전 05:07), 생성 완료 즉시 발송(대기 로직 없음). 다만 GitHub Actions `schedule` 이벤트 자체가 `workflow_dispatch`(매번 수 초 내 시작)보다 훨씬 느린 별도 큐를 타 수십 분~수 시간 지연될 수 있다는 점은 구조적 한계로 남아있음

## 동작 방식

```
06:20 KST  GitHub Actions 실행 시작 (지연 시 그만큼 늦게 시작)
  → 1. collect      : Google News RSS × 171 키워드 병렬 수집(100건 포화 키워드 날짜 분할 재검색, 선택: 네이버 검색 API)
                      → 24시간 이내 작성분 + 주요 매체(50개)만
  → 1b. 2차 동적 검색: 많이 보도된 사건의 핵심어(Gemini가 최대 10개 생성)로 구글·네이버 재검색해 설정 키워드 밖 관련 기사 보강(키 없으면 건너뜀)
                      └ 보충 매체(국방일보) 분리 보관(국방 기사가 부족할 때만 끝에 사용)
  → 2. dedupe       : 제목 기반 로컬 유사도 클러스터링(rapidfuzz) → 우선순위 점수 순 후보 ≤695건
  → 3. resolve_links: 후보 전체의 원문 링크 복원 + 본문 전체·실제 발행 시각 수집 (+ 네이버가 `...`로 자른 제목은 원문 제목으로 복원)
                      └ 해외 국제법 전문 블로그 RSS(expert_feeds) 새 글 추가
                      └ 기발송 URL 제외 + 24시간 초과 기사·발행일 표기 없는 매체 기사 제외(분류 전)
  → 4. gemini dedupe: (선택) 본문 기반 중복 묶기 + 과거 기사 판단
  → 5. classify     : 분류 모델 1회 호출 (섹션 분류 + 중복/과거 기사·최근 2일 발송본 재보도 최종 확인 + 중요도 정렬)
                      └ 이 저장소 운영: Claude Opus 5.6 → 실패 시 재전송 1회 → Gemini 4 Neon 대체(실행 페이지에 경고)
                      └ 기본 설정(불러 쓰는 실행): Gemini 4 Neon, 일시 오류는 같은 모델로 재시도·대체 없음
                      └ 최종 선정 기사 미복원 구글 링크 재시도 + 발행 시각 재검증(발행일 확인 불가 기사 제외)
                      └ 국방·특검 주제 누락 점검(coverage_audit): 미선정 제목을 Gemini로 훑어 빠진 주제 보탬(실패해도 계속)
                      └ 최종 중복 점검: 재검증·보충을 통과한 기사만 Gemini로 다시 확인해 섹션을 달리한 같은 사건 기사 제거(키 없으면 건너뜀)
                      └ 보충 매체(국방일보) 추가(국방 분야 기사가 3건 미만일 때만) + 전문 블로그(블로그별 1건) 합류
                      └ (선택) 기사 엄선의 총량 상한(curation.total_limit): 위 단계가 모두 끝난 뒤 전문 블로그 글까지 세어, 넘는 만큼 각 섹션의 뒤 순위부터 제외
                      └ 기사별 도달 단계 기록(out/trace.json → 워크플로 아티팩트 selection-trace, 14일 보관)
  → 6. schedules    : 정형 일정 기사(뉴시스·뉴스1·경향 등) 검색(실패해도 계속)
  → 7. format       : 수작업본 포맷(+ 고정 링크)으로 조판 → newsletters/YYYY-MM-DD.md 커밋(플레인 텍스트)
  → 8. deliver      : 생성 완료 즉시 텔레그램 발송(HTML 진하게 표시, 대기 없음)
```

## 뉴스레터 구성

변호사 수작업본(2026-12-14~18)과 같은 구성. 번호는 실린 섹션 순서대로 매김(평석·칼럼이 없으면 생략). 언론사는 약칭(서경·머투 등).

1. 특검 분야 (내란·계엄 재판·수사 포함)
2. 국방·군 법무 분야 — [국방 일반] [북한·한미동맹] [방산·미래전 등] [국제·국제법 등] (`[국제·국제법 등]` 하단에 해외 전문 블로그 새 글을 `✔️`로 수록)
3. 법조·공직·사법·수사기관 — [국회·정부] [법조 일반] [사법기관] (`pinned_links` 고정 링크를 `✅`로 수록 — 이 저장소 발송본은 대신 특검 섹션 맨 끝에 `⭐` 군인 재판현황) [수사기관]
4. 🖋️ 법조 관련 평석, 칼럼 등 (해당 기사 있을 때만)
5. ⚖️ 오늘의 주요 판결
6. 🗓️ 오늘의 주요 일정 종합 — 법조(뉴시스)·국회(뉴스1)·정치·정부(뉴스1)·사회(뉴시스)·인사(경향), 월요일은 법률신문 이번주 법조 일정, + 주요사설

## 프로젝트 구조

```
newsletter_v2/
├── config.yaml                    # 키워드·섹션 분량·언론사 순위 등 전체 설정 (기본 설정)
├── config.operating.yaml          # 이 저장소 매일 발송에만 덮어쓰는 운영 설정 (3단계 분류 = Claude Opus 5.6, 기사 엄선, 주말·신정 쉼)
├── requirements.txt                # Python 의존성
├── PRD.md / SETUP.md / CLAUDE.md   # 제품 요구사항 / 최초 설정 가이드 / 작업 규칙
├── CHANGELOG.md                    # 버전별 변경 기록 (불러 쓰는 사람 관점)
├── src/
│   ├── settings.py                 # 데이터 폴더(NEWSLETTER_DATA_DIR)·운영 설정 파일(NEWSLETTER_CONFIG_OVERRIDE) 해석, 설정 읽기·덮어쓰기
│   ├── collect.py                  # Google News RSS 수집 (키워드별 병렬, 포화 분할 검색, 24시간 필터, 주요 매체 필터), 원문 링크·본문·발행시각·잘린 제목 복원
│   ├── dynamic.py                  # 2차 동적 검색 (많이 보도된 사건 핵심어 생성·재검색)
│   ├── coverage.py                 # 국방·특검 주제 누락 점검, 보충 매체(국방일보) 처리
│   ├── curation.py                 # 기사 엄선(선택): 설정 해석, 총량 상한
│   ├── rest_days.py                # 주말·날짜 쉼(선택): 쉬는 요일·날짜 설정 해석, 쉰 날 수, 수집 기간
│   ├── expert_feeds.py             # 해외 국제법 전문 블로그 RSS 수집
│   ├── naver.py                    # 네이버 뉴스 검색 API 수집 (선택 — 키 없으면 건너뜀)
│   ├── schedules.py                # 오늘의 주요 일정 정형 기사 검색
│   ├── dedupe.py                   # 1차 로컬 중복 제거 + 2차 Gemini 본문 기반 중복·과거 기사 필터 + 최종 중복 점검
│   ├── classify.py                 # 3단계 분류 (Claude 경로·Gemini 경로, 재전송·공급자 대체)
│   ├── format_newsletter.py        # 뉴스레터 조판 (고정 링크 포함, 플레인 텍스트)
│   ├── deliver.py                  # 텔레그램 발송 (분할·HTML 진하게 표시·재시도)
│   └── main.py                     # 오케스트레이션 (generate / send / run / paths)
├── scripts/
│   ├── build_site.py               # 정적 웹 아카이브·키워드 검색 색인·RSS 피드 빌더 (pages.yml이 사용)
│   ├── site_assets/                # 링크 공유 미리보기 표지 (og-cover.png, 원본 og-cover.svg)
│   ├── eval_models.py              # AI 모델 비교 실측 (발송·커밋 없음, out/eval/에 보고서)
│   └── release_info.py             # 릴리스 버전 해석·CHANGELOG 본문 추출 (release.yml이 사용)
├── tests/                          # 시험 (python -m pytest tests)
│   ├── test_build_site.py          # 정적 웹 아카이브·RSS 빌더
│   ├── test_recall.py              # 기사 누락 재발 방지
│   ├── test_editor_feedback_1230.py # 사용자 완성본 대조(12-30) 반영: 상한 예외, 매체, 결산 예외, 고정 링크
│   ├── test_stage2_output_limit.py # 2단계 필터: 출력이 65,536토큰을 넘어도 결과를 잃지 않음
│   ├── test_settings.py            # 데이터 폴더·설정 덮어쓰기
│   ├── test_main_paths.py          # paths·send 명령의 위치
│   ├── test_required_keys.py       # 필수 키 조기 확인
│   ├── test_release_info.py        # 릴리스 버전·CHANGELOG
│   ├── test_classify_claude.py     # Claude 분류 경로의 완결되지 않은 응답 처리·재전송
│   ├── test_classify_fallback.py   # 분류 공급자 대체(classify_fallback)
│   ├── test_classify_notice.py     # 분류 모델 대체 경고
│   ├── test_classify_output.py     # 분류 응답 형식(섹션별 기사 id만)
│   ├── test_operating_config.py    # 운영 설정이 실측 조건과 같은지, 불러 쓰는 실행이 타지 않는지
│   ├── test_curation.py            # 기사 엄선: 총량 상한 함수
│   ├── test_curation_prompts.py    # 기사 엄선: 지시문(꺼져 있으면 그대로)
│   ├── test_curation_generate.py   # 기사 엄선: 생성 흐름에서의 총량
│   ├── test_rest_days.py           # 주말·날짜 쉼: 설정 해석, 쉰 날 수, 수집 기간
│   ├── test_rest_days_generate.py  # 주말·날짜 쉼: 쉬는 날은 만들지 않음, 쉰 다음 첫 호의 수집 범위
│   ├── test_rest_days_collect.py   # 주말 쉼: 구글 검색 기간·네이버 쪽 수가 범위를 따름
│   ├── test_rest_days_prompts.py   # 주말 쉼: 지시문의 과거 기사 기준(하루짜리 호는 그대로)
│   ├── test_eval_models.py         # 모델 비교 실측 스크립트 (API 호출 없이)
│   └── test_contract.py            # run.yml의 secrets·inputs 이름 (v1 약속 범위)
├── newsletters/                    # 발송된 뉴스레터 아카이브 (자동 커밋됨)
└── .github/
    ├── actions/newsletter/action.yml  # 생성·커밋·발송 단계 (run.yml이 쓰는 내부 구성)
    └── workflows/
        ├── newsletter.yml          # 이 저장소의 스케줄러 (06:20 KST 1회 실행 — 쉬는 날은 프로그램이 건너뜀, selection-trace 아티팩트 업로드)
        ├── pages.yml               # GitHub Pages 정적 웹 아카이브·RSS 자동 배포
        ├── run.yml                 # 다른 저장소가 버전을 지정해 부르는 진입점 (@v1)
        ├── selftest.yml            # PR 점검 (단위 시험·배치 점검, 키 없음)
        ├── release.yml             # 버전 릴리스 (수동 실행만)
        └── model-eval.yml          # 모델 비교 실측 (수동 실행만, 아티팩트만 남김)
```

## 빠른 시작

두 가지 방법이 있습니다. 같은 뉴스레터를 자기 키로 받아 보려는 경우에는 첫 번째를 권합니다.

### 내 저장소에서 돌리기 (버전 호출)

이 저장소를 복사하지 않고, 자기 GitHub 저장소에서 이 프로그램을 버전을 지정해 불러 돌립니다. 새 버전이 릴리스되면 `@v1`을 따라 다음 실행부터 반영됩니다. API 키는 각자 발급해 자기 저장소 Secrets에 등록하며, 이 저장소에는 어떤 키도 들어 있지 않습니다.

> 최신 버전은 [릴리스 목록](https://github.com/stevelee0119/newsletter_v2/releases)에서, 버전별 변경은 [CHANGELOG.md](CHANGELOG.md)에서 확인합니다.

1. **복사** — [시작용 저장소](https://github.com/stevelee0119/newsletter_v2-starter)에서 **Use this template**으로 자기 저장소를 만듭니다(빈 저장소에 아래 파일 하나를 직접 넣어도 됩니다).
2. **Secrets 등록** — 자기 저장소 Settings → Secrets and variables → Actions에 `GEMINI_API_KEY`(필수)와 필요한 선택 키를 등록합니다. 발급 방법은 [SETUP.md](SETUP.md)에 있습니다.
3. **수동 실행** — Actions 탭 → `daily-newsletter` → **Run workflow**로 한 번 돌려 확인합니다. 이후 매일 06:20 KST에 자동으로 돕니다.

저장소 모습과 실행 파일:

```
내 저장소
├── .github/workflows/newsletter.yml   ← 아래 파일 (필수, 이것 하나)
├── config.yaml                        ← 선택: 바꾸고 싶은 항목만
└── newsletters/                       ← 내 발송본이 매일 쌓임 (자동 생성)
```

```yaml
name: daily-newsletter
on:
  schedule:
    - cron: "20 21 * * *"   # 매일 06:20 KST
  workflow_dispatch:
permissions:
  contents: write
jobs:
  newsletter:
    uses: stevelee0119/newsletter_v2/.github/workflows/run.yml@v1
    secrets:
      GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
      TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
      TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
      NAVER_CLIENT_ID: ${{ secrets.NAVER_CLIENT_ID }}
      NAVER_CLIENT_SECRET: ${{ secrets.NAVER_CLIENT_SECRET }}
```

- **설정 바꾸기**: 저장소 최상위에 `config.yaml`을 두면 거기 적은 **최상위 키만** 기본 설정([`config.yaml`](config.yaml)) 대신 쓰입니다. 파일이 없으면 기본 설정 그대로 돕니다. 최상위 키 단위로 통째로 바뀌므로, `keywords`처럼 안에 항목이 여럿인 키는 쓰려는 내용 전체를 적어야 합니다(적지 않은 분야는 검색하지 않습니다).

  ```yaml
  lookback_hours: 12        # 이 값만 바뀌고 나머지는 기본 설정을 따름
  keywords:                 # keywords 전체를 대신함
    defense: [국방부, 군사법원]
    law: [대법원, 헌법재판소]
  ```

- **버전 고정**: `@v1`은 최신 v1.x를 따라갑니다. 바뀌지 않게 하려면 `@v1.0.0`처럼 정확한 버전이나 커밋 SHA를 적습니다. 고정되는 것은 이 저장소의 코드입니다. 파이썬 의존성(`requirements.txt`의 버전 범위 안에서 실행할 때마다 새로 설치)과 GitHub 공식 액션(`actions/checkout` 등)은 실행 시점의 버전을 받으므로 고정 대상이 아닙니다.
- **비용은 각자 부담**: GitHub Actions는 공개 저장소면 무료이고, 비공개 저장소는 무료 분량(월 2,000분) 한도가 있습니다. Gemini API 비용은 아래 [비용](#비용) 절을 보세요 — 기본 설정(3단계 Gemini 4 Neon) 기준 가장 최근 기록은 실행당 약 $1.8이고 후보 기사 수에 따라 달라집니다.
- **키가 전달되는 곳**: 등록한 키는 매 실행마다 이 저장소에서 내려받은 프로그램에 전달됩니다. 이 저장소의 운영자를 신뢰하는 구조입니다. 정확한 버전이나 커밋 SHA로 고정하면 이 저장소의 코드가 바뀌어도 따라가지 않지만, 키는 그때 설치되는 파이썬 의존성도 볼 수 있다는 점은 그대로입니다.
- 편집 기준(키워드·매체 목록·분류 기준·AI 모델)은 v1 안에서도 계속 바뀝니다. 덮어쓰지 않은 항목은 이 저장소의 기준을 따라옵니다. 보증 없이 제공됩니다([라이선스](#라이선스)).

### 이 저장소를 직접 운영하거나 로컬에서 실행하기

```bash
git clone https://github.com/stevelee0119/newsletter_v2.git
cd newsletter_v2
pip install -r requirements.txt
```

자동 발송을 위해서는 GitHub Secrets 등록 등 최초 설정이 필요합니다 — **[SETUP.md](SETUP.md)** 를 순서대로 따라 하시면 됩니다 (Gemini API 키 → 텔레그램 봇 생성 → Anthropic API 키(이 저장소 운영의 3단계 분류·측정 스크립트용) → (선택) 네이버 검색 API 키 — NAVER API HUB).

로컬에서 1회 실행해 결과를 확인하려면:

```bash
export GEMINI_API_KEY=...                            # 필수 (2단계 필터 + 기본 설정의 3단계 Neon 분류)
export TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=...   # 선택 (없으면 발송 건너뜀)
python -m src.main run
```

- 로컬 실행은 기본 설정(3단계 Gemini 4 Neon)으로 돕니다. 운영과 같은 설정(Claude Opus 5.6)으로 돌리려면 `ANTHROPIC_API_KEY`와 `NEWSLETTER_CONFIG_OVERRIDE=config.operating.yaml`을 함께 지정합니다.
- 환경변수 `NEWSLETTER_DATA_DIR`에 폴더를 지정하면 발송본(`newsletters/`)과 산출물(`out/`)을 그 폴더에 두고, 그 폴더의 `config.yaml`(선택)에 적은 최상위 키만 기본 설정 위에 덮어씁니다. 지정하지 않으면 이 저장소 폴더를 씁니다. 없는 폴더를 지정하면 만들지 않고 오류로 끝납니다.
- 환경변수 `NEWSLETTER_CONFIG_OVERRIDE`에 덮어쓰기 파일을 지정하면(상대 경로는 이 저장소 폴더 기준) 그 파일의 최상위 키를 기본 설정 위에 덮어씁니다. 순서는 기본 설정 ← 이 파일 ← 데이터 폴더의 `config.yaml`입니다. 이 저장소의 매일 발송(`newsletter.yml`)만 `config.operating.yaml`을 지정합니다.
- `python -m src.main paths`는 지금 쓰는 설정·발송본·산출물 위치와 덮어쓴 설정 키를 JSON 한 줄로 보여 줍니다(파일 생성·발송 없음).

## 설정 변경

모든 설정의 기본값은 [`config.yaml`](config.yaml)에 있습니다. 이 프로그램을 불러 쓰는 저장소는 자기 `config.yaml`에 바꿀 최상위 키만 적습니다([내 저장소에서 돌리기](#내-저장소에서-돌리기-버전-호출)). 이 저장소의 매일 발송은 [`config.operating.yaml`](config.operating.yaml)에 적은 키(3단계 분류 모델)만 기본값 위에 덮어씁니다.

| 항목 | 설명 |
|---|---|
| `model` | `classify_provider: anthropic`일 때 분류에 쓰는 Claude 모델 (기본 `claude-sonnet-5-5`·사고 끔, 이 저장소 운영 `claude-opus-5-6`) |
| `classify_thinking` / `classify_effort` / `classify_max_tokens` | (선택) Claude 분류 사고 설정. 미지정 시 사고 끔·모델 기본 effort·출력 한도 8000. `adaptive`로 켜면 사고 토큰도 출력 한도에 포함되므로 한도를 함께 올릴 것. 이 저장소 운영은 `adaptive` / `high` / `64000` |
| `classify_provider` / `gemini_classify_model` / `gemini_classify_thinking_level` | 3단계 분류 공급자. 기본 `gemini` + `gemini-4-neon` + `MEDIUM`(2026-12-12 실측 후 전환). `anthropic`이면 `model`(Claude) 사용 — 이 저장소 운영은 `anthropic`(2026-12-25 실측 후 사용자 결정) |
| `classify_fallback` / `gemini_classify_attempts` | 기본 `false` / `3` — Neon이 429·5xx·응답 이상이면 같은 모델로 최대 3회(15초·30초 간격) 시도하고, 그래도 실패하면 다른 공급자로 대체하지 않고 워크플로를 실패시켜 GitHub 알림으로 드러냄. `true`면 주 공급자가 실패할 때 다른 공급자로 대체(`gemini` → Claude `model`, `anthropic` → Gemini `gemini_classify_*`). 이 저장소 운영은 `true`(Claude 실패 시 Neon) |
| `claude_classify_attempts` / `claude_classify_retry_delay` | (선택) Claude 분류가 끊긴 응답·일시 오류로 실패했을 때 같은 모델로 보내는 총 횟수와 첫 대기(초, 이후 2배). 기본 `1`(다시 보내지 않음) / `15`. 이 저장소 운영은 `2` |
| `gemini_content_filter` | (선택) `false`이면 2단계 Gemini 콘텐츠 필터를 생략(3단계가 같은 판단 수행). 기본 `true` |
| `final_duplicate_check` | (선택) 분류 뒤 선정 기사만 Gemini로 다시 확인해 섹션을 달리한 같은 사건 기사를 뺀다(기본 `true`, 키 없으면 건너뜀) |
| `gemini_model` | 2단계 콘텐츠 필터에 사용할 Gemini 모델 (현재 `gemini-4-hydrogen` — 2026-12-12 flash에서 전환, 최근 기사를 과거로 잘못 빼는 오판 감소. `GEMINI_API_KEY` 미설정 시 건너뜀). 실행 로그에 토큰 사용량(in/out/thinking)을 남김 |
| `lookback_hours` | 수집 시효 — 발송 시각 기준 몇 시간 이내 기사만 포함 (기본 24). 24를 넘기면 구글 검색 기간·네이버 쪽 수·분류 지시문의 기간도 따라갑니다 |
| `rest_weekdays` | 내지 않는 요일 목록(0=월 … 6=일, 기본 `[]` = 매일 발행). 그날은 생성·발송하지 않고, 쉰 다음 첫 호가 쉰 날 수만큼 수집 시효를 넓혀(하루당 24시간) 그 몫까지 싣습니다. 예: `[5, 6]`이면 토·일 쉼, 월요일 호 = 72시간 |
| `rest_dates` | 내지 않는 날짜 목록(YYYY-MM-DD, 기본 `[]`). 요일 쉼과 같은 방식으로 건너뛰고 다음 호가 그 몫까지 싣습니다. 예: `["2027-01-01"]`이고 토·일도 쉬면 1월 4일 월요일 호 = 96시간 |
| `freshness_drop_unverified` | 원문·URL 어디서도 발행일을 확인 못 한 기사(날짜 표기 없는 매체 등) 제외 — 분류 전부터 적용 (기본 `true`, `false`면 통과) |
| `history_dedupe_days` | 최근 N일 발송본에 실린 URL 재수록 금지 (기본 7, 0이면 끔) |
| `history_context_days` | 최근 N일 발송본 기사 제목을 분류에 넘겨 새 진전 없는 같은 사건 재보도 제외 (기본 2, 0이면 끔) |
| `keywords` | 카테고리별 검색 키워드 목록 |
| `split_saturated_queries` | 결과가 100건 상한에 걸린 키워드를 날짜별로 나눠 재검색 (기본 `true`) |
| `dynamic_search` | 2차 동적 검색 — 많이 보도된 사건의 핵심어로 재검색(`enabled`, `top_clusters`, `max_queries`, `min_coverage`) |
| `naver_search` | 네이버 뉴스 검색 API 사용 여부·키워드당 최대 쪽 수·연속 실패 차단 횟수(`max_consecutive_failures`, 기본 8 — 넘으면 남은 키워드를 건너뜀) (키가 없으면 자동 건너뜀) |
| `candidate_limits` | 1차 중복 제거 후 다음 단계에 넘길 카테고리별 후보 상한 (보도 매체 수 + 단독 + 제목 분야 어휘 점수 순) |
| `candidate_limit_exempt_media` | 후보 상한을 적용하지 않는 매체 (기본 `[법률신문]`, `[]`이면 모든 매체에 상한 적용) |
| `priority_title_terms` | 후보 우선순위와 보조 매체 판정에 쓰는 추가 제목 어휘 |
| `supplement_media` | 군 관련 제목일 때만 받는 지역지 |
| `coverage_audit` | 국방·특검 주제 누락 점검 사용 여부·점검 규모·최대 추가 기사 수 |
| `fallback_media` | 국방 기사가 부족할 때만 싣는 매체(국방일보)와 기준 건수 |
| `pinned_links` | 섹션 안 고정 링크(기본: 판사회의 캘린더, 이 저장소 발송본: 특검 관련 군인 재판현황). 제목의 `{today}`는 발행일로 바뀜 |
| `expert_feeds` | 해외 국제법 전문 블로그 RSS 목록 (비우면 끔) |
| `dedupe_threshold` | 제목 편집거리 유사도 임계값 (rapidfuzz, 0~100) |
| `dedupe_overlap_threshold` / `dedupe_min_shared_tokens` | 핵심어 겹침 비율 기반 보조 중복 판단 |
| `dedupe_distinctive_idf` / `dedupe_distinctive_max_df` | 드문 단어 공유를 중복으로 볼지 판단하는 신호 — 오병합이 많아 현재 꺼 둠(`max_df: 0`) |
| `section_limits` | 뉴스레터 섹션별 최대 기사 수 — 비우면(`{}`, 기본) 정원 없이 기준을 통과한 기사를 모두 실음 |
| `curation` | (선택) 기사 엄선. `enabled: true`면 주요·관심 뉴스만 고르고 같은 쟁점은 핵심 진전 1~2건만 남김. `total_limit`은 특검~판결 섹션 총 기사 수 상한(전문 블로그 글 포함, 켜고 적지 않으면 60, `0`이면 상한 없음). 기본 `false` / `60`, 이 저장소 운영은 `true` / `60` — 운영은 `coverage_audit`의 최대 추가 기사 수도 5로 줄임 |
| `major_media_only` | `true`면 `media_rank`에 있는 주요 매체 기사만 수집 |
| `media_rank` | 주요 매체 허용 목록 겸 언론사 우선순위 (중복 기사 대표 선정 기준) |
| `media_aliases` / `media_domains` / `media_short` | 출처 표기 별칭 / 매체 도메인 / 뉴스레터 표기 약칭 |
| `source_blocklist` | 수집에서 제외할 언론사 (`major_media_only: false`일 때) |
| `schedules` | 오늘의 주요 일정 기사 목록(검색어·제목 형식·매체·요일·언론사 RSS) |
| `fixed_links` | 뉴스레터 말미에 고정으로 붙는 링크 |

실행 시각은 [`.github/workflows/newsletter.yml`](.github/workflows/newsletter.yml)의 cron으로 조정합니다. 당일분을 텔레그램으로 다시 보내려면 수동 실행에서 `force=false`, `resend=true`를 고릅니다. 쉬는 날(이 저장소는 토·일과 2027년 신정)에 한 번 내려면 수동 실행에서 `run_on_rest_day`를 켭니다 — 그날 낸 몫은 다음 발행일 호에 다시 싣지 않습니다. 평소 발행 시각(06:20경)에 가깝게 돌리세요: 수집 기간은 실행 시각에서 거꾸로 세므로, 늦게 돌린 만큼 쉰 기간 앞부분의 기사가 어느 호에도 실리지 않습니다(로그에 경고가 남습니다).

## 발송 채널

| 채널 | 내용 | 필요 Secrets |
|---|---|---|
| 텔레그램 | 전문 (4,000자 이내 기사·섹션 경계 단위 분할, HTML 진하게 표시, 청크별 자동 재시도) | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` |

## 비용

- **인프라**: GitHub Actions — 공개 저장소는 무료 무제한, 비공개 저장소는 월 2,000분 무료
- **Claude API**(이 저장소 운영의 3단계 분류, Opus 5.6): 실행당 약 $1.04, 월 약 $31 — 2026-12-25 실측(run 51778801089) 3회 평균, 후보 375건 기준. 일시 오류로 다시 보낸 날은 최대 2배. 운영자의 Claude Max 요금제 월 API 크레딧으로 충당하는 것을 전제로 합니다([SETUP.md](SETUP.md) 참고). 불러 쓰는 실행은 기본 설정이 Gemini라 Claude 비용이 없습니다
- **Gemini API**(필수): 보조 단계(2단계 hydrogen 약 $0.72 + 주제 누락 점검 약 $0.22) 실행당 약 $0.93, 월 약 $28 — 운영 실행 51670376175(2026-12-24) 로그의 토큰 수 기준이며, 2차 동적 검색어·최종 중복 점검은 토큰이 로그에 남지 않아 빠져 있습니다. **기본 설정(3단계도 Gemini 4 Neon)으로 돌리면** 같은 실행 기준 Neon 약 $0.89가 더해져 실행당 약 $1.8, 월 약 $55입니다. 후보 기사 수에 따라 달라지고, 유료 결제(자동 충전)를 전제로 합니다. 이전 문서의 '실행당 약 $0.50'(2026-12-12 실측)은 후보가 137건이던 때의 값입니다
- **후보 상한 확대(2026-12-30) 뒤 추정**: 2단계 입력이 하루 674건 → 907건(12-30 기록 기준)으로 늘어 위 금액보다 실행당 약 $0.56이 더 듭니다. 이 저장소 운영은 실행당 약 $2.4, 월 약 $52(평일 22일), 기본 설정으로 돌리면 실행당 약 $2.4입니다. 이전 규모로 돌리려면 `candidate_limits`의 `law`를 220으로, `candidate_limit_exempt_media`를 `[]`로 적습니다
- **네이버 뉴스 검색 API**(선택, NAVER API HUB): 현재 무료(하루 25,000회 한도, 실행당 약 180~880회 — 키워드 171개·동적 검색어 최대 10개 × 최대 5쪽 + 일정 검색). 사용량이 일정량을 넘으면 과금될 수 있어 콘솔에서 일별 한도 설정 권장
- **모델 비교 측정**(`model-eval`, 수동 실행): 2026-12-25 실측 1회에 Claude 약 $12 + Gemini 약 $3

## 문서

- **[PRD.md](PRD.md)** — 제품 요구사항 문서 (설계 근거, 아키텍처, 제약사항)
- **[SETUP.md](SETUP.md)** — 최초 설정 가이드 (불러 쓰기·직접 운영, Gemini·텔레그램·GitHub Secrets)
- **[CLAUDE.md](CLAUDE.md)** — 저장소 작업 규칙 (문서 동기화·검증·릴리스 원칙 등)
- **[CHANGELOG.md](CHANGELOG.md)** — 버전별 변경 기록과 v1 동안 바꾸지 않는 범위
- **[config.yaml](config.yaml)** — 키워드·섹션·언론사 순위 설정
- **[웹 아카이브](https://stevelee0119.github.io/newsletter_v2/)** ([RSS 구독 안내](https://stevelee0119.github.io/newsletter_v2/rss.html) · [feed.xml](https://stevelee0119.github.io/newsletter_v2/feed.xml)) · **[newsletters/](newsletters/)** — 발송된 뉴스레터 아카이브

## 라이선스

이 저장소의 코드는 [Apache License 2.0](LICENSE)으로 배포합니다. `newsletters/`에 실린 기사 제목과 링크는 각 언론사의 저작물이며 이 라이선스의 대상이 아닙니다.

---

## 관련 프로젝트

같은 분야(국방·법무 실무 자동화)의 공개 도구입니다.

- [ACASia_LAW](https://github.com/stevelee0119/ACASia_LAW) — AI가 지어낸 판례·법령 인용과 문서 내 모순을 검증하는 법률 서면 검증 도구
- [Collecting_resources](https://github.com/stevelee0119/Collecting_resources) — 공공·학술 공개자료를 매일 수집·요약하는 리서치 자동화
- [translatepdf_v2](https://github.com/stevelee0119/translatepdf_v2) — 영문 PDF를 한글(hwpx)·Word로 변환·번역하는 데스크톱 앱
- [hangul_decoder](https://github.com/stevelee0119/hangul_decoder) — 본인 권한 한글(.hwp/.hwpx) 문서의 분실 열기암호 복구 도구
