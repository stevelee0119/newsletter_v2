# 설치 가이드 (최초 1회 설정)

이 문서의 설정을 마치면 매일 06:20 KST에 실행을 시작해 생성 완료 즉시 텔레그램으로 뉴스레터가 자동 발송됩니다.
설정 후에는 **PC를 켜둘 필요가 없습니다** (GitHub Actions가 클라우드에서 실행).

경로는 두 가지입니다.

- **A. 내 저장소에서 불러 쓰기 (권장)** — 자기 저장소에 실행 파일 하나만 두고, 이 프로그램을 버전을 지정해 불러 돌립니다. 프로그램 코드는 복사하지 않습니다.
- **B. 이 저장소를 직접 운영하기** — 이 저장소(또는 그 복제본)의 코드와 워크플로를 직접 관리합니다. 아래 §0~§7이 이 경우의 절차입니다.

**키 발급 절(§1~§3-1)은 A·B 공통입니다.** 어느 경로든 Secrets는 워크플로가 도는 **자기 저장소**에 등록합니다.

---

## A. 내 저장소에서 불러 쓰기 (권장)

> 최신 버전은 [릴리스 목록](https://github.com/stevelee0119/newsletter_v2/releases)에서, 버전별 변경은 [CHANGELOG.md](CHANGELOG.md)에서 확인합니다.

**준비물**: GitHub 계정, Gemini API 키(필수, 유료 결제 설정 — §1), 텔레그램 봇(받아 보려면 — §2). 네이버 검색 API 키(§3-1)는 선택입니다.

1. **저장소 만들기** — [시작용 저장소](https://github.com/stevelee0119/newsletter_v2-starter)에서 **Use this template → Create a new repository**. 공개 저장소면 Actions가 무료이고, 비공개 저장소는 무료 분량(월 2,000분) 한도가 있습니다. 시작용 저장소를 쓰지 않으려면 빈 저장소에 `.github/workflows/newsletter.yml` 하나를 직접 넣습니다(내용은 [README](README.md#내-저장소에서-돌리기-버전-호출)).
2. **Secrets 등록** — 만든 저장소 → Settings → Secrets and variables → Actions → **New repository secret**. 이름은 아래와 같아야 합니다.

   | Secret | 필수 | 없으면 |
   |---|---|---|
   | `GEMINI_API_KEY` | ✅ | 수집을 시작하기 전에 오류로 끝납니다 |
   | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | 선택 | 발송을 건너뜁니다(발송본은 `newsletters/`에 쌓임) |
   | `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` | 선택 | 네이버 검색을 건너뜁니다 |

   분류를 Claude로 돌리려면(`classify_provider: anthropic`) `ANTHROPIC_API_KEY`를 등록하고, 실행 파일의 `secrets:`에 `ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}` 한 줄을 더합니다. `classify_fallback: true`도 함께 적으면 Claude가 실패했을 때 Gemini 분류(`gemini_classify_*`)로 대체해 발송이 막히지 않습니다(대체되면 실행 페이지에 `분류 모델 대체` 경고가 뜹니다).
3. **수동 실행으로 확인** — Actions 탭 → `daily-newsletter` → **Run workflow**. 로그에 `데이터 폴더: …` 줄과 `분류 완료 (Gemini …)`가 보이고, 저장소에 `newsletters/YYYY-MM-DD.md` 커밋이 생기면 정상입니다. 텔레그램을 등록했다면 수신도 확인합니다. 이후 매일 06:20 KST에 자동으로 돕니다(수동 실행은 당일분이 있어도 다시 생성합니다).

**설정 바꾸기**: 저장소 최상위에 `config.yaml`을 만들고 바꿀 **최상위 키만** 적습니다. 적지 않은 키는 [기본 설정](config.yaml)을 따릅니다. 최상위 키 단위로 통째로 바뀌므로 `keywords`·`media_rank`처럼 안에 항목이 여럿인 키는 쓰려는 내용 전체를 적어야 합니다. 키 이름을 잘못 적으면 실행 로그에 `프로그램이 모르는 설정 키` 경고가 남습니다. 각 키의 뜻은 §6과 [README 설정표](README.md#설정-변경)에 있습니다.

**버전 고정**: 실행 파일의 `uses: …/run.yml@v1`에서 `@v1`은 최신 v1.x를 따라갑니다. `@v1.0.0`이나 커밋 SHA로 바꾸면 이 저장소의 코드는 그 버전으로 고정됩니다. 고정되는 것은 이 저장소의 코드입니다. 파이썬 의존성(`requirements.txt`의 버전 범위 안에서 실행할 때마다 새로 설치)과 GitHub 공식 액션(`actions/checkout` 등)은 실행 시점의 버전을 받으므로 고정 대상이 아닙니다. 버전별 변경과 v1 동안 바뀌지 않는 범위는 [CHANGELOG.md](CHANGELOG.md)에 있습니다.

**알아 둘 점**

- 비용은 각자 부담입니다. Gemini 비용은 [README 비용 절](README.md#비용)을 보세요(가장 최근 추정: 기본 설정 실행당 약 $2.4 안팎, 후보 수에 따라 달라짐).
- 등록한 키는 매 실행마다 이 저장소(`stevelee0119/newsletter_v2`)에서 내려받은 프로그램에 전달됩니다. 운영자를 신뢰하는 구조입니다. 버전을 고정하면 이 저장소의 코드가 바뀌어도 따라가지 않지만, 키는 그때 설치되는 파이썬 의존성도 볼 수 있다는 점은 그대로입니다.
- 운영자가 새 선택 연동을 추가하면, 그것을 쓰려는 경우 실행 파일의 `secrets:`에 한 줄을 더해야 합니다(더하지 않으면 그 단계만 건너뜁니다).

**문제 해결 (불러 쓰기)**

- **`GEMINI_API_KEY가 없습니다 — 수집을 시작하지 않고 중단합니다`**: Secret을 등록하지 않았거나 이름이 다르거나, 실행 파일의 `secrets:`에서 넘기지 않은 경우입니다.
- **권한 오류로 실행이 시작되지 않거나 발송본 푸시가 거부됨**: 실행 파일에 `permissions: contents: write`가 있는지 확인합니다. 불려 간 워크플로는 부르는 쪽이 준 권한을 넘을 수 없습니다.
- **발송본 커밋이 거부됨**: 기본 브랜치에 PR 필수 같은 보호 규칙이 있으면 워크플로가 직접 푸시하지 못합니다. 이 저장소에는 그런 규칙을 두지 않거나 워크플로를 예외로 둡니다.
- **`run.yml@v1`을 찾지 못한다는 오류**: 버전 표기가 틀린 경우입니다. [릴리스 목록](https://github.com/stevelee0119/newsletter_v2/releases)의 태그를 확인합니다.
- **`config.yaml: YAML 형식 오류`** 또는 **`최상위가 '키: 값' 형식이어야 합니다`**: 자기 저장소 `config.yaml`의 문법이 틀린 경우입니다. 오류 줄에 적힌 위치를 고칩니다.
- 그 밖의 키·할당량 문제는 §1~§3-1의 안내가 그대로 적용됩니다.

---

## B. 이 저장소를 직접 운영하기

아래 §0~§7은 이 저장소(또는 그 복제본)를 직접 운영하는 경우의 절차입니다. 이 중 **§1~§3-1(키 발급)은 A에서도 그대로 씁니다.**

## 0. 준비물

- 이 GitHub 저장소 (가능하면 **Public** 권장 — Actions 무료 무제한. Private이면 무료 2,000분/월 한도)
- Gemini API 키 (https://aistudio.google.com/apikey, 유료 결제 설정)
- 텔레그램 계정

---

## 1. Gemini API 키 (필수)

2단계 콘텐츠 필터(`gemini-4-hydrogen`)와 보조 단계(2차 동적 검색어·주제 누락 점검·최종 중복 점검), 그리고 **기본 설정의 3단계 분류**(`gemini-4-neon`)가 이 키를 씁니다.

- 기본 설정(불러 쓰는 실행): 미설정이면 수집을 시작하기 전에 `GEMINI_API_KEY가 없습니다`로 멈춰 **워크플로가 실패로 끝나고 발송되지 않습니다**(Claude 대체 경로 없음, `classify_fallback: false`).
- 이 저장소 운영(3단계가 Claude Opus 5.6, §3): 미설정이어도 멈추지는 않지만 2단계 필터와 보조 단계가 모두 빠지고, Claude가 실패했을 때 대체할 Neon도 쓸 수 없습니다. 반드시 등록하세요.

> 유료 결제(자동 충전)를 켜 두세요. 실행당 비용은 [README 비용 절](README.md#비용)을 보세요. 크레딧이 떨어지면 HTTP 402로 실패합니다. 이 저장소의 매일 발송은 3단계 분류가 Claude라서 그날도 발송은 되지만, Gemini가 맡는 보조 단계(2차 동적 검색·2단계 콘텐츠 필터·주제 누락 점검·최종 중복 점검)가 모두 건너뛰어지고 실행은 성공으로 표시됩니다(2026-12-26 발생). 로그에 `402`·`RESOURCE_EXHAUSTED`가 보이면 [AI Studio](https://aistudio.google.com/projects)에서 충전합니다.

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

## 3. Anthropic API 키 (이 저장소 운영: 필요 · 불러 쓰기: 선택)

이 저장소의 매일 발송은 3단계 분류를 **Claude Opus 5.6**으로 돌립니다(2026-12-25, [`config.operating.yaml`](config.operating.yaml)). 모델 비교 측정(`model-eval` 워크플로)도 이 키를 씁니다. 불러 쓰는 실행(A)은 기본 설정이 Gemini라 이 키가 없어도 됩니다.

1. https://platform.claude.com → API Keys → 키 생성
2. 저장소 → Settings → Secrets and variables → Actions → **New repository secret**
   - Name: `ANTHROPIC_API_KEY`, Value: 발급받은 키
3. **크레딧 확인**: 3단계 분류는 실행당 약 $1.04, 월 약 $31입니다(2026-12-25 실측). Claude Max 요금제의 월 API 크레딧으로 충당하려면, 저장소에 등록한 키가 **그 크레딧이 적용되는 Console 조직의 키**여야 합니다. Console의 결제·사용량 화면에서 크레딧 잔액과 이 키의 사용량이 같은 조직에 잡히는지 확인하세요. 다른 조직의 키면 크레딧이 아니라 그 조직의 잔액에서 나갑니다.
4. **데이터 보관 설정**: Opus 5.6은 조직의 데이터 보관이 30일 이상이어야 합니다. 데이터 무보관(ZDR) 조직의 키는 요청이 400으로 거절됩니다.

**키가 없거나 호출이 실패하면**: 같은 모델로 한 번 다시 보내고(일시 오류일 때만), 그래도 실패하면 Gemini 4 Neon으로 대체해 발송합니다. 이때 실행 페이지 맨 위에 `분류 모델 대체` 경고가 뜨고 그날은 Gemini 비용이 나갑니다. 경고의 사유에는 API가 돌려준 오류가 그대로 적힙니다(사유가 `Could not resolve authentication method…`이면 저장소에 `ANTHROPIC_API_KEY`가 등록되지 않은 것입니다) — 잔액·크레딧, 키(401), 권한·모델(403·404), 데이터 보관 설정(400) 순으로 Console에서 확인하세요. 경고는 실행 페이지에만 보이고 메일·텔레그램 알림은 오지 않으므로, 전환 뒤 며칠은 실행 페이지를 직접 확인하는 것이 좋습니다.

**Neon으로 되돌리려면**: 분류 모델만 되돌릴 때는 `config.operating.yaml`에서 분류 키 7개(`classify_provider`·`model`·`classify_thinking`·`classify_effort`·`classify_max_tokens`·`classify_fallback`·`claude_classify_attempts`)만 지웁니다. `.github/workflows/newsletter.yml`의 `NEWSLETTER_CONFIG_OVERRIDE: config.operating.yaml` 줄을 지우면 운영 설정 전체가 꺼집니다 — Neon으로 돌아가는 것과 함께 기사 엄선(총량 60건)도 꺼지고 주제 누락 점검의 추가 상한도 20건으로 돌아가, 발송본 분량이 이전 수준(하루 80~150건)으로 늘어납니다.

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
2. 실행 로그에서 수집→분류(`운영 설정 덮어쓰기: config.operating.yaml (…)`, `분류 완료 (Claude claude-opus-5-6, ...)`, `3단계 분류 모델: claude-opus-5-6 (anthropic, 보낸 횟수 1)`)→발송 확인, 텔레그램 수신 확인. Neon으로 대체된 실행은 `분류 완료 (Gemini gemini-4-neon ...)`와 `분류 모델 대체` 경고가 보입니다(§3)
3. `newsletters/` 폴더에 당일 아카이브가 커밋되었는지 확인

> 수동 실행(`Run workflow`)은 대기 없이 생성 완료 즉시 발송됩니다.
>
> **토·일요일에 확인할 때**: 이 저장소는 토·일요일과 2027년 신정을 쉽니다(§5). 그날은 수동 실행도 로그에 `오늘(…)은 쉬는 날입니다 — 생성·발송하지 않습니다`만 남기고 성공으로 끝납니다. 점검은 되도록 평일에 합니다. 그날 꼭 생성·발송까지 돌려야 하면 **Run workflow**에서 `run_on_rest_day`를 켭니다 — 운영 채팅으로 발송되고, 그날 낸 몫은 월요일 호에 다시 실리지 않습니다. 평소 시각(06:20경)보다 늦게 돌리면 그 시간만큼 쉰 기간 앞부분의 기사가 어느 호에도 실리지 않습니다(수집 기간은 실행 시각에서 거꾸로 셉니다. 로그의 `수집 기간: …` 줄과 경고로 확인).

**AI 모델 비교 실측(발송 없음)**: `model-eval` 워크플로는 새 Secret 없이 운영이 쓰는 `ANTHROPIC_API_KEY`·`GEMINI_API_KEY`·`NAVER_CLIENT_ID`·`NAVER_CLIENT_SECRET`을 써서 여러 모델 조건을 같은 후보로 비교하고, 결과를 실행 페이지의 아티팩트 `model-eval-report`(`report.md`·`report.json`·조건별 조판본)로 남깁니다. 발송·커밋은 하지 않습니다. 1회 실행 비용은 조건 묶음(`eval_set`)에 따라 다릅니다(심사 모델 호출 포함): 기본값 `claude`(현행 Gemini 4 Neon 대 Claude Opus 5.6·Sonnet 5.6, 반복 3회)는 Claude 약 $12~16 + Gemini 약 $3으로 추정하며(실측 전 추정, 심사 캐시가 읽히지 않으면 합계 약 $30), 조건이 많은 `full`은 그보다 훨씬 많이 듭니다. 기본값 `claude`는 운영과 같은 후보로 재야 하므로 네이버 키가 없으면 시작하지 않습니다. 실행 전에 조건에 나오는 모델과 심사 모델을 한 번씩 불러 보는 사전 점검을 하므로, 키·모델 접근 권한·요청 형식에 문제가 있으면 수집 전에 실패로 끝납니다(Claude Opus 5.6은 30일 데이터 보관 설정이 필요해, 데이터 무보관 조직의 키로는 여기서 실패합니다). 필요한 2단계가 실패했거나 한 조건의 실행이 전부 실패하면 심사 전에 실패로 끝나고 `aborted.txt`에 원인이 남습니다 — 이 경우 결과를 쓰지 말고 원인을 고친 뒤 다시 실행합니다. 한 조건의 일부 실행만 실패하면 실행은 끝까지 가고 `report.md`에 "실패한 실행 N건"이 남으니, 그 조건의 평균은 성공한 실행만으로 계산됐다는 점을 감안해 읽습니다. 심사 호출이 모두 실패하면 보고서를 남긴 뒤 실패로 끝나며, 이때도 3단계 결과(`stage3_raw.json`)와 조판본은 아티팩트에 남습니다.

---

## 5. 운영 스케줄

| 시각 (KST) | 동작 |
|---|---|
| 06:20 | GitHub Actions 트리거 (GitHub Actions `schedule` 이벤트 자체가 수십 분~수 시간 지연될 수 있음 — 그만큼 늦게 시작될 수 있는 구조적 한계) |
| (실제 시작 시각 기준) | 수집(24시간 이내 기사만)·중복제거·분류·조판, 아카이브 커밋 → 완료 즉시 텔레그램 전문 발송(대기 없음) |
| 토·일·2027-01-01 (이 저장소 운영, 2026-12-26·27) | 실행은 되지만 생성·발송하지 않음 — 로그에 `오늘(…)은 쉬는 날입니다` 한 줄. 텔레그램 수신 없음이 정상 |
| 월 (쉰 다음 첫 호) | 금 06:20경 ~ 월 06:20경(72시간)의 기사를 한 통으로 정리. 로그에 `쉬어서 내지 않은 2일(…) 몫까지 싣습니다 — 수집 범위 24시간 → 72시간`. 수집량이 늘어 평일보다 오래 걸릴 수 있음. 2027-01-04 월요일 호는 신정까지 쉬어 12월 31일 아침 ~ 1월 4일 아침(96시간)을 정리 |

## 6. 설정 변경

- **키워드/섹션 분량/언론사 순위**: `config.yaml`
- **실을 매체**: `major_media_only: true`면 `media_rank`에 있는 매체만 수집합니다. 매체를 더하려면 `media_rank`에 이름을 넣고, 구글 출처 표기가 다르면 `media_aliases`에, 네이버 결과까지 받으려면 `media_domains`에 도메인을 넣습니다. 실행 로그의 `주요 매체 외 기사 제외: … (상위: …)` 줄에서 빠진 매체를 확인할 수 있습니다
- **고정 링크 변경·해제**: 이 저장소의 매일 발송분은 `config.operating.yaml`의 `pinned_links`(특검 관련 군인 재판현황)를 씁니다. 불러 쓰는 실행의 기본값은 `config.yaml`의 판사회의 캘린더입니다. 항목을 지우거나 `until: "YYYY-MM-DD"`(그날까지 실음)를 넣습니다
- **국방일보 기준·주제 점검**: `fallback_media.min_defense`(보충 기준 건수), `coverage_audit.max_additions`(보탤 최대 기사 수)
- **지역지·해외 블로그**: 군 관련 기사만 받을 지역지는 `supplement_media`(+`media_domains`), 해외 국제법 블로그는 `expert_feeds`에 더합니다
- **기사가 왜 빠졌는지 확인**: GitHub Actions 실행 화면의 아티팩트 `selection-trace`를 내려받아 `trace.json`에서 제목을 찾으면 `stage`에 도달 단계(후보 상한 초과·2단계 중복·과거 제외·3단계 분류 탈락·수록 등)가 나옵니다. 파일에 없으면 매체 제외 또는 미수집, 국방일보 보충분입니다
- **오늘의 주요 일정**: `config.yaml`의 `schedules`(매체가 제목 형식을 바꾸면 `title` 정규식을 고침). 실행 로그 `일정 기사 확인 못 함: …`은 대개 생성 시각이 일정 기사 게재(05:00~06:00)보다 이른 경우입니다
- **수집 시효**: `config.yaml`의 `lookback_hours` (기본 24)
- **쉬는 요일·날짜**: `rest_weekdays`(0=월 … 6=일의 목록)와 `rest_dates`(YYYY-MM-DD 목록). 기본 설정은 둘 다 `[]`(매일 발행)이고, 이 저장소는 `config.operating.yaml`에서 토·일(`[5, 6]`)과 2027년 신정(`["2027-01-01"]`)으로 둡니다. 다시 내려면 해당 줄을 지우거나 `[]`로 바꿉니다. 불러 쓰는 저장소는 자기 `config.yaml`에 같은 방식으로 적으면 됩니다(그날 발행이 필요하면 값을 잠시 바꿔 실행 — `run_on_rest_day` 입력은 이 저장소의 `daily-newsletter`에만 있습니다). 법정 공휴일을 자동으로 쉬지는 않으므로 쉬려는 날짜를 직접 적습니다
- **과거 기사 유입 대응**: `freshness_drop_unverified`(기본 `true` — 발행일 표기가 없는 매체 기사는 분류 전부터 제외). 정상 기사가 너무 많이 빠지면 실행 로그의 `발행일 확인 불가로 제외` 줄로 매체를 확인해 `src/collect.py`의 `_META_DATE_PATTERNS`/`_BYLINE_DATE_RE`에 그 매체의 발행일 표기를 추가하거나, 임시로 `false`. 과거 기사가 섞이면 로그의 `발행일 재검증에서 제외` 줄이 없는지 확인 후 해당 원문 페이지의 발행일 표기 형식을 패턴에 추가
- **재수록 금지 기간**: `history_dedupe_days` (기본 7, 0이면 끔)
- **실행 시각**: `.github/workflows/newsletter.yml`의 cron
- **당일분 재발송**: 수동 `Run workflow`에서 `force=false`, `resend=true`로 실행하면 기존 당일 아카이브를 텔레그램으로 다시 보냄
- **모델**: 이 저장소 매일 발송의 3단계 분류는 `config.operating.yaml`의 `classify_provider`(`anthropic`)·`model`(`claude-opus-5-6`)·`classify_thinking`·`classify_effort`·`classify_max_tokens`로 정합니다(실측한 조건과 같아야 하며 시험이 확인합니다 — 값을 바꾸면 `tests/test_operating_config.py`가 실패합니다). 기본값(불러 쓰는 실행·Claude 실패 시 대체 경로)은 `config.yaml`의 `classify_provider`(`gemini`)·`gemini_classify_model`(`gemini-4-neon`)·`gemini_classify_thinking_level`(`MEDIUM`), 2단계는 `gemini_model`. Neon으로 되돌리는 방법은 §3
- **중복 판단 민감도**: `config.yaml`의 `dedupe_threshold` / `dedupe_overlap_threshold` / `dedupe_distinctive_idf`·`dedupe_distinctive_max_df`(0 = 드문 단어 신호 끔 — 큰 배치에서 오병합이 많아 꺼 둠)
- **후보 규모(비용)**: `candidate_limits`(합계 약 875)와 상한을 적용하지 않는 매체 `candidate_limit_exempt_media`(법률신문). 줄이면 비용이 줄고 수작업본 재현율도 떨어집니다(PRD §3.3 실측)
- **발송본 분량(기사 엄선)**: 이 저장소의 매일 발송은 `config.operating.yaml`의 `curation`으로 분량을 조절합니다(2026-12-25). `total_limit`(현재 60)이 뉴스 섹션 총 기사 수 상한이고, `enabled: false`로 하면 이전처럼 기준을 통과한 기사를 모두 싣습니다. 상한 때문에 빠진 기사는 실행 로그의 `총량 상한 제외 […]` 줄과 `out/trace.json`에서 확인할 수 있습니다. 주제 누락 점검이 보태는 기사 수는 같은 파일의 `coverage_audit.max_additions`(현재 5)입니다 — 이 키를 고칠 때는 `enabled`·`max_pool`도 함께 적어야 합니다(최상위 키는 통째로 덮어쓰입니다). 불러 쓰는 저장소는 자기 `config.yaml`에 `curation: {enabled: true, total_limit: 60}`처럼 적어 켭니다(`total_limit`을 적지 않으면 60, `0`이면 상한 없음)

## 7. 로컬 테스트

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=...                                 # 필수 (2단계 필터 + 기본 설정의 3단계 분류)
export TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=...        # 선택 (없으면 발송 건너뜀)
export NAVER_CLIENT_ID=... NAVER_CLIENT_SECRET=...         # 선택 (없으면 네이버 검색 건너뜀)
python -m src.main run
```

- 로컬 실행은 기본 설정(3단계 Gemini 4 Neon)으로 돕니다. 운영과 같은 설정(Claude Opus 5.6)으로 돌리려면 `export ANTHROPIC_API_KEY=... NEWSLETTER_CONFIG_OVERRIDE=config.operating.yaml`을 더합니다.
- 발송본·산출물을 다른 폴더에 두려면 `export NEWSLETTER_DATA_DIR=/경로/내-데이터`를 더합니다(폴더는 미리 만들어야 함). 그 폴더의 `config.yaml`에 적은 최상위 키만 기본 설정 위에 덮어씁니다. `python -m src.main paths`로 지금 쓰는 위치와 덮어쓴 키를 확인할 수 있습니다(파일 생성·발송 없음).
- 시험: `pip install "pytest>=8,<10"` 뒤 `python -m pytest tests`. 코드·시험·워크플로를 바꾼 PR에서는 같은 시험과 배치 점검이 `selftest` 워크플로로 자동 실행됩니다(키를 쓰지 않음, 문서만 바꾼 PR에서는 돌지 않음).
