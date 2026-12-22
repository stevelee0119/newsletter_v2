# 설치 가이드 (최초 1회 설정)

이 문서의 설정을 마치면 매일 06:20 KST에 실행을 시작해 생성 완료 즉시 텔레그램으로 뉴스레터가 자동 발송됩니다.
설정 후에는 **PC를 켜둘 필요가 없습니다** (GitHub Actions가 클라우드에서 실행).

## 0. 준비물

- 이 GitHub 저장소 (가능하면 **Public** 권장 — Actions 무료 무제한. Private이면 무료 2,000분/월 한도)
- Gemini API 키 (https://aistudio.google.com/apikey, 유료 결제 설정)
- 텔레그램 계정

---

## 1. Gemini API 키 (필수)

2단계 콘텐츠 필터(`gemini-4-hydrogen`)와 3단계 분류(`gemini-4-neon`)가 모두 이 키를 씁니다. 미설정이면 2단계는 건너뛰지만 3단계 분류가 실패해 **워크플로가 실패로 끝나고 발송되지 않습니다**(Claude 대체 경로 없음, `classify_fallback: false`).

> 유료 결제(자동 충전)를 켜 두세요. 실행당 약 $0.50이 듭니다. 크레딧이 떨어지면 HTTP 402로 실패합니다.

1. https://aistudio.google.com/apikey 접속 → Google 계정으로 로그인
2. **"Create API key"** → **"Create API key in new project"** 선택(기존 프로젝트를 선택하면 무료 할당량이 `0`으로 나올 수 있습니다)
3. 생성된 키(`AIza...`로 시작) 복사
4. Secrets 등록: `GEMINI_API_KEY`

> **재실행해도 429(RESOURCE_EXHAUSTED, quota_limit_value: 0) 오류가 계속 난다면**: 새 프로젝트로도
> 해결되지 않는 계정 차원의 문제일 수 있습니다. 아래를 확인하세요.
> - [console.cloud.google.com/billing](https://console.cloud.google.com/billing)에서 해당 프로젝트에
>   **결제 계정이 연결되어 있는지** 확인 (무료 한도 내 사용은 과금되지 않습니다 — 최근 정책상 결제
>   계정 연결 자체가 무료 할당량 부여 조건인 경우가 있습니다)
> - **Google Workspace(회사/조직) 계정**이라면 관리자가 Generative Language API 사용을 막아뒀을 수
>   있습니다 — 이 경우 개인 Gmail 계정으로 새로 키를 발급하세요

---

## 2. 텔레그램 봇 설정

1. 텔레그램에서 **@BotFather** 검색 → `/newbot` → 봇 이름/아이디 지정 → **봇 토큰** 복사
2. 만든 봇에게 아무 메시지나 1개 전송 (대화 시작)
3. 브라우저에서 `https://api.telegram.org/bot<봇토큰>/getUpdates` 접속
   → `"chat":{"id": 123456789, ...}` 의 숫자가 **chat_id**
4. Secrets 등록:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`

---

## 3. Anthropic API 키 (선택)

운영 발송에는 쓰지 않습니다. 모델 비교 측정(`model-eval` 워크플로)과 `classify_provider: anthropic`으로 되돌릴 때만 필요합니다.

1. https://platform.claude.com → API Keys → 키 생성
2. 저장소 → Settings → Secrets and variables → Actions → **New repository secret**
   - Name: `ANTHROPIC_API_KEY`, Value: 발급받은 키

---

## 3-1. 네이버 검색 API 키 (선택, 2026-12-18)

구글 뉴스 RSS는 검색어당 100건(관련도순)만 주고, 일부 기사(법률신문 평석·국방일보·일부 단독)와 뉴시스 일정 기사를 색인하지 않습니다. 네이버 뉴스 검색 API(NAVER API HUB)를 연결하면 같은 키워드를 최신순으로 키워드당 최대 500건까지 더 훑고, 네이버 제휴 매체 기사는 `n.news.naver.com` 링크로 싣습니다. 키가 없으면 이 단계만 건너뛰고 나머지는 그대로 동작합니다. 현재 무료(하루 25,000회·월 775,000회 한도, 실행당 약 180~880회).

> **2026-12-19 변경**: 네이버 개발자센터(developers.naver.com)의 검색 API는 2026-07-31부터 신규 신청이 막혔고(기존 키는 2027-06-30까지만 동작), 네이버 클라우드 플랫폼의 **NAVER API HUB**로 옮겨졌습니다 — 공지 https://developers.naver.com/notice/article/32530 , 이관 안내 https://guide.ncloud-docs.com/docs/apihub-migration . 이 저장소는 API HUB 주소(`https://naverapihub.apigw.ntruss.com/search/v1/news`)와 헤더(`X-NCP-APIGW-API-KEY-ID`/`X-NCP-APIGW-API-KEY`)를 씁니다. 개발자센터 키는 넣어도 동작하지 않습니다.

1. 네이버 클라우드 플랫폼(https://www.ncloud.com) 가입·로그인 후 콘솔 접속
2. 콘솔 **Menu → All Services → Application Services → NAVER API HUB → Subscription → [서비스 이용 신청]** → 약관·개인정보 제3자 제공 동의 → [확인]
3. **Application → [Application 등록]** → API 선택에서 **NAVER 검색 > 뉴스** 선택 → [다음] → Application 이름(영문·숫자·`-`, 20자 이내) 입력 → [완료]
4. Application 목록의 **[인증 정보]** 에서 **Client ID**(X-NCP-APIGW-API-KEY-ID)·**Client Secret**(X-NCP-APIGW-API-KEY) 복사 — 채팅·코드에 붙여넣지 말 것
5. (권장) 같은 목록의 **[한도 및 알림]** 에서 일별 한도(예: 2,000회)를 걸어 둡니다. 실행당 사용량은 약 180~880회이고, 일정 사용량을 넘으면 요금이 부과될 수 있습니다(가이드 https://guide.ncloud-docs.com/docs/apihub-application )
6. 저장소 → Settings → Secrets and variables → Actions → **New repository secret**
   - `NAVER_CLIENT_ID` ← Client ID, `NAVER_CLIENT_SECRET` ← Client Secret
7. 확인: 다음 실행 로그에 `네이버 뉴스 검색: N건`이 찍히면 정상. `네이버 API 키 없음`이면 Secret 이름을, `네이버 검색 실패 (…): 401`·`403`이면 키 값과 Application에 '뉴스' API가 들어 있는지를 확인합니다

---

## 4. 동작 확인

1. 저장소 → **Actions** 탭 → `daily-newsletter` → **Run workflow** (수동 실행)
2. 실행 로그에서 수집→분류(`분류 완료 (Gemini gemini-4-neon ...)`)→발송 확인, 텔레그램 수신 확인
3. `newsletters/` 폴더에 당일 아카이브가 커밋되었는지 확인

> 수동 실행(`Run workflow`)은 대기 없이 생성 완료 즉시 발송됩니다.

**AI 모델 비교 실측(발송 없음)**: `model-eval` 워크플로는 새 Secret 없이 `ANTHROPIC_API_KEY`·`GEMINI_API_KEY`만 써서 여러 모델 조건을 같은 후보로 비교하고, 결과를 실행 페이지의 아티팩트 `model-eval-report`(`report.md`·`report.json`·조건별 조판본)로 남깁니다. 발송·커밋은 하지 않습니다. 1회 실행에 API 비용이 수 달러 듭니다(심사 모델 호출 포함). Gemini 분류가 실제로 호출되지 않으면(키·SDK·API 오류) 사전 점검이나 심사 직전 단계에서 실행이 실패로 끝나고 `aborted.txt`에 원인이 남습니다 — 이 경우 결과를 쓰지 말고 원인을 고친 뒤 다시 실행합니다.

---

**조간 1면 톱만 확인(발송 없음)**: 새 Secret이나 외부 계정 없이 네이버 뉴스 공개 페이지만 읽습니다. 로컬이나 러너에서 `python -m src.main frontpage`를 실행하면 1면 톱 섹션만 화면에 찍고 파일 생성·발송은 하지 않습니다. 신문이 "확인 못 함"으로 나오면 실행 로그의 `1면 출처 HTTP …`/`요청 실패` 줄로 원인을 봅니다(네이버 페이지 구조가 바뀐 경우 `src/frontpage.py`의 정규식 갱신 필요).

---

## 5. 운영 스케줄

| 시각 (KST) | 동작 |
|---|---|
| 06:20 | GitHub Actions 트리거 (GitHub Actions `schedule` 이벤트 자체가 수십 분~수 시간 지연될 수 있음 — 그만큼 늦게 시작될 수 있는 구조적 한계) |
| (실제 시작 시각 기준) | 수집(24시간 이내 기사만)·중복제거·분류·조판, 아카이브 커밋 → 완료 즉시 텔레그램 전문 발송(대기 없음) |

## 6. 설정 변경

- **키워드/섹션 분량/언론사 순위**: `config.yaml`
- **실을 매체**: `major_media_only: true`면 `media_rank`에 있는 매체만 수집합니다. 매체를 더하려면 `media_rank`에 이름을 넣고, 구글 출처 표기가 다르면 `media_aliases`에, 네이버 결과까지 받으려면 `media_domains`에 도메인을 넣습니다. 실행 로그의 `주요 매체 외 기사 제외: … (상위: …)` 줄에서 빠진 매체를 확인할 수 있습니다
- **판사회의 캘린더 고정 해제**: `config.yaml`의 `pinned_links`에서 항목을 지우거나 `until: "YYYY-MM-DD"`(그날까지 실음)를 넣습니다
- **국방일보 기준·주제 점검**: `fallback_media.min_defense`(보충 기준 건수), `coverage_audit.max_additions`(보탤 최대 기사 수)
- **지역지·해외 블로그**: 군 관련 기사만 받을 지역지는 `supplement_media`(+`media_domains`), 해외 국제법 블로그는 `expert_feeds`에 더합니다
- **기사가 왜 빠졌는지 확인**: GitHub Actions 실행 화면의 아티팩트 `selection-trace`를 내려받아 `trace.json`에서 제목을 찾으면 `stage`에 도달 단계(후보 상한 초과·2단계 중복·과거 제외·3단계 분류 탈락·수록 등)가 나옵니다. 파일에 없으면 매체 제외 또는 미수집, 국방일보 보충분입니다
- **오늘의 주요 일정**: `config.yaml`의 `schedules`(매체가 제목 형식을 바꾸면 `title` 정규식을 고침). 실행 로그 `일정 기사 확인 못 함: …`은 대개 생성 시각이 일정 기사 게재(05:00~06:00)보다 이른 경우입니다
- **수집 시효**: `config.yaml`의 `lookback_hours` (기본 24)
- **과거 기사 유입 대응**: `freshness_drop_unverified`(기본 `true` — 발행일 표기가 없는 매체 기사는 분류 전부터 제외). 정상 기사가 너무 많이 빠지면 실행 로그의 `발행일 확인 불가로 제외` 줄로 매체를 확인해 `src/collect.py`의 `_META_DATE_PATTERNS`/`_BYLINE_DATE_RE`에 그 매체의 발행일 표기를 추가하거나, 임시로 `false`. 과거 기사가 섞이면 로그의 `발행일 재검증에서 제외` 줄이 없는지 확인 후 해당 원문 페이지의 발행일 표기 형식을 패턴에 추가
- **재수록 금지 기간**: `history_dedupe_days` (기본 7, 0이면 끔)
- **실행 시각**: `.github/workflows/newsletter.yml`의 cron
- **당일분 재발송**: 수동 `Run workflow`에서 `force=false`, `resend=true`로 실행하면 기존 당일 아카이브를 텔레그램으로 다시 보냄
- **모델**: 3단계 분류는 `config.yaml`의 `classify_provider`(`gemini`)·`gemini_classify_model`(`gemini-4-neon`)·`gemini_classify_thinking_level`(`MEDIUM`), 2단계는 `gemini_model`. Claude로 되돌리려면 `classify_provider: anthropic`(이때 `model`과 `ANTHROPIC_API_KEY` 사용)
- **중복 판단 민감도**: `config.yaml`의 `dedupe_threshold` / `dedupe_overlap_threshold` / `dedupe_distinctive_idf`·`dedupe_distinctive_max_df`(0 = 드문 단어 신호 끔 — 큰 배치에서 오병합이 많아 꺼 둠)
- **후보 규모(비용)**: `candidate_limits`(합계 약 695). 줄이면 비용이 줄고 수작업본 재현율도 떨어집니다(PRD §3.3 실측)

## 7. 로컬 테스트

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=...                                 # 필수 (2단계 필터 + 3단계 분류)
export TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=...        # 선택 (없으면 발송 건너뜀)
export NAVER_CLIENT_ID=... NAVER_CLIENT_SECRET=...         # 선택 (없으면 네이버 검색 건너뜀)
python -m src.main run
```
