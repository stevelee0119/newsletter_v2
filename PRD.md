# PRD — 국방·법무 뉴스레터 자동 발송 시스템

| 항목 | 내용 |
|---|---|
| 문서 버전 | v2.0 (2026-08-02) |
| 제품명 | 국방·법무 주요 뉴스 브리핑 자동화 |
| 대상 사용자 | 운영자 본인 (1인 수신). 2026-12-25부터 이 프로그램을 자기 저장소에서 불러 돌리는 사람도 대상(§2·§4 "버전 호출") |
| 저장소 | github.com/stevelee0119/newsletter_v2 |

이 문서는 **현재 구현된 프로그램을 그대로 재현할 수 있을 정도의 상세도**를 목표로 한다. 코드가 바뀌면 이 문서(그리고 README.md·SETUP.md)도 함께 갱신한다 — 하단 "문서 동기화 원칙" 참조.

---

## 1. 개요 및 목표

국방·군 법무 및 법조 분야 종사자를 위한 일간 뉴스 브리핑을 **완전 자동으로** 생성·발송하는 시스템.

- 매일 **06:20 KST에 실행을 시작**해(이 저장소 운영은 토·일요일에 쉬고 월요일 호가 그 몫까지 싣는다 — §3.9) 생성 완료 즉시 텔레그램으로 뉴스레터 전문 발송(대기 로직 없음), 저장소 `newsletters/`에 아카이브 커밋. 2026-12-21 기준 06:20 KST 단일 트리거 + 즉시 발송 구조
- 로컬 PC 전원 여부와 무관하게 동작 (**GitHub Actions** 클라우드 스케줄러 사용, 비용 0원)
- 지정 키워드 171개를 구글 뉴스(선택: 네이버 검색 API)에서 검색 → **발송 시점 기준 24시간 이내 작성 기사만** 주요 매체(48개) 한정 수집 → **3단계 중복·과거 기사 필터링**(로컬 → Gemini 4 Hydrogen → 분류 모델: 이 저장소 운영은 Claude Opus 5.6, 기본 설정은 Gemini 4 Neon) → 변호사 수작업본 기준 섹션으로 분류 → 정형 일정 기사를 더해 수작업본과 같은 포맷으로 조판 → 발송

### 성공 기준
1. 발행일(기본 설정: 매일, 이 저장소 운영: 월~금 — §3.9) 06:20 KST 트리거 → 생성 완료 즉시 발송 (GitHub Actions `schedule` 이벤트 자체가 지연되면 수신도 그만큼 늦어짐 — §3.8 참조)
2. 동일 사건 중복 기사 ≤ 5%, 24시간 초과 과거 기사 ≤ 5%
3. 1회 실행 비용(2026-12-25 기준, §5 비용): Claude 약 $1.04(3단계 Opus 5.6, 3차 실측) + Gemini 약 $0.93(2단계·주제 누락 점검의 기록분), 인프라 비용 0원
4. 1회 실행 시간(수집~발송): 수 분 — 원문 본문 수집과 2단계 필터·3단계 분류(Opus 5.6 약 54초, Neon으로 대체된 날은 약 140초 — 3차 실측)가 대부분

---

## 2. 사용자 결정 사항 (확정)

| 결정 항목 | 선택 |
|---|---|
| 실행 환경 | GitHub Actions (무료, 전원 불필요) |
| 발송 채널 | 텔레그램 봇 (유일 채널, 2026-12-12 단일화) |
| 분류·최종 중복판단 | **이 저장소 매일 발송**: Claude API `claude-opus-5-6`(적응형 사고, effort `high` — 2026-12-25 3차 실측 뒤 사용자 결정, 2026-12-26 독립 검증 결과를 보고 유지 결정(§4 3차 실측 결과), `config.operating.yaml`). 실패 시 같은 모델로 한 번 다시 보내고 그래도 실패하면 Gemini 4 Neon으로 대체. **기본 설정(불러 쓰는 실행)**: Gemini API `gemini-4-neon`, 사고 수준 `MEDIUM`(2026-12-12 실측 후 Claude Sonnet에서 전환) — 같은 모델 재시도만 하고 대체하지 않음 |
| 콘텐츠 기반 중복·과거 기사 판단 | Gemini API (`gemini-4-hydrogen`, 2026-12-12 flash에서 전환. `GEMINI_API_KEY` 미설정 시 이 단계만 건너뜀 — 다만 기본 설정에서는 분류도 같은 키가 필요해 수집 전에 중단된다, §4 "필수 키 조기 확인") |
| 뉴스 소스 | 구글 뉴스 RSS (한국판, API 키 불필요) |
| 기사 시효 | 발송 시각 기준 **24시간 이내 작성** 기사만 포함, 원문 페이지 실제 발행 시각으로 재검증(분류 전·최종 2회), 최종 단계에서 발행일 확인 불가 기사는 제외(fail-closed), 최근 7일 발송본에 실린 URL은 재수록 금지 |
| 아카이브 | 저장소 `newsletters/YYYY-MM-DD.md` 커밋 |
| 릴리스 대상 (2026-12-25) | 이 프로그램을 **직접 돌릴 사람**. 받아 보기만 하는 구독자용 배포(채널 운영 등)는 대상이 아님 |
| 릴리스 방식 (2026-12-25) | **버전 호출** — 받는 사람이 자기 저장소에서 `run.yml@v1`을 불러 돌린다(§4). 템플릿 복사·포크 방식은 채택하지 않음(복사본이 갱신을 따라오지 못하고, 포크는 발송본 파일이 매일 충돌) |
| 시작용 저장소 (2026-12-25) | 실행 파일과 안내문만 든 공개 템플릿 저장소 `newsletter_v2-starter`를 만든다. 발송본이 없는 상태로 배포하고, 그 저장소 자체에서는 예약 실행이 돌지 않게 한다 |
| 윈도우 설치본 (2026-12-25) | 만들지 않음(작업 중단). Docker·PyPI 배포도 범위 밖 |
| API 키 | 받는 사람이 각자 발급해 자기 저장소 Secrets에 등록. 저장소·릴리스·발송본·로그에 키를 넣지 않음 |

---

## 3. 기능 요구사항

### 3.1 수집 (Collector) — `src/collect.py`, `src/naver.py`
- 소스 1: Google News RSS 한국판 (`hl=ko&gl=KR&ceid=KR:ko`), 키워드별 개별 쿼리(`"키워드" when:1d`. 수집 범위가 하루를 넘는 호는 그 일수로 찾는다 — `when:3d` 등, §3.9)
- 소스 2(선택, 2026-12-18): 네이버 뉴스 검색 API(`src/naver.py`) — 2026-12-19부터 NAVER API HUB(네이버 클라우드 플랫폼) `GET https://naverapihub.apigw.ntruss.com/search/v1/news`, 헤더 `X-NCP-APIGW-API-KEY-ID`/`X-NCP-APIGW-API-KEY`(개발자센터 검색 API는 2026-07-31 신규 신청 중단·2027-06-30 종료, 공지 https://developers.naver.com/notice/article/32530). `NAVER_CLIENT_ID`·`NAVER_CLIENT_SECRET` Secret이 있을 때만. 같은 키워드를 `sort=date`·`display=100`으로 수집 범위를 벗어날 때까지 `naver_search.max_pages`(기본 5)쪽까지 넘긴다. 응답에 언론사 이름이 없어 원문 링크(`originallink`) 도메인을 `media_domains`로 언론사에 대응시키고, 네이버 제휴 매체는 `n.news.naver.com` 링크로 싣는다. 네이버 결과를 목록 앞에 두어 같은 (매체, 제목)이면 네이버 링크가 남는다. 키가 없거나 실패하면 건너뜀(그레이스풀 스킵). 요청 실패(시간 초과·5xx·인증 오류 등)가 `naver_search.max_consecutive_failures`(기본 8)번 연달아 나면 남은 키워드 요청을 내지 않는다 — API가 멈췄을 때 키워드 160여 개 × 15초 × 3회 재시도로 수집이 30분 넘게 늦어지는 것 방지
- 키워드 (config.yaml에서 관리, 총 171개(특검 2 / 국방 72 / 법조 76 / 판결 18 / 평석 3) — 2026-12-18 변호사 수작업본(12-14~18) 제목 어휘로 확대, 2026-12-19 사용자 지시로 43개 추가: 국방 핵잠·방위비 분담금·군사합의·확장억제·K-방산·국방과학연구소·군검찰·국방부 검찰단·국방부 조사본부·방첩사·군인권보호관·군인사법·군사법원법·병역법·대체복무·NLL / 법조 대법원장·대법관·사법개혁·위헌·기소·압수수색·구속영장·수사권·형사소송법·권익위·인권위·중대재해·로스쿨·변호사시험·중대범죄수사청·검찰청 폐지·검찰개혁·보완수사권·수사·기소 분리·디지털포렌식·법률AI·전자소송·슈퍼로이어·AI 변호사 / 판결 전원합의체·헌법불합치·대법 확정. 2026-12-22 사용자 편집본 대조로 국방 5개 추가: 군부대·가혹행위·작전권·국방장관·밀리터리. 보훈 분야는 사용자 지시로 제외. 근거는 12-19 구글 24시간 실측(예: 핵잠·대법원장 100건 상한, 기소 88, 중수청 47, 공소청 39; 로톡·판결문 공개·파기자판은 주요 매체 0건이라 제외(슈퍼로이어·AI 변호사는 0건이지만 사용자 지시로 포함 — 네이버 본문 검색 보완)).  이전 확대 내역: 특검 / 국방(軍·장병·예비군·전작권·주한미군·방산·KF-21·드론·휴전·유엔 등 추가) / 법조·공직(내란·계엄·특수본·탄핵·검찰·검사·檢·대법·헌법재판소·헌법소원·청문회·가석방·국선·경찰 등 추가) / 판결(징역·무죄·집행유예·파기환송·원심 추가) / 평석(판례·평석·판례분석). 일정 키워드는 없앰(§3.4.1 일정은 별도 수집)
- **포화 분할 검색(2026-12-18)**: 구글 RSS는 검색어당 100건·관련도순만 준다. 결과가 100건에 닿은 키워드는 같은 키워드를 미국 태평양시 날짜 단위(`"키워드" after:D before:D+1`, 구글 날짜 경계가 태평양시 — 실측 after:12-17 before:12-18 = KST 12-17 17:00~12-18 16:59)로 수집 범위에 걸친 날짜마다 다시 검색해 합친다(`split_saturated_queries`, 12-19 실측: 24개 키워드 → 48건 추가 검색)
- **2차 동적 검색(2026-12-19, `src/dynamic.py`)**: 사용자 지시("사전 설정된 키워드는 아니지만 관련된 기사를 추가로 반영"). 1차 수집분을 로컬 중복 제거해 보도 매체 수(coverage) `dynamic_search.min_coverage`(기본 3) 이상 사건 중 상위 `top_clusters`(40)개의 대표 제목을 `gemini_model`에 보여, 군 법무·법조 독자에게 중요한 사건별 검색어(2~4어절 사건 표현, 넓은 일반어 단독 금지, 기존 키워드와 같으면 제외)와 카테고리를 최대 `max_queries`(10)개 받는다. 이 검색어로 구글 RSS·네이버(키 있을 때)를 1차와 같은 방식으로 다시 수집해 합치고, 이후 단계는 1차 수집분과 똑같이 거친다. 검색어는 로그 `2차 동적 검색어 N개: …`로 남김. 키가 없거나 실패하면 건너뜀(그레이스풀 스킵). 네이버 데이터랩 검색어 트렌드 API는 검색어 묶음 단위·일 단위 상대값(최댓값 100)만 주고 새 이슈 발견(연관·급상승 검색어) 기능이 없어 기사 가중치로 쓰지 않음 — 기사 단위 중요도는 coverage가 대신함
- **1차 시효 필터(수집 단계)**: 발송 시각 기준 24시간 이내에 작성(RSS `pubDate`)된 기사만 포함. 발행일을 확인할 수 없는 기사는 안전하게 제외
- 병렬 수집(ThreadPoolExecutor, 4 workers + `news.google.com` 공유 동시성 4·최소 요청 간격 0.1초·`429`/`5xx` 지수 백오프 재시도 + 1차 실패 검색어 쿨다운 후 2차 재수집)
- **보조 매체(2026-12-22, `supplement_media`)**: 인천일보·경기일보·강원일보. 사용자 편집본에 군 관련 기사로 실린 지역지로, `category`가 `defense`이고 제목에 국방 분야 어휘(`keywords.defense` + `priority_title_terms.defense`)가 있을 때만 통과한다(`MediaResolver._supplement_ok`)
- **해외 국제법 전문 블로그(2026-12-22, `expert_feeds`, `src/expert_feeds.py`)**: Articles of War(Lieber Institute)·Just Security의 RSS를 직접 읽어 `lookback_hours` 이내 글을 `resolve_links` 뒤 후보에 더한다(매체 필터·1차 중복 제거·후보 상한을 거치지 않음, 발행 시각은 RSS `pubDate`, 본문은 RSS 요약). 하루 10건을 넘기는 곳은 `?paged=N`으로 `pages`쪽까지 읽는다. **새 글이 있으면 블로그마다 매일 1건**(2026-12-22 사용자 지시): 분류 지시문 규칙 11이 법적 쟁점 글을 언론사마다 1건 고르고, 고르지 않은 블로그는 `one_per_feed`가 가장 최근 글(일일 뉴스 모음·자료실 글은 후순위)로 채운다. 2단계 필터와 최종 중복 점검은 거치지 않으며 [국제·국제법 등] 맨 뒤에 싣는다. 조판은 수작업본처럼 `✔️ 제목`(매체 표기 없음)으로 싣는다. 피드 실패 시 건너뜀
- **주요 매체 한정(2026-12-18, `major_media_only: true`)**: `MediaResolver`가 출처 표기를 표준 이름으로 바꾼 뒤(`media_aliases`: "KBS 뉴스"→KBS, "Chosunbiz"→조선비즈 등 / 출처가 도메인이면 `media_domains`로 / 그래도 모르는 표기면 구글 RSS `<source url>`(매체 홈 주소)의 도메인으로 — 2026-12-20 추가, 별칭에 없는 표기 변형 때문에 주요 매체 기사가 빠지던 문제) `media_rank` 목록(48개: 법률신문·국방일보, 통신 3사, 전국 일간지, 경제지, 방송사, 일부 시사·인터넷 매체)에 있는 매체 기사만 남긴다. 목록 밖의 해외(Vietnam.vn·미주중앙일보·Investing.com 등)·지역·소규모·채용공고성 매체는 모두 제외(12-19 실측: 8,027건 중 759개 매체 4,462건 제외 — 서울Pn 387·Vietnam.vn 384·로톡 214 등). `false`면 `source_blocklist`만 제외

### 3.2 원문 링크·본문 복원 (`resolve_links`) — 1차 중복 제거 직후 실행
1차(로컬) 중복 제거를 통과한 후보 전체(수십~백여 건)를 대상으로, 이후 단계(Gemini 2단계 필터·3단계 Neon 분류)가 사용할 정보를 준비한다:
- 구글 뉴스 리다이렉트 링크를 언론사 원문 링크로 복원(순수 Python 자체 디코더 `_decode_google_news_standalone` 1차 → `googlenewsdecoder` 2차 → HTTP redirect 추적 3차, `news.google.com` 요청은 공유 세마포어·최소 간격·`429` 공유 쿨다운 및 최대 4회 지수 백오프 적용)
- 1차 병렬 복원 후에도 일시적 `429` 등으로 미복원 기사가 남으면 3초 쿨다운 후 저속(`workers=2`)으로 2차 재시도하며, 분류(`classify`) 완료 후 최종 선정된 기사에 미복원 링크가 남아 있으면(`generate()`) 신선도 재검증 직전에 한 번 더 복원을 재시도한다
- 원문 페이지를 1회 요청(timeout 12초)해서(네이버 검색으로 들어온 기사는 언론사 원문 링크 `original_link`를 먼저 읽고, 발행 시각이나 본문을 못 얻었을 때만 `n.news.naver.com` 페이지를 읽음 — GitHub 실행 서버에서 네이버 페이지 요청이 대부분 시간 초과(12-19 실측 134건 ReadTimeout)되기 때문. 싣는 링크는 네이버 것 유지. 실패한 요청은 호스트·HTTP 상태별로 집계해 `원문 페이지 요청 실패(건수 호스트 상태)` 로그로 남김):
  - **실제 발행 시각**: 페이지 앞 1MB를 우선순위 순 정규식으로 탐색 → `page_published`(시각) 또는 `page_published_date`(날짜만)
    1. 메타·JSON: `article:published_time` → `itemprop=datePublished` → `<meta name=published_date|publish-date|pubdate>` → JSON `datePublished` → `uploadDate`(영상 기사, schema.org VideoObject) → JTBC `articlePublicationDate`·`articleInputDate`. JSON 키는 `\"`·`\\\"` 이스케이프(Next.js RSC)도 허용
    2. 시각이 없는 날짜만 값(예: JTBC `published_date=2026-12-12`)은 자정으로 해석하지 않고 보류 → 본문 상단 `입력/등록/승인 YYYY.MM.DD HH:MM` 표기(라벨·날짜 사이 HTML 태그 허용, KST)를 먼저 시도 → 그래도 없으면 보류한 날짜를 `page_published_date`로
    3. htmldate 같은 추정형 도구는 쓰지 않음(실측에서 메타 없는 전파신문 12-16 기사를 12-01로 오판)
    - charset 헤더가 `iso-8859-1`인 EUC-KR 페이지는 `apparent_encoding`으로 재해석(한글 표기·본문 깨짐 방지)
  - **본문 전체**: `trafilatura.extract()`로 광고·네비게이션을 제거한 순수 본문 추출 → `full_text`
- 개별 기사 단위로 실패해도 예외를 전파하지 않고 해당 필드만 `None`으로 남김(폴백은 각 소비 단계 책임)
- 병렬 처리(ThreadPoolExecutor, 8 workers; `news.google.com` 동시 호출은 최대 4개로 제한하고 원문 언론사 페이지 추출은 8개 병렬 실행)
- **잘린 제목 복원**(2026-12-24 사용자 지시 "헤드라인이 길면 일부가 잘리는데 제목 전체가 보이도록"): 네이버 검색 API는 긴 제목을 `...`로 잘라 준다. `resolve_links`가 원문 페이지를 읽을 때(`restore_full_title`) 제목이 말줄임으로 끝나면 페이지의 `og:title`/`<title>`이 잘린 앞부분(따옴표·공백 차이 무시)으로 시작할 때만 그 제목으로 바꾸고 `- 매체명` 꼬리표는 뗀다. 언론사 원문에서 못 얻으면(예: KBS는 서버 요청이 막힘) 네이버 기사 페이지를 추가로 읽는다. 복원 못 하면 기존 제목 유지.

### 3.3 중복·과거 기사 필터링 — 3단계 설계
토큰·시간 낭비를 막기 위해 **저비용 1차(로컬) → 중간 비용 2차(Gemini 4 Hydrogen) → 최종 안전망 3차(분류 모델 — 운영 Claude Opus 5.6, 기본 설정 Gemini 4 Neon)** 로 분리:

1. **1차 (로컬, `src/dedupe.py::dedupe`, 무료, 제목 기반)**
   - URL 정규화 중복 제거 → 제목 정규화([단독] 등 태그 제거, 기호 제거)
   - 속보·사진·영상 표기 기사는 뒤로(대표로 고르지 않음) → 언론사 순위(`media_rank`) → 상세도(제목+요약+본문 길이) 순 정렬 후 그리디 클러스터링
   - 두 제목을 같은 사건으로 판단하는 조건(OR):
     a. `rapidfuzz.fuzz.token_set_ratio ≥ dedupe_threshold`(기본 82)
     b. 핵심어(2글자 이상 어절) 겹침 비율 `≥ dedupe_overlap_threshold`(기본 40, 최소 공유 개수 `dedupe_min_shared_tokens`=2)
     c. **특이 공유 어절(distinctive shared token)** — **2026-12-18부터 끔**(`dedupe_distinctive_max_df: 0`): 배치에서 드문 단어(idf = `ln((전체건수+1)/(등장 건수+1)) ≥ dedupe_distinctive_idf`)를 하나라도 공유하면 중복으로 보던 신호. idf가 배치 크기에 비례해 커져, 1,658건 배치에서는 '판결·대법·경찰·확정' 같은 흔한 단어도 특이어로 판정되어 서로 다른 사건이 묶였다(대표 203건, 한 대표에 108건 흡수). 등장 3건 이하로 제한해도 '4년·준비·받아' 같은 일반어 오병합이 대부분이었다. 끈 상태 실측 대표 831건, 표본 병합 대부분 정확. `dedupe_distinctive_max_df`를 양수로 두면 그 등장 건수 이하 단어만 신호로 쓴다
   - **진행 단계가 다르면 묶지 않음(2026-12-22, `_different_stage`)**: 두 제목에 채택/임명·재가/기소/구형/선고 단계 어휘가 각각 있고 겹치지 않으면 위 조건과 무관하게 다른 기사로 둔다. '합참의장 청문보고서 채택'(국방일보)이 '임명안 재가'(연합 등)를 흡수해 앞 단계 기사만 발송된 문제의 대응
   - 카테고리는 판단 기준에서 제외(같은 사건이 "특검"과 "대통령" 등 다른 키워드로 각각 수집될 수 있으므로) — 후보 상한 적용에만 사용
   - 대표 기사마다 **보도 매체 수(`coverage`)** 를 기록 — 같은 사건을 다룬 매체 수로, 중요도 신호. 후보 상한은 `_priority_score`(coverage + 단독 3 + 제목의 분야 어휘 수(최대 3, `keywords`·`priority_title_terms`) + 보조 매체 2) 높은 순으로 적용하고, 3단계 분류에도 넘긴다
   - 1차 후 카테고리별 후보 상한(`candidate_limits`: 특검 55 / 국방 320 / 법조 220 / 판결 75 / 평석 25, 총 ≤695건 — 국방은 2026-12-22에 175에서 상향, 2026-12-19 키워드 확대·섹션 정원 폐지에 맞춰 아래 실측의 560 수준으로 상향. 이전 45/135/165/52/22)으로 다음 단계 입력 규모 고정. 근거(2026-12-18 실측, 변호사 선택 기사가 후보에 들어간 비율·사건 단위 근사): 상한 합계 280 → 12-18 18/31·12-17 15/23, 420 → 22/31·17/23, 560 → 26/31·18/23. 비용과 절충해 420. 같은 측정에서 이전 설정(키워드·매체·특이어·상한)은 12-15 4/35·12-17 6/39·12-18 5/40, 새 설정은 15/35·17/39·18/40
2. **2차 (Gemini, `src/dedupe.py::gemini_content_dedupe`, 선택, 본문 기반)**
   - `GEMINI_API_KEY` 미설정 또는 `google-genai` 패키지 미설치 시 건너뜀(파이프라인 나머지는 정상 진행)
   - 각 후보의 제목 + 본문 발췌(`_content_excerpt`, `full_text` 우선·없으면 `description`, 최대 `CONTENT_EXCERPT_CHARS`=500자)를 Gemini에 전달
   - 구조화 출력(`response_json_schema`)으로 두 가지를 동시에 판단:
     a. `duplicate_groups`: 제목이 크게 달라도 본문상 같은 사건인 기사 그룹(대표 선정은 `latest_stage_ids`(묶음 안에서 가장 나중 단계까지 담은 기사) → media_rank → 상세도 순, `_group_order`)
     b. `stale_ids`: 본문에 명시된 과거 날짜를 근거로, 새 진전 없이 재보도된 과거 기사(단순 배경 설명이나 오늘의 후속 진전 기사는 제외 — 애매하면 탈락시키지 않음)
   - API 실패(429/네트워크 오류 등) 시 경고 로그만 남기고 원본 후보 목록을 그대로 반환(그레이스풀 스킵)
   - 응답의 `usage_metadata`(입력·출력·사고 토큰)를 로그에 남긴다(비용 실측용, 2026-12-12)
3. **3차 (분류 모델, `src/classify.py::classify`, 최종 안전망)** — `classify_provider`가 `anthropic`이면 Claude 경로(이 저장소 운영: Opus 5.6), `gemini`이면 Gemini 경로(기본 설정: Neon). 두 경로는 같은 지시문·JSON 스키마·입력을 쓴다
   - 1·2차를 통과한 후보에 대해 섹션 분류·중요도 정렬과 **동시에** 같은 중복/과거 기사 판단을 마지막으로 한 번 더 수행(1·2차가 완벽하지 않으므로)
   - 페이로드: id, 제목, 언론사, 검색 키워드, `coverage`(보도 매체 수), 원문 발행 시점, 본문 발췌(2차와 동일한 `_content_excerpt`, 500자). 앞에 오늘 날짜와 `recently_sent`(최근 `history_context_days`(2)일 — 파일 개수가 아니라 달력 날짜 기준이라 생성이 빠진 날이 있어도 더 오래된 호를 끌어오지 않음 — 발송본의 기사 제목. 일정·고정 링크 줄('• 라벨 : 링크'·'확인 못 함')과 예전 발송본(2026-12-25까지)에 남아 있는 1면 톱 줄('• 신문명 | 제목')은 형식으로 가려 빼고, 제목에 ' : '나 '|'가 든 기사는 남긴다)를 붙인다
   - `thinking: {"type": "disabled"}` 명시 — sonnet-5는 thinking이 기본 활성화라 비활성화하지 않으면 `max_tokens`를 소진해 응답이 비는 문제가 있었음(§6 리스크 참조)
   - (2026-12-12) Gemini 경로(`_classify_gemini`, 기본 설정 — 이 저장소 운영에서는 Claude가 실패했을 때의 대체 경로): Claude 경로와 같은 지시문·JSON 스키마·입력을 `client.models.generate_content`(`system_instruction`, `response_json_schema`, `thinking_config.thinking_level`)로 보낸다. `genai.Client`는 변수로 잡아 둬야 한다(체인 호출 시 Client가 회수되며 HTTP 클라이언트가 닫혀 요청 전에 실패). 429·5xx·네트워크 오류·빈 응답·JSON 이상·필드 누락이면 같은 모델로 `gemini_classify_attempts`(3)회까지 15초·30초 간격 재시도, 그 밖의 오류(인증·요청 형식)는 바로 실패. 기본 설정은 `classify_fallback: false`라 최종 실패 시 Claude로 대체하지 않고 예외 → 워크플로 실패
   - (2026-12-12) Claude 경로 사고 설정을 config로 선택 가능: `classify_thinking`(`off` 기본 = 위 폴백 체인 / `adaptive`), `classify_effort`(`output_config.effort`), `classify_max_tokens`(기본 8000). 호출은 스트리밍(`messages.stream` → `get_final_message`)으로 해 출력 한도를 키워도 요청 시간 제한에 걸리지 않는다
   - (2026-12-25) Claude 경로 재전송(`_classify_claude`): `claude_classify_attempts`(기본 1 = 다시 보내지 않음, 운영 2)회까지 **같은 모델로만** 다시 보낸다. 대기는 `claude_classify_retry_delay`(기본 15초, 시도마다 2배). 다시 보내는 경우(`_claude_retryable`): 완결되지 않은 응답(`stop_reason`이 `max_tokens`·`schema_enforcement_failed` 등 — Opus 5.6·Sonnet 5.6은 구조화 출력이 스키마에 맞지 않은 채 HTTP 200으로 끝날 수 있다), 텍스트 블록 없음, JSON 오류, 연결·시간 초과, HTTP 408·409·429·5xx, 스트림 도중 온 오류(SDK가 처음 응답의 상태 200을 달아 낸다). 다시 보내지 않는 경우: 거부(`stop_reason: refusal`), 그 밖의 4xx(요청 형식·인증·권한·모델 없음), 키 없음(SDK가 요청 전에 `TypeError`를 낸다) — 기다려도 결과가 같으므로 바로 대체로 넘긴다. 지출 한도 도달은 SDK가 429로 내므로 한 번 다시 보낸 뒤 대체된다(15초와 요청 1회가 더 든다). 이 횟수와 별개로 SDK가 각 시도 안에서 연결 오류·429·5xx를 기본 2회 스스로 다시 보낸다
   - (2026-12-25) 공급자 대체(`classify_fallback`): `classify_provider: anthropic`이고 `classify_fallback: true`일 때만, Claude가 재전송까지 실패하면 Gemini 경로(`gemini_classify_model`·`gemini_classify_thinking_level`·`gemini_classify_attempts`)로 대체한다. 키를 적지 않거나 `false`면 이전처럼 예외를 낸다. `classify_provider: gemini` 쪽(값이 `false`가 아니면 Claude로 대체)은 그대로다. 대체 경로도 실패하면 두 오류를 함께 담은 예외를 내고, 원래 공급자로 돌아가지 않는다. Anthropic의 서버 측 `fallbacks`(거부 시 다른 Claude 모델로 넘김)와 프롬프트 캐시는 쓰지 않는다 — 앞의 것은 이 과제에서 재 본 적 없는 모델로 조용히 바뀌고, 뒤의 것은 하루 한 번 호출이라 쓰기 할증만 낸다
   - (2026-12-25) 대체를 드러낸다(`main._report_classification`·`main.fallback_annotation`): `generate`가 `classify`에 `stats`를 넘겨 실제로 쓴 모델을 `3단계 분류 모델: …`로 로그에 남긴다. 대체됐으면 경고 로그를 남기고 GitHub Actions에서는 `::warning title=분류 모델 대체::<원래 모델> 실패로 <쓴 모델>로 대체 — <사유>` 한 줄을 표준 출력에 내 실행 페이지에 경고로 보이게 한다(사유의 `%`·줄바꿈은 `%25`·`%0D`·`%0A`로 바꿔 한 줄을 유지)

### 3.4 분류 (Classifier) — `src/classify.py`
- 분류 모델(운영 Claude Opus 5.6, 기본 설정 Gemini 4 Neon) 1회 호출 (structured output, JSON 스키마 강제)로 섹션 배치 + 중요도 정렬 + 중복/과거 기사 최종 확인 + 무관 기사 탈락을 동시 수행
- 섹션 구조(2026-12-18, 변호사 수작업본 12-14~18과 같게): 섹션 키 → 표기
  - `special_counsel` → 1️⃣ 특검 분야 (내란·계엄 재판·수사, 내란 특수본 포함)
  - `defense_general`·`defense_nk_alliance`·`defense_industry`·`defense_intl_law` → 2️⃣ 국방·군 법무 분야 — [국방 일반] [북한·한미동맹] [방산·미래전 등] [국제·국제법 등]
  - `law_assembly_gov`·`law_general`·`law_judiciary`·`law_investigation` → 3️⃣ 법조·공직·사법·수사기관 — [국회·정부] [법조 일반] [사법기관] [수사기관] (이전 `law_judiciary_agencies`를 사법기관·수사기관으로 분리)
  - `law_commentary` → 🖋️ 법조 관련 평석, 칼럼 등 (신설, 비면 섹션 생략)
  - `rulings` → ⚖️ 오늘의 주요 판결 (법리·양형 판단이 드러난 판결만, 정치 사건 재판은 특검으로)
  - (LLM 밖) 🗓️ 오늘의 주요 일정 종합 — §3.4.1
- 편집 규칙(지시문): 무관 기사 탈락(연예·스포츠·시황·광고·채용 공고·지역 단신(군부대·군사기지의 법적 분쟁과 병영 부조리 보도는 예외)·국제법과 무관한 외국 사건·연말 결산·영상 클립 모음·북한 선전 매체 전재), 과거 기사 탈락, **이전 발송본 재보도 탈락**(`recently_sent`와 같은 사건이면 기소·선고·결정 같은 새 진전이 없을 때 탈락), **선호**(단독, '오늘 선고/회의' 예고 기사, 법적 쟁점 분석·해설·연재, 전국 단위 일간지·통신사, 같은 사건이면 종합·분석 기사 우선), 정원을 채우려고 약한 기사를 넣지 않음
- **국방·특검 주제 누락 점검**(`coverage_audit`, `src/coverage.py`, 2026-12-22 사용자 지시 "보도 수가 적은 매체라도 새로운 주제라면 추출에 반영", "국방, 특검은 커버되지 못한 주제가 없도록"): 분류와 발행일 재검증 뒤, 싣지 않은 기사(분류 탈락·후보 상한 초과·1차에서 다른 기사에 묶인 것) 중 제목에 국방·특검 어휘가 있는 것을 `audit_pool`이 모아(최대 `max_pool` 2000건, 제목만) 선정 기사 제목·최근 발송 제목과 함께 `gemini_model`에 보낸다. 선정 기사가 다루지 않은 주제를 주제당 대표 1건씩 받아(최대 `max_additions` 20건 — 이 저장소 운영은 5건, 기사 엄선을 켜면 주요 주제만) 링크 복원·기발송·발행일 검증 뒤 해당 섹션(특검/국방 일반/북한·한미동맹/방산) 끝에 더한다. 해외 분쟁은 대상에서 뺀다. 2단계에서 중복·과거로 뺀 기사는 다시 보지 않는다. 키가 없거나 실패하면 건너뜀. 분류 지시문 규칙 12에도 coverage 1이 탈락 사유가 아님을 명시. 2026-12-22 구글 수집분 5,109건 기준 점검 대상은 약 600건(제목만 약 4.8만 자)
- **보충 매체**(`fallback_media`, 2026-12-22 사용자 지시): 국방일보는 1차 중복 제거 전에 떼어 두어 대표·분류 후보가 되지 않는다. 최종 중복 점검 뒤 다른 매체의 국방·군 법무 분야(네 소제목 합계) 기사가 `min_defense`(3)건 미만일 때만, 이미 실린 사건과 겹치지 않는 국방일보 기사를 그 수까지 [국방 일반]에 채운다(`fill_from_fallback_media`)
- **최종 중복 점검**(`final_duplicate_check`, 2026-12-19 사용자 지시 "섹션 정원을 조정하지만 중복되는 기사는 정리되어야"): 분류와 최종 선정 기사 발행일 재검증(§3.6)이 끝난 뒤 남은 기사만(수십 건, 본문 발췌 500자) `gemini_model`(2단계와 같은 모델)에 보내 섹션을 가리지 않고 같은 특정 사건·발표·판결·인사를 다룬 묶음을 받고, 묶음마다 섹션 순서·섹션 안 중요도 순으로 가장 앞선 기사만 남긴다. 같은 주제 범주의 다른 사건·새 사실을 담은 다른 단계는 묶지 않게 지시. 재검증 뒤에 돌리는 이유: 먼저 돌리면 남긴 기사가 재검증에서 빠질 때 같은 사건의 다른 매체 기사까지 이미 지워져 사건 전체가 누락된다(2026-12-19 Sourcery PR #14 지적 반영). 키가 없거나 호출 실패·응답 형식 이상(`duplicate_groups`가 배열이 아님)이면 건너뜀(그레이스풀 스킵). config `final_duplicate_check: false`로 끔. 분류 지시문 규칙 8에도 '상한이 없어도 규칙 2를 섹션 가리지 않고 엄격 적용'을 명시
- 섹션별 기사 수: **정원 없음**(2026-12-19 사용자 지시 "선별되는 기사를 모두 포함", config `section_limits: {}`). 지시문 규칙 8이 "상한 없이 섹션 정의·편집 규칙을 통과한 기사는 모두 싣고, 통과하지 못한 기사는 섹션이 비더라도 싣지 않는다"로 바뀐다. 분류 응답은 기사 id 배열이라 출력 토큰 부담이 작고, 텔레그램은 4,000자 단위로 자동 분할 발송. `section_limits`에 섹션 키별 숫자를 넣으면 다시 상한이 적용된다(이전 값: 특검 5 / 국방 일반 6 / 북한·한미 4 / 방산 4 / 국제 4 / 국회·정부 4 / 법조 일반 4 / 사법기관 5 / 수사기관 8 / 평석 3 / 판결 3)
- **기사 엄선**(`curation`, `src/curation.py`, 2026-12-25 사용자 결정 — 선택 기능, 기본 꺼짐, 이 저장소 운영은 켬): 정원 폐지와 후보 확대 뒤 뉴스 섹션(특검~판결)이 하루 82~156건(12-21~25)으로 늘어 수작업본(하루 약 41건)의 약 3배가 됐다. 사용자 결정: 선정 기준을 강화하고, **섹션별 수는 정하지 않되** 총량이 60건을 넘으면 각 섹션에서 중요도가 떨어지는 기사를 더 뺀다. `curation.enabled: true`면 세 곳이 달라진다.
  - ① 분류 지시문 규칙 8(`classify._limits_rule`): "통과한 기사는 모두 싣는다" 대신 **주요 뉴스**(독자가 오늘 업무상 알아야 하는 것 — 법령·제도·정책의 변화, 수사·기소·재판·징계의 진전, 법리적으로 의미 있는 판결·결정, 군 사건·사고와 군·안보 상황의 실질적 변화, 주요 인사)와 **관심 뉴스**(독자층이 주목할 만한 것 — 관심이 큰 사건의 새 진전, 직무에 닿는 쟁점을 짚은 단독·분석·해설)만 싣게 한다. 군·법조와 무관한 일반 사건·사고, 단순 동정·발언·행사, 직무 관련성이 낮은 해외·일반 행정 소식은 싣지 않는다. 같은 쟁점을 둘러싼 여러 기사(한 탄핵안을 둘러싼 각계 반응, 한 전쟁의 날짜별 전황)는 사건이 달라도 핵심 진전 1~2건만 남긴다 — 쟁점은 좁게 본다(피고인·재판·수사·법안이 다르면 같은 사건군이어도 별개의 쟁점). 규칙 12(국방·특검의 새 주제는 매체 수와 관계없이 싣는다)보다 우선한다. `total_limit`이 있으면 "모든 섹션을 합쳐 N건을 넘기지 않고, 넘으면 섹션을 가리지 않고 중요도가 가장 낮은 기사부터 뺀다"를 더한다 — 섹션을 넘나드는 중요도 비교는 본문을 본 모델만 할 수 있어 여기서 맡긴다.
  - ② 주제 누락 점검 지시문(`coverage._prompt`): "독자가 오늘 꼭 알아야 할 주요 주제만 고른다" 한 줄을 더한다. 없으면 이 단계가 ①에서 중요도가 낮아 뺀 주제를 "다루지 않은 주제"로 되살린다.
  - ③ 총량 상한 보장(`curation.trim_to_total`, `main.generate`): 주제 누락 점검·최종 중복 점검·보충 매체 추가가 끝난 뒤, 전문 블로그 글을 포함한 총 기사 수가 `total_limit`을 넘으면 넘는 만큼 뺀다. 각 섹션의 **뒤 순위부터**, 섹션 사이 배분은 **섹션 크기에 비례**(최대 잔여법)해 분야 구성을 유지한다. 빼지 않는 것: 주제 누락 점검이 보탠 기사, 전문 블로그 글(블로그마다 1건), 섹션당 최소 1건 — 그래서 상한에 닿지 못하면 경고를 남기고 뺄 수 있는 만큼만 뺀다. 뺀 기사는 로그(`총량 상한 N건 초과 — M건 제외`, 기사별 `총량 상한 제외 […]`)와 `out/trace.json`(단계 `총량 상한 제외`)에 남는다. 코드는 섹션 사이의 중요도를 비교하지 못한다. 분류 모델에는 `total_limit`(60건)을 그대로 주고 주제 누락 점검이 그 뒤에 최대 `max_additions`(운영 5건)를 보태므로, 모델이 60건을 꽉 채운 날에는 점검이 보탠 수만큼 분류가 고른 기사(각 섹션의 꼴찌)가 이 단계에서 빠진다. 모델이 여유를 두고 고른 날에는 아무것도 빼지 않는다.
  - 설정 값 검증: `total_limit`이 0 이상의 정수가 아니면 수집을 시작하기 전에 설정 오류로 끝난다. 켰는데 `total_limit`을 적지 않으면 60이 적용된다(덮어쓰기 파일은 최상위 키를 통째로 바꾸므로 `curation: {enabled: true}`만 적으면 기본 설정의 값이 사라진다 — 그때 상한이 조용히 없어지지 않게 코드가 같은 기본값을 둔다, `curation.DEFAULT_TOTAL_LIMIT`). `0`이면 총량 상한 없이 ①②만 적용한다. `section_limits`와 함께 쓰면 둘 다 적용된다.
  - 꺼져 있거나 키가 없으면 두 지시문과 생성 결과가 이전과 같다(지시문은 불러 쓰는 실행과 함께 쓰는 코드다 — 규칙 8의 이전 문구는 시험이 글자로 고정하고, 주제 누락 점검 지시문은 엄선 줄이 붙지 않는 것을 시험한다. 독립 검토가 이전 커밋과 바이트 단위로 같음을 확인했다).
  - 운영 값(`config.operating.yaml`): `curation: {enabled: true, total_limit: 60}`, `coverage_audit.max_additions` 20 → 5.
  - 한계: 실제 모델로 돌려 본 적이 없다(이 변경의 효과는 병합 뒤 첫 실행의 발송본으로 확인). 모델 비교 측정(`model-eval`)은 기본 설정(엄선 꺼짐)으로 돌고 심사 기준도 "통과한 기사는 모두"라, 엄선 기준에서의 모델 간 우열은 재지 않았다. 엄선은 재현율과 맞바꾼다(리스크 표)
- 분류 응답은 섹션 키별 기사 id 배열뿐이다. 한 줄 요약(`daily_summary`)은 만들지 않는다(2026-12-25 사용자 지시로 제거 — 발송본에 실리지 않던 출력이라 지시문·JSON 스키마·응답 검사에서 모두 뺐다)

### 3.4.1 오늘의 주요 일정 (`src/schedules.py`, 2026-12-18)
- 매일 같은 매체가 같은 제목 형식으로 내는 일정 기사를 LLM 없이 제목 정규식으로 찾는다(config `schedules`, 표기 순서 = 목록 순서)
  - (월요일만) 이번주 법조 일정 — 법률신문 `(이번주 법조 일정) …`(일요일 07:00 게재, 검색 범위 48시간, 기사 제목 그대로 표기)
  - 법조 — 뉴시스 `[오늘의 주요일정]법조(12월18일 금요일)`(06:00) / 사회 — 뉴시스 `[오늘의 주요일정]사회(…)`(06:00)
  - 국회 — 뉴스1 `[오늘의 국회일정] (18일, 금)`(05:00), 없으면 연합뉴스·뉴스핌의 같은 제목 / 정치·정부 — 뉴스1 `[오늘의 주요일정] 정치·정부 (18일, 금)`(05:00)
  - 인사 — 경향신문 `오늘의 인사-…`(전날 오후), 없으면 이데일리 `오늘의 인사 …`
- 후보: 네이버 검색(키 있을 때) + `feeds`(언론사 RSS — 구글이 뉴시스 일정 기사를 거의 색인하지 않아 뉴시스 사회 RSS `https://www.newsis.com/RSS/society.xml`를 본다. 뉴시스 법조 일정 기사의 `article:section`도 '사회') + 구글 뉴스 검색. `{m}`·`{d}`를 오늘 월·일로 바꾼 제목 정규식과 허용 매체(앞일수록 우선)로 1건 선택
- 표기: `• 라벨(매체 약칭) : 링크`, `show_title`이면 `• 기사 제목 : 링크`, 못 찾으면 `• 라벨 : 확인 못 함`(추측 금지). 이어서 고정 링크(주요사설)
- 한계: 일정 기사는 05:00~06:00에 올라오므로 생성 시각이 그보다 이르면 '확인 못 함'이 된다(§6)

### 3.5 조판 (Formatter) — `src/format_newsletter.py`
- 과거 작성 사례 포맷 재현: `🗞️ ['26. 8. 1.(금) 국방·법무 주요 뉴스 브리핑] 🗞️`, 섹션 이모지, `• 제목(언론사)` + 링크, 말미 `//끝//`
- (2026-12-22) **고정 링크**(`pinned_links`): 지정 섹션의 `position`번째에 `✅ 제목`과 링크를 매일 싣는다(기사가 모자라면 맨 끝, `until` 날짜가 지나면 생략). 현재 법률신문 판사회의 캘린더를 [사법기관] 4번째에 고정
- (2026-12-18) 섹션 표기·순서를 변호사 수작업본에 맞춤(§3.4). 번호는 실린 섹션 순서대로 매긴다(평석 섹션이 비면 생략하고 뒤 번호를 당김 — 일정 5️⃣/6️⃣). 언론사는 `media_short` 약칭으로 표기(서울경제→서경, 머니투데이→머투 등)
- (2026-12-19) 간격을 수작업본(12-14~18)에 맞춤: 대제목(1️⃣…) 섹션이 끝나면 빈 줄 2개, 소제목(`[국방 일반]` 등) 기사가 끝나면 빈 줄 1개. 대제목 바로 뒤 빈 줄은 특검·국방·법조·일정 섹션에만 두고, 평석·판결 섹션은 제목 다음 줄에 바로 기사를 싣는다. 기사가 없는 소제목은 싣지 않는다. 마지막 섹션 뒤에는 빈 줄 1개를 두고 `//끝//`
- 산출물 2종:
  - `newsletters/YYYY-MM-DD.md` — 저장소에 커밋되는 전문 아카이브
  - `out/newsletter.txt` — 텔레그램 발송용 전문(아카이브와 같은 내용)
- (2026-12-25) **정적 웹 아카이브·RSS 피드**(`scripts/build_site.py`, `.github/workflows/pages.yml`): 커밋된 `newsletters/*.md`를 표준 라이브러리만으로 읽어 최신호 첫 화면(`index.html`), 호별 고유 페이지(`issues/YYYY-MM-DD.html`), 제목·날짜 검색 색인(`search-index.json`), RSS 구독 안내 페이지(`rss.html`), RSS 2.0 피드(`feed.xml`, 최신 30호), `sitemap.xml`을 `out/site/`에 빌드해 GitHub Pages(`https://stevelee0119.github.io/newsletter_v2/`)에 배포한다. 각 호 화면에는 카톡·텔레그램 붙여넣기용 원문(제목+URL) 전문 복사·섹션별 복사와 단톡방·SNS용 핵심 5건 요약+고유 주소 복사 버튼을 두고, 상단 `RSS 구독` 버튼은 리더 앱(Feedly·Inoreader·기본 앱) 바로가기·피드 주소 복사·슬랙 `/feed subscribe` 명령어 복사 안내 창(`rss.html` 겸용)을 연다. 카카오톡 등에 링크를 붙일 때 나오는 미리보기를 위해 모든 HTML 페이지에 표지 그림(`og-cover.png`, 1200×630, 전 페이지 공통)을 절대 주소의 `og:image`(형식·크기·대체 문구 포함)와 `twitter:card=summary_large_image`로 지정하고, 빌드가 `scripts/site_assets/og-cover.png`를 결과물 최상위로 복사한다(원본은 글자를 외곽선으로 바꾼 `og-cover.svg`; 그림을 바꿀 때는 메신저가 옛 미리보기를 보관할 수 있어 파일 이름도 바꾼다). `daily-newsletter`는 `GITHUB_TOKEN` + `[skip ci]`로 커밋하므로 `push` 외에 `workflow_run`(`daily-newsletter` 성공 완료 시)으로도 자동 배포하며, 운영 파이프라인·`run.yml`·텔레그램 발송 본문에는 영향을 주지 않는다

### 3.5.1 조간 1면 톱 — 삭제(2026-12-25)
- 2026-12-14~12-25 발송본 말미(일정 다음)에 10개 조간의 A1면 첫 기사 제목을 실었던 섹션. 사용자 지시(2026-12-25)로 기능을 삭제했다: 모듈 `src/frontpage.py`, 조판의 해당 섹션, 설정 키 `frontpage`, 시험용 명령 `python -m src.main frontpage`. 발송본은 `🗓️ 오늘의 주요 일정 종합`에서 끝난다
- 남긴 것: 예전 발송본에는 섹션이 남아 있으므로, 발송본을 읽는 코드는 그 줄 형식(`• 신문명 | 제목`)을 계속 처리한다 — 최근 발송본 제목 추출(`main._NON_ARTICLE_LINE`), 웹 보관소 생성(`scripts/build_site.py`)
- 불러 쓰는 쪽: 덮어쓰기 파일에 `frontpage`가 남아 있으면 "모르는 설정 키" 경고만 뜨고 동작에는 영향이 없다(시험이 확인). 받는 사람에게 보이는 변경이라 `CHANGELOG.md` v1.0.1에 적었다

### 3.6 신선도 재검증 (`filter_resolved_freshness`) · 기발송 차단 (`filter_previously_sent`)
Google News의 `pubDate`는 원문 재크롤링 시점으로 갱신되어 실제 발행일보다 최신으로 표시되는 경우가 있다(2026-12-18: 2026-05-06 JTBC 영상 기사의 `pubDate`가 `2026-12-17 11:08 GMT`로 내려와 유입. 12월 JTBC `/video/` 링크 19건 중 12건이 24시간 초과 기사였고 3건은 이틀 연속 수록). 기준 시각은 파이프라인 시작 시각(`now`), 컷오프는 `now - lookback_hours`.

판정 순서:
1. **`page_published`(시각)** — 컷오프 이전이면 제외(여유 없음)
2. **`page_published_date`(원문의 날짜만 있는 값)** — 컷오프가 속한 KST 날짜보다 앞이면 제외
2-1. **`naver_published`(네이버 검색 API의 `pubDate`, 네이버가 기사를 받은 시각)** — 네이버로 들어온 기사에서 1·2가 모두 없을 때만, 1과 같은 기준(2026-12-19 추가: GitHub 실행 서버에서 `n.news.naver.com` 페이지를 못 읽어 네이버 기사 144건이 '확인 불가'로 빠져 최종 선정이 27건으로 줄었음)
3. **URL 발행일**(`YYYYMMDD`·`YYYY-MM-DD`·`YYYY/MM/DD`, 앞이 숫자가 아닐 것, 오늘 기준 400일 이내만 인정해 숫자 ID 오인 방지) — 위 날짜에서 **하루 더 여유**. URL 날짜는 원문 최초 등록일이라 실제 게재보다 앞설 수 있기 때문(실측: 아시아경제 URL 12-08 → 입력 12-09 07:53, 연합뉴스 `AKR20261209…` → 게재 12-17)
4. 셋 다 없으면 **미확인** — `drop_unverified=True`면 제외(fail-closed), 아니면 유지

적용 시점(`generate()`):
- **분류 전(resolve_links 직후)**: `filter_previously_sent`(최근 `history_dedupe_days`일 발송본, 당일 파일 제외 — 강제 재생성 대비)로 이미 실린 URL을 빼고(스킴·`www.`/`m.`·`/amp` 경로·끝 슬래시 정규화), `filter_resolved_freshness(drop_unverified=freshness_drop_unverified, defer_unresolved=True)`로 **과거로 확인된 기사**와 **원문은 열렸지만 발행일 표기가 아예 없는 매체 기사**(2026-12-18 사용자 지시: 이런 매체는 대상에서 제외)를 뺀다 — LLM 분류의 섹션 정원을 차지하지 못하게 함. 원문 링크가 아직 `news.google.com`인(미복원) 미확인 기사만 최종 링크 복원 재시도 기회를 위해 남김
- **최종(분류·미복원 링크 재시도 후)**: `drop_unverified=freshness_drop_unverified`(기본 `true`)로 재판정 — 복원 재시도 후에도 발행일을 확인 못 한 기사까지 제외
- 2026-12-10~18 발송본 307건 재판정 실측: 24시간 초과로 확인돼 빠지는 기사 7건(모두 JTBC `/video/`, 5월 기사 포함), 미확인 제외 7건(구글 링크 미복원 2, 홈페이지·게시판·법무법인 홍보 페이지 등 4, 날짜 표기 없는 소규모 매체 1)
- 보조: 2단계(Gemini)·3단계 분류 LLM 입력에 오늘 날짜(KST)와 기사별 `published`(원문 발행 시점)를 넣어, 발행일이 오늘·전날보다 앞이면 과거 기사로 빼도록 프롬프트에 명시(수집 범위가 하루를 넘는 호는 실제 수집 기간을 기준으로 준다 — §3.9)

### 3.7 발송 (Deliverer) — `src/deliver.py`
- **텔레그램 (유일 채널)**: 봇 API로 **전문(full text)** 발송 (4,000자 상한 기준 완결된 기사 항목·섹션 경계 단위로 분할해 제목-URL 분리나 빈 섹션 헤더 고립을 방지하고, 다중 청크 전송 시 청크 간 0.5초 간격 유지 및 청크별 지수 백오프 재시도 적용)
- **강조 표시(2026-12-24)**: 아카이브(`newsletters/*.md`)는 플레인 텍스트로 유지하고, 텔레그램 발송 시에만 `parse_mode: "HTML"`로 변환(`html.escape` 적용)해 기사가 아닌 최상단 제목(`🗞️ […] 🗞️`), 대제목(`1️⃣ …`~`9️⃣ …`), 소제목(`[국방 일반]` 등), 끝 표시(`//끝//`)를 `<b>…</b>`로 진하게 표시한다. 재발송(`resend=true`)에도 동일하게 적용된다
- **HTTP 자동 재시도**: 텔레그램 호출은 `ConnectionResetError`·`Timeout` 등 일시적 네트워크 오류 및 HTTP `429`/`5xx` 응답 시 새 TCP 연결(`Connection: close`)로 최대 4회 지수 백오프(1.5→3.0→6.0초, `429`는 `Retry-After`/`retry_after` 우선) 재시도
- **당일분 재발송**: `workflow_dispatch`에서 `force=false`, `resend=true`면(env `RESEND_ARCHIVE`) 재생성 없이 기존 `newsletters/YYYY-MM-DD.md` 아카이브를 텔레그램으로 다시 보낸다
- 텔레그램 발송이 실패하면 워크플로 실패 처리

### 3.8 스케줄링 (06:20 트리거 + 즉시 발송, 2026-11-26 조정·2026-12-12·2026-12-19·2026-12-21 시각 변경)
GitHub Actions `schedule` 이벤트는 `workflow_dispatch`(API 직접 트리거, 실측 수 초 내 시작)와 달리 별도의
지연된 큐를 타는 것으로 실측 확인됨(2026-08-02~07 실측 지연 53→53→66→73→80→92분+로 계속 악화,
목표 시각을 05:40→05:27로 앞당겨도 지연 폭 자체는 줄지 않음 — 즉 목표 시각과 무관한 큐 정체).

이 지연을 흡수하려고 2026-08~09월에는 "05:27~05:55 4회 분산 트리거 + 06:28까지 대기했다가 발송 +
06:45 백업 크론"으로 설계했으나, 복잡도 대비 지연 자체를 줄이지는 못해(지연 발생 시 어차피 늦게
수신) 단순화함:

1. **단일 트리거**: UTC 21:20 (KST 06:20) 1회만 실행. 2026-12-21 사용자 지시로 06:47에서 옮김 — 06:30 아침 브리핑 전에 생성되도록. 그 전 2026-12-19 사용자 지시로 05:07에서 06:47로 옮김 — 05:00·06:00에 게재되는 일정 기사·조간 기사를 수집 범위에 넣기 위함(리스크 표 "변호사 수작업본과의 차이" (1)). 그 전 2026-12-12에 05:30에서 05:07로 옮김 — GitHub가
   정각·30분처럼 실행이 몰리는 시각에 `schedule` 지연이 커진다고 안내하므로 몰리지 않는 분으로 조정(효과는 관찰 중)
2. **즉시 발송**: `generate()` 완료 직후 대기 없이 바로 `send()` 호출 — 더 이상 특정 목표 시각까지
   기다리지 않음. 즉 `schedule` 지연이 없으면 06:25 전후 수신, 지연되면 그만큼 늦게 수신(보장 없음)
3. `workflow_dispatch`로 수동 실행 가능 (스케줄 지연과 무관하게 즉시 시작됨)
4. 근본 해결책으로는 외부 스케줄러(예: cron-job.org)가 `workflow_dispatch` REST API를 직접 호출하는
   방식이 검토됐으나(`schedule` 큐를 완전히 우회) 외부 서비스 의존성 추가가 필요해 미적용 — 현재는
   단순 단일 스케줄 유지
5. (2026-12-26 확인) 실행 기록(12-19~25)상 정시 실행은 매일 21:30 UTC경 `workflow_dispatch`로 들어오고, `schedule` 이벤트는
   네 시간쯤 늦게 와 당일분이 있어 건너뛴다. 그래서 쉬는 날은 cron에서 빼지 않고 프로그램이 판단한다(§3.9) — cron만 고치면
   수동 실행으로 들어오는 주말 실행을 막지 못한다

### 3.9 쉬는 요일·날짜와 쉰 다음 첫 호 (`rest_weekdays`·`rest_dates`, `src/rest_days.py`, 2026-12-26·27 사용자 지시)
사용자 지시: 한국 기준 토·일요일에는 뉴스레터를 내지 않고, 쉰 다음 첫 평일(월요일) 호가 쉰 날에 냈다면 다뤘을 범위까지 —
금요일 07시경부터 월요일 07시경까지 — 정리한다. 2027년 신정(1월 1일, 금요일)에도 쉬고, 1월 4일 월요일 호가
12월 31일 아침부터 1월 4일 아침까지(96시간) 정리한다.

- **설정**: 최상위 키 `rest_weekdays`(0=월 … 6=일의 정수 목록)와 `rest_dates`(YYYY-MM-DD 날짜 목록). 기본은 둘 다 `[]`(매일 발행 — 불러 쓰는 실행은 이전과 같다), 이 저장소 운영은 `[5, 6]`과 `["2027-01-01"]`(`config.operating.yaml`). 목록이 아니거나 범위를 벗어난 값, 모든 요일을 지정한 값, 날짜로 읽을 수 없는 값은 수집 전에 오류로 끝낸다. YAML에서 따옴표 없는 날짜는 날짜 객체로 읽히므로 두 형태 모두 받는다.
- **쉬는 날**: 실행 시각의 KST 요일이 `rest_weekdays`에 있거나 KST 날짜가 `rest_dates`에 있으면 `generate()`가 수집 전에 끝낸다(산출물이 없어 커밋·발송 단계도 건너뛰고 워크플로는 성공으로 끝난다). `force`로도 만들지 않는다 — 매일의 정시 실행이 `workflow_dispatch`(force 기본값 `true`)로 들어오기 때문이다(§3.8의 5). 그날 꼭 내야 하면 env `RUN_ON_REST_DAY=true`(`newsletter.yml` 수동 실행 입력 `run_on_rest_day`)로만 연다. `run.yml`에는 이 입력을 두지 않는다(공개 입력은 v1 약속 — 불러 쓰는 쪽은 설정을 잠시 바꿔서 낸다).
- **쉰 다음 첫 호**: 오늘 바로 앞에 이어진 쉬는 날 가운데 발송본(`newsletters/YYYY-MM-DD.md`)이 없는 날 수 `n`(최대 6)을 세어, 이번 실행에서만 `lookback_hours`를 `설정값 + 24×n`으로 넓힌다(월요일 = 72시간: 금 06:20경 ~ 월 06:20경). 쉬는 날에 `run_on_rest_day`로 냈다면 그날은 세지 않는다. 다만 수집 기간은 실행 시각에서 거꾸로 세므로, 평소 발행 시각보다 늦게 낸 만큼 어느 호에도 실리지 않는 구간이 생긴다(예: 일요일 15시에 내면 그 호는 금 15시부터 다루고 월요일 호는 일 06:20경부터 다뤄, 금 06:20~15:00이 빈다). 그런 실행은 로그에 `쉬는 날 수동 발행 — …` 경고를 남긴다. 평일의 늦은 수동 실행에도 같은 성질이 있다(이전부터의 동작).
- **넓어진 범위를 따르는 곳**: 수집 시효(구글·네이버·2차 동적 검색·전문 블로그), 구글 검색어의 기간(`when:Nd`), 네이버 키워드당 쪽 수(`max_pages × 일수`, API가 주는 최신 1,000건 = 10쪽까지), 신선도 재검증(분류 전·최종), 2단계·3단계 지시문의 과거 기사 기준('오늘·전날' 대신 시작일~오늘. 3단계 규칙 4에는 "이 기간에 처음 보도된 사실은 과거 기사가 아니다"와 "이미 지난 날짜의 일정을 미리 알리는 예고 기사는 우선하지 않고 결과 기사를 싣는다"를 덧붙인다), 재보도 판단용 최근 발송본 제목(`history_context_days + n`일). 실제 기간은 로그 `수집 기간: 시작 ~ 끝 (KST, N시간)`으로 남긴다.
- **1단계 로컬 중복 제거**: 수집 범위가 하루를 넘는 호에서는 발행 시각이 24시간 넘게 떨어진 기사를 묶지 않는다(`_SAME_ISSUE_HOURS`). 1단계는 제목이 비슷하면 묶고 매체 순위로 대표를 고르므로, 사흘치에서는 금요일의 '영장 청구'가 일요일의 '영장 기각'을 흡수해 결과 기사가 사라졌다(독립 검토에서 실제 `dedupe()`로 재현). 매일 냈다면 서로 다른 호의 후보였을 기사는 남겨 두고, 2단계(`latest_stage_ids`)와 3단계 규칙 2('진행 단계가 가장 나중인 쪽')가 고르게 한다. 발행 시각을 모르는 기사와 하루 범위의 호는 이전과 같이 묶는다.
- **따르지 않는 곳**: 오늘의 주요 일정(§3.4.1)은 설정값 그대로다 — 그날의 일정만 싣는다. `candidate_limits`·`curation.total_limit`·주제 누락 점검 추가 수도 그대로다(월요일 호도 총량 60건).
- 수집 범위가 하루인 호의 검색어·지시문은 글자 하나 바뀌지 않는다(`tests/test_rest_days_collect.py`·`tests/test_rest_days_prompts.py`).
- **다루지 않는 것**: 법정 공휴일 자동 판정 — 쉬려는 날짜는 `rest_dates`에 직접 적는다. 실패해서 못 낸 평일의 몫 — 쉬는 요일·날짜만 센다.

---

## 4. 시스템 아키텍처

```
GitHub Actions (cron 06:20 KST 1회)
 ├─ 1. collect       : Google News RSS × 171 키워드 (+100건 포화 키워드 날짜 분할 검색, +선택 네이버 검색 API)
 │                     → 출처 정규화 + 주요 매체(media_rank)만 ──> 원시 기사 목록
 ├─ 1b. dynamic      : (선택) coverage 상위 사건 → Gemini 검색어(≤10) → 구글·네이버 2차 수집
 ├─ 2. dedupe        : 로컬 유사도 클러스터링(rapidfuzz+핵심어 겹침) + 우선순위 점수 순 상한 ──> 후보 ≤695건
 ├─ 3. resolve_links : 후보 전체의 원문 링크·본문 전체·실제 발행 시각 복원(병렬)
 ├─ 3a. expert feeds  : 해외 국제법 전문 블로그 RSS 최근 글을 후보에 추가(실패해도 계속)
 ├─ 3b. pre-filter    : 기발송 URL 제외 + 과거 기사·발행일 표기 없는 매체 기사 제외(미복원 구글 링크만 유지)
 ├─ 4. gemini dedupe : (선택) 본문 기반 중복 묶기 + 과거 기사 판단
 ├─ 5. classify      : 분류 모델 1회 호출 (분류+중복/과거기사·최근 발송본 재보도 최종확인+정렬, JSON 강제)
 │                     운영: Claude Opus 5.6 → 실패 시 재전송 1회 → Gemini 4 Neon 대체(실행 페이지 경고) / 기본 설정: Gemini 4 Neon, 재시도만·대체 없음
 ├─ 5b. final dedupe : (선택) 최종 선정본만 Gemini로 다시 보여 섹션을 달리한 같은 사건 기사 제거(정원 폐지 대응)
 ├─ 6. freshness     : 최종 선정 기사 발행 시각 재검증(발행일 확인 불가 기사 제외)
 ├─ 6a. coverage     : (선택) 싣지 않은 국방·특검 기사에서 빠진 주제를 Gemini로 찾아 보탬 + 국방 3건 미만이면 국방일보로 보충
 ├─ 6a2. total limit : (선택, curation) 6a·5b·보충 매체 추가가 모두 끝난 뒤, 전문 블로그 글을 붙이기 직전 — 총 기사 수가 상한을 넘으면 각 섹션의 뒤 순위부터 섹션 크기에 비례해 제외
 ├─ 6b. schedules    : 정형 일정 기사(뉴시스·뉴스1·경향 등) 제목 정규식 검색(실패해도 본 흐름 계속)
 ├─ 7. format        : 뉴스레터 조판(일정 포함) ──> newsletters/YYYY-MM-DD.md 커밋
 └─ 8. deliver       : 생성 완료 즉시(대기 없음) 텔레그램(전문)
```

| 구성요소 | 파일 |
|---|---|
| 설정(키워드·섹션·상한·언론사순위·모델) | `config.yaml` |
| 수집·포화 분할 검색·매체 정규화/필터·링크복원·본문추출·신선도재검증 | `src/collect.py` |
| 네이버 뉴스 검색 API 수집(선택) | `src/naver.py` |
| 해외 국제법 전문 블로그 수집 | `src/expert_feeds.py` |
| 오늘의 주요 일정 정형 기사 검색 | `src/schedules.py` |
| 1차 로컬 중복 제거 + 2차 Gemini 콘텐츠 필터 | `src/dedupe.py` |
| 3차 분류 (최종 안전망; Claude 경로·Gemini 경로, 재전송·공급자 대체) | `src/classify.py` |
| 국방·특검 주제 누락 점검·보충 매체 | `src/coverage.py` |
| 기사 엄선 설정 해석·총량 상한 | `src/curation.py` |
| 쉬는 요일·날짜 설정 해석·쉰 날 수·수집 기간 계산 | `src/rest_days.py` |
| 조판 | `src/format_newsletter.py` |
| 발송 (텔레그램) | `src/deliver.py` |
| 오케스트레이션 (generate / send / run / paths) | `src/main.py` |
| 데이터 폴더 해석·설정 읽기와 덮어쓰기 | `src/settings.py` |
| 스케줄러(이 저장소의 매일 발송) | `.github/workflows/newsletter.yml` |
| 다른 저장소가 부르는 진입점(재사용 워크플로) | `.github/workflows/run.yml` |
| 생성·커밋·발송 단계(복합 액션, `run.yml`·`selftest.yml`이 사용) | `.github/actions/newsletter/action.yml` |
| PR 점검(단위 시험·배치 점검, 키 없음) | `.github/workflows/selftest.yml` |
| 버전 릴리스(수동 실행만) | `.github/workflows/release.yml`, `scripts/release_info.py`, `CHANGELOG.md` |
| 시험(`python -m pytest tests`) | `tests/test_recall.py`(누락 재발 방지), `tests/test_settings.py`, `tests/test_main_paths.py`, `tests/test_required_keys.py`, `tests/test_release_info.py`, `tests/test_contract.py`(`run.yml`의 secrets·inputs 이름과 기본값, 코드가 읽는 설정 키) |
| 모델 비교 실측 | `scripts/eval_models.py`, `.github/workflows/model-eval.yml` |

### 버전 호출·데이터 폴더·릴리스 (2026-12-25)

다른 사람이 자기 저장소에서 이 프로그램을 버전을 지정해 불러 돌리기 위한 구조. 운영자의 매일 발송(`newsletter.yml`)은 이 구조를 쓰지 않고 이전과 같이 돈다.

**호출 구조**

```
받는 사람 저장소의 .github/workflows/newsletter.yml  (schedule / workflow_dispatch, permissions: contents: write)
 └─ uses: stevelee0119/newsletter_v2/.github/workflows/run.yml@v1   ← 재사용 워크플로(on: workflow_call)
     ├─ actions/checkout            → data/     부르는 쪽 저장소 (config.yaml 선택, newsletters/)
     ├─ actions/checkout            → program/  이 저장소, 부른 버전 그대로
     │                                (repository: job.workflow_repository, ref: job.workflow_sha)
     └─ ./program/.github/actions/newsletter (복합 액션, mode: run)
         setup-python 3.12 → pip install → generate → selection-trace 업로드
         → data/에서 newsletters/만 커밋·푸시(HEAD:$GITHUB_REF_NAME) → send
         (모든 파이썬 단계: 작업 폴더 program/, NEWSLETTER_DATA_DIR=<workspace>/data)
```

- `run.yml`이 받는 값 — secrets: `GEMINI_API_KEY`(필수), `TELEGRAM_BOT_TOKEN`·`TELEGRAM_CHAT_ID`·`NAVER_CLIENT_ID`·`NAVER_CLIENT_SECRET`·`ANTHROPIC_API_KEY`(선택, 없으면 그 단계만 건너뜀). inputs: `force`(기본 `true`), `resend`(기본 `false`) — 뜻은 `newsletter.yml`의 수동 실행 입력과 같고, 둘 다 수동 실행(`workflow_dispatch`)일 때만 적용된다(예약 실행은 강제 재생성하지 않음). `newsletter.yml`의 수동 입력 `run_on_rest_day`(§3.9)는 `run.yml`에 없다. 동시 실행은 `concurrency: newsletter-run`으로 하나씩.
- 호출된 워크플로 안의 `actions/checkout`은 기본으로 **부르는 쪽** 저장소를 내려받는다. 그래서 프로그램은 `job.workflow_repository`·`job.workflow_sha`로 따로 내려받는다 — `@v1`이든 `@v1.2.0`이든 부른 버전의 코드가 돈다.
- 복합 액션에서는 `secrets`를 쓸 수 없어 키를 입력으로 넘긴다. 다른 계정에서 부를 때는 `secrets: inherit`를 쓸 수 없어 secret을 하나씩 적어 넘긴다.
- 호출된 워크플로는 부르는 쪽이 준 `GITHUB_TOKEN` 권한을 낮출 수만 있다 → 받는 사람 파일에 `permissions: contents: write`가 있어야 발송본을 푸시할 수 있다.
- 복합 액션이 `newsletter.yml`과 다른 점: 커밋 메시지 날짜가 KST 기준(`TZ=Asia/Seoul date`), 푸시 대상이 `main` 고정이 아니라 실행 중인 브랜치. 부르는 쪽 저장소에는 `newsletters/`만 커밋하고 프로그램 코드·`out/`은 커밋하지 않는다.
- 복합 액션의 `mode: check`는 `python -m src.main paths`만 실행한다(키·커밋·발송 없음, PR 점검용). `run.yml`의 공개 입력에는 시험 전용 스위치를 두지 않는다 — 공개 입력은 v1 약속 범위에 들어가 뺄 수 없기 때문이다.
- 실행 단계가 `newsletter.yml`과 복합 액션 두 곳에 있다. 한쪽을 바꾸면 다른 쪽도 함께 바꾼다(`CLAUDE.md` 릴리스 규칙).

**데이터 폴더 — `NEWSLETTER_DATA_DIR` (`src/settings.py`)**

| | 지정 안 함(이전과 동일) | 지정함 |
|---|---|---|
| 설정 | 프로그램 폴더의 `config.yaml` 전체 | 프로그램 기본 설정 위에 `<DATA>/config.yaml`을 덮어씀(파일이 없으면 기본 설정 그대로) |
| 발송본 | 프로그램 폴더의 `newsletters/` | `<DATA>/newsletters/` |
| 산출물 | 프로그램 폴더의 `out/` | `<DATA>/out/` |

- 빈 문자열·공백뿐인 값은 지정하지 않은 것으로 본다(GitHub Actions는 없는 값을 `""`로 넘긴다). 가리키는 폴더가 없으면 만들지 않고 변수 이름이 든 오류로 끝낸다(오타로 엉뚱한 곳에 쌓이는 것을 막음). 값이 프로그램 폴더 자신이면 덮어쓰기를 적용하지 않는다.
- 덮어쓰기 규칙: **최상위 키 단위로 통째로 바꾼다**(깊은 병합 없음). 중첩 항목 일부만 바꾸려면 그 최상위 키 전체를 적는다.
- 덮어쓰기 파일이 비었거나 주석뿐이면 덮어쓰기가 없는 것과 같다. 최상위가 `키: 값` 형식이 아니거나 YAML 문법이 틀리면 파일 이름이 든 오류로 끝낸다.
- 값 없이 키만 적은 항목(`keywords:`)은 무시하고 기본값을 유지하며 경고를 남긴다. 프로그램이 모르는 최상위 키는 경고를 남기고 그대로 적용한다(오타 발견용). 기본 `config.yaml`에는 없지만 코드가 읽는 선택 키(`claude_classify_attempts`·`claude_classify_retry_delay`·`classify_effort`·`classify_max_tokens`·`classify_thinking`·`gemini_classify_retry_delay`·`gemini_content_filter`)는 경고 대상이 아니다.
- **필수 키 조기 확인**(`classify.missing_classify_key`, `main.generate`): 설정을 읽은 직후, 수집을 시작하기 전에 분류에 꼭 필요한 키를 확인한다. `classify_provider: gemini`이고 `classify_fallback: false`인데(기본 설정) `GEMINI_API_KEY`가 없으면 `GEMINI_API_KEY가 없습니다 — 수집을 시작하지 않고 중단합니다`로 끝낸다 — 이전에는 수 분간 수집한 뒤 분류 단계에서 같은 원인으로 실패했다. Claude로 분류하거나 Claude로 대체할 수 있는 설정은 미리 판단하지 않는다. `run.yml`의 `required: true`는 secret을 넘겼는지만 보고 값이 있는지는 보지 않으므로 이 확인이 필요하다.
- `python -m src.main paths`: 설정·발송본·산출물 위치와 덮어쓴 키를 JSON 한 줄로 출력한다(키: `data_dir`·`default_config`·`override_config`·`override_keys`·`archive_dir`·`out_dir`·`operating_config`·`operating_keys`). 파일을 만들지 않고 네트워크를 쓰지 않는다. 데이터 폴더를 지정했을 때 `generate`는 시작할 때 `데이터 폴더: … (설정 덮어쓰기: …)`를 로그에 남긴다.

**운영 설정 파일 — `NEWSLETTER_CONFIG_OVERRIDE` (`src/settings.py`, 2026-12-25)**

이 저장소의 매일 발송만 기본 설정과 다른 값을 쓰기 위한 덮어쓰기 층이다. 기본 `config.yaml`을 바꾸면 불러 쓰는 사람의 기본값까지 바뀌므로(v1 약속 위반), 운영에만 적용할 값은 따로 둔다.

- 환경변수 `NEWSLETTER_CONFIG_OVERRIDE`가 가리키는 파일의 최상위 키를 기본 설정 위에 통째로 덮어쓴다. 상대 경로는 프로그램 폴더 기준이다. 빈 값은 지정하지 않은 것으로 보고, 가리키는 파일이 없으면 변수 이름이 든 오류로 끝낸다.
- 적용 순서: 기본 `config.yaml` ← 이 파일 ← 데이터 폴더의 `config.yaml`. 값 없는 키·모르는 키·형식 오류 처리는 데이터 폴더 덮어쓰기와 같다. `generate`는 이 파일이 적용되면 `운영 설정 덮어쓰기: <파일> (<키>)`를 로그에 남긴다.
- 지정하는 곳은 `newsletter.yml`의 작업 `env` 한 곳뿐이다(`NEWSLETTER_CONFIG_OVERRIDE: config.operating.yaml`). `run.yml`·복합 액션·`model-eval.yml`·시험·로컬 실행은 지정하지 않으므로 기본 설정 그대로 돈다(시험 `tests/test_operating_config.py`가 확인). 이것이 두 벌의 실행 단계(`newsletter.yml`과 복합 액션) 사이의 의도된 차이다.
- `config.operating.yaml`(이 저장소 운영값): `classify_provider: anthropic`, `model: claude-opus-5-6`, `classify_thinking: adaptive`, `classify_effort: high`, `classify_max_tokens: 64000`, `classify_fallback: true`, `claude_classify_attempts: 2`. 앞의 다섯 값은 실측한 조건(`scripts/eval_models.py`의 `O56-high`)과 같아야 하며 시험이 묶는다. 같은 파일의 그 밖의 운영값: 기사 엄선 `curation: {enabled: true, total_limit: 60}`, `coverage_audit.max_additions` 5(§3.4), 주말·신정 쉼 `rest_weekdays: [5, 6]`, `rest_dates: ["2027-01-01"]`(§3.9). 되돌리기: 모델만 되돌리려면 `config.operating.yaml`에서 분류 키 7개(`classify_provider`·`model`·`classify_thinking`·`classify_effort`·`classify_max_tokens`·`classify_fallback`·`claude_classify_attempts`)만 지운다. `newsletter.yml`의 그 `env` 줄을 지우면 운영 설정 전체(기사 엄선·주제 누락 점검 5건 포함)가 기본값으로 돌아간다.

**PR 점검 — `selftest.yml`**: `pull_request`(코드·시험·워크플로 경로가 바뀐 경우)와 수동 실행. `permissions: contents: read`. 두 작업: `unit`(`pip install -r requirements.txt "pytest>=8,<10"` → `python -m pytest tests`), `layout`(프로그램을 `program/`에 내려받고 `data/config.yaml`에 `lookback_hours: 12`만 둔 뒤 복합 액션을 `mode: check`로 실행해 위치·덮어쓴 키가 맞는지, 데이터 폴더와 프로그램 폴더에 파일이 생기지 않는지 확인). 키를 쓰지 않고 커밋·발송도 없다. `run.yml` 전체 경로(생성·데이터만 커밋·발송)는 시작용 저장소에서 수동 실행으로만 확인한다 — 이 저장소에서 키와 함께 끝까지 돌리면 운영 발송본을 덮어쓰고 운영 채팅으로 다시 발송하기 때문이다.

**버전 규칙과 릴리스 — `release.yml`, `scripts/release_info.py`, `CHANGELOG.md`**

- 태그 `vX.Y.Z`, 이동 태그 `v1`(최신 v1.x.y를 가리킴). 받는 사람의 기본 호출은 `@v1`, 고정하려면 `@v1.2.0`이나 커밋 SHA.
- **v1 동안 깨지 않는 범위**: 호출 경로(`.github/workflows/run.yml`), secrets·inputs의 이름과 의미, 데이터 폴더 구조, 덮어쓰기 규칙. 깨는 변경은 `v2`로 낸다. **약속하지 않는 범위**: 편집 기준(키워드·매체 목록·분류 프롬프트·모델) — v1 안에서 계속 바뀐다. 설정 키의 이름·형식을 바꿔 받는 사람의 덮어쓰기를 고쳐야 하는 변경은 `CHANGELOG.md`에 "설정 변경 필요"로 표시한다.
- `release.yml`은 `workflow_dispatch`만(입력 `version`: `1.0.0`, 시험판 `1.0.0-rc.1`, 앞의 `v`는 있어도 됨). 순서: 기본 브랜치인지 확인 → `python -m pytest tests` → `scripts/release_info.py`로 버전 형식(`X.Y.Z` 또는 `X.Y.Z-rc.N`)과 `CHANGELOG.md`의 `## vX.Y.Z` 항목 확인(시험판은 정식 버전의 항목을 본문으로 쓰고, 첫 줄에 시험판이며 `@v1`이 아니라 그 태그로 불러야 한다는 안내를 붙임) → 같은 태그가 있으면 실패(덮어쓰지 않음) → `gh release create`로 태그·GitHub Release 생성(본문은 CHANGELOG 항목, 시험판은 `--prerelease`) → 정식 릴리스일 때만 `v1`을 옮김.
- 공개 릴리스는 시험판을 포함해 사용자가 지시했을 때만 실행한다. 이 구조는 저장소가 공개로 남는 것을 전제한다.

### 주요 Python 의존성 (`requirements.txt`)
| 패키지 | 용도 |
|---|---|
| `requests` | HTTP (RSS, 링크 해석, 본문 fetch, 각 API 호출) |
| `PyYAML` | config.yaml 로드 |
| `rapidfuzz` | 1차 로컬 중복 제거 유사도 계산 |
| `anthropic` | Claude API (이 저장소 운영의 3단계 분류·측정 스크립트·`classify_provider: anthropic` 경로) |
| `google-genai` | Gemini API (2단계 콘텐츠 필터 + 3단계 분류) |
| `trafilatura` | 원문 페이지에서 본문 전체 추출 |
| `googlenewsdecoder` | 구글 뉴스 리다이렉트 링크 디코딩 |

### 필요한 GitHub Secrets
| Secret | 용도 | 필수 |
|---|---|---|
| `GEMINI_API_KEY` | Gemini API (2단계 필터 + 3단계 분류) | ✅ |
| `NAVER_CLIENT_ID` / `NAVER_CLIENT_SECRET` | NAVER API HUB Application의 Client ID / Client Secret — 네이버 뉴스 검색 API(수집 보강·일정 기사 검색, 2026-12-18, API HUB 이관 2026-12-19) | 선택 (없으면 건너뜀) |
| `ANTHROPIC_API_KEY` | Claude API — 이 저장소 매일 발송의 3단계 분류(Opus 5.6), 모델 비교 측정 | 이 저장소 운영 ✅ (없거나 실패하면 Gemini 4 Neon으로 대체되고 실행 페이지에 경고) · 불러 쓰는 실행은 선택 |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | 텔레그램 발송 | ✅ (없으면 발송 건너뜀) |

이 프로그램을 불러 쓰는 저장소(§4 "버전 호출")는 **자기 저장소에 같은 이름으로** 등록하고, 실행 파일의 `secrets:`에서 하나씩 넘긴다. `run.yml` 기준으로는 `GEMINI_API_KEY`만 필수이고 나머지는 선택이다.

### 주요 config.yaml 키
"운영"은 이 저장소 매일 발송이 `config.operating.yaml`로 덮어쓰는 값이다(§4 "운영 설정 파일"). 적지 않은 키는 운영도 기본값을 쓴다.

| 키 | 설명 | 기본값 |
|---|---|---|
| `model` | `classify_provider: anthropic`일 때 분류 Claude 모델 | `claude-sonnet-5-5` (운영 `claude-opus-5-6`) |
| `classify_provider` | 3단계 분류 공급자 `anthropic`/`gemini` (기본 config 값 `gemini`, 키 미지정 시 `anthropic`) | `gemini` (운영 `anthropic`) |
| `classify_fallback` | 주 공급자가 재시도까지 실패했을 때 다른 공급자로 대체할지. `classify_provider: gemini`는 `false`가 아니면 Claude(`model`)로 대체(키 미지정 시 대체), `classify_provider: anthropic`은 `true`일 때만 Gemini(`gemini_classify_*`)로 대체(키 미지정 시 대체 없음). 대체 없이 실패하면 예외 → 워크플로 실패. 측정 스크립트는 항상 `false` | `false` (운영 `true`) |
| `claude_classify_attempts` / `claude_classify_retry_delay` | Claude 분류에서 다시 보낼 만한 실패일 때 같은 모델로 보내는 총 횟수·첫 대기(초, 이후 2배) (선택) | `1` / `15` (운영 `2` / `15`) |
| `gemini_classify_attempts` / `gemini_classify_retry_delay` | Gemini 분류 일시 오류 시 같은 모델 재시도 횟수(총 시도)·첫 대기(초, 이후 2배) | `3` / `15` |
| `gemini_classify_model` / `gemini_classify_thinking_level` | `classify_provider: gemini`일 때 분류 모델·사고 수준 | `gemini-4-neon` / `MEDIUM` |
| `gemini_classify_thinking_level` | Gemini 분류 사고 수준(`thinking_config.thinking_level`) | `MEDIUM` |
| `gemini_content_filter` | `false`이면 2단계 Gemini 콘텐츠 필터 생략 | `true` |
| `final_duplicate_check` | 분류 뒤 선정 기사만 Gemini로 다시 보여 섹션을 달리한 같은 사건 기사 제거(§3.4) | `true` |
| `classify_thinking` | 분류 사고 설정 `off`/`adaptive` (선택) | `off` (운영 `adaptive`) |
| `classify_effort` | 분류 `output_config.effort` (선택) | 모델 기본값 (운영 `high`) |
| `classify_max_tokens` | 분류 출력 한도(사고 토큰 포함) | 8000 (운영 64000) |
| `gemini_model` | 2단계 콘텐츠 필터에 사용할 Gemini 모델 (config 현재값 `gemini-4-hydrogen`, 키 미지정 시 코드 기본값) | `gemini-4-hydrogen` |
| `lookback_hours` | 수집 시효(시간). 쉰 다음 첫 호는 그 실행에서만 `+24×쉰 날 수`로 넓어진다(§3.9). 24를 넘는 값을 직접 지정해도 구글 검색 기간·네이버 쪽 수·지시문의 기간이 따라간다 | 24 |
| `rest_weekdays` | 내지 않는 요일(0=월 … 6=일의 목록). 그날은 생성·발송하지 않고, 쉰 다음 첫 호가 쉰 날의 수집 범위까지 맡는다(§3.9) | `[]` (운영 `[5, 6]`) |
| `rest_dates` | 내지 않는 날짜(YYYY-MM-DD 목록). 요일 쉼과 같은 방식으로 건너뛰고 다음 호가 그 몫까지 맡는다(§3.9) | `[]` (운영 `["2027-01-01"]`) |
| `freshness_drop_unverified` | 발행일 확인 불가 기사 제외(fail-closed) — 분류 전(원문 복원된 기사)·최종(전체) | `true` |
| `history_dedupe_days` | 최근 N일 발송본에 실린 URL 재수록 금지(0이면 끔) | 7 |
| `history_context_days` | 최근 N일(달력 기준) 발송본 기사 제목을 분류에 넘겨 새 진전 없는 재보도 탈락(0이면 끔) | 2 |
| `candidate_limits` | 1차 중복 제거 후 카테고리별 후보 상한(`_priority_score` 높은 순 적용) | 특검55/국방320/법조220/판결75/평석25 |
| `priority_title_terms` | 후보 우선순위·보조 매체 판정에 쓰는 카테고리별 추가 제목 어휘(`keywords`와 합쳐 사용) | 국방 14개 |
| `supplement_media` | 군 관련 제목일 때만 받는 보조 매체(지역지) | 인천일보·경기일보·강원일보 |
| `expert_feeds` | 해외 국제법 전문 블로그 RSS(`name`·`url`·`pages`) | Articles of War, Just Security |
| `coverage_audit.enabled` / `max_pool` / `max_additions` | 국방·특검 주제 누락 점검 사용·점검 제목 수 상한·최대 추가 기사 수(§3.4) | `true` / 2000 / 20 (운영 `max_additions` 5) |
| `fallback_media.sources` / `min_defense` | 다른 매체 국방 기사가 이 수 미만일 때만 싣는 매체(§3.4) | 국방일보 / 3 |
| `pinned_links` | 섹션 안 고정 링크(`section`·`position`·`marker`·`title`·`url`·`until`, §3.5) | 판사회의 캘린더 |
| `dedupe_threshold` | 제목 편집거리 유사도 임계값(rapidfuzz, 0~100) | 82 |
| `dedupe_overlap_threshold` / `dedupe_min_shared_tokens` | 핵심어 겹침 비율 보조 판단 | 40 / 2 |
| `dedupe_distinctive_idf` / `dedupe_distinctive_max_df` | 특이 공유 어절 판단 임계값(idf)·최대 등장 건수(0이면 신호 끔) | 3.0 / 0 |
| `section_limits` | 섹션별 최대 기사 수(§3.4). 비우면(`{}`) 정원 없이 기준을 통과한 기사를 모두 싣는다 | `{}` |
| `curation.enabled` / `total_limit` | 기사 엄선(§3.4) 사용 여부 / 특검~판결 섹션 총 기사 수 상한(전문 블로그 글 포함, 켜고 적지 않으면 60, `0`이면 상한 없음) | `false` / `60` (운영 `true` / `60`) |
| `major_media_only` | `media_rank`에 있는 매체 기사만 수집 | `true` |
| `media_rank` | 주요 매체 허용 목록 겸 언론사 우선순위(중복 대표 선정) | 48개 |
| `media_aliases` / `media_domains` / `media_short` | 출처 표기 별칭→표준 이름 / 매체 도메인(구글 도메인 표기·네이버 원문 링크 대응) / 뉴스레터 표기 약칭 | — |
| `source_blocklist` | 수집 제외 언론사(`major_media_only: false`일 때) | `[]` |
| `split_saturated_queries` | 100건 포화 키워드 태평양시 날짜 분할 재검색 | `true` |
| `dynamic_search.enabled` / `top_clusters` / `max_queries` / `min_coverage` | 2차 동적 검색 사용·검색어 생성에 보여 줄 상위 사건 수·최대 검색어 수·사건 최소 보도 매체 수(§3.1) | `true` / 40 / 10 / 3 |
| `naver_search.enabled` / `naver_search.max_pages` / `naver_search.max_consecutive_failures` | 네이버 뉴스 검색 사용(키 있을 때)·키워드당 최대 쪽 수(쪽당 100건)·남은 요청을 건너뛰는 연속 실패 횟수 | `true` / 5 / 8 |
| `schedules` | 오늘의 주요 일정 정형 기사 목록(`label`·`query`·`title` 정규식·`sources`·`feeds`·`weekdays`·`window_hours`·`show_title`, §3.4.1) | 6개 |
| `fixed_links` | 뉴스레터 말미 고정 링크 | 주요사설(네이버) |

### 모델 비교 실측 — `scripts/eval_models.py`, `.github/workflows/model-eval.yml` (2026-12-12, `claude` 묶음 2026-12-25)
- 목적: 2단계·3단계 모델과 사고 설정, 2단계 생략안을 같은 날 같은 후보로 비교한다. 발송·커밋을 하지 않고 결과는 `out/eval/`(아티팩트 `model-eval-report`)에만 남긴다.
- 측정 보호(2026-12-12 추가, 2026-12-25 변경): `classify_fallback: false`로 돌려 한 조건이 다른 모델로 대체되지 않게 한다(서버 측 `fallbacks`도 쓰지 않는다). 수집 전에 조건에 나오는 모델마다 한 번씩 3건짜리 입력으로 3단계 경로를 실제 호출하고(사전 점검, 같은 모델을 쓰는 조건이 여럿이면 첫 조건의 설정으로), 심사 모델도 실제 채점 요청 형식으로 한 번 불러 보아 어느 하나라도 실패하면 중단한다. 3단계 조건이 입력으로 쓰는 2단계의 1회차가 실패하면 3단계 전에 중단한다(`aborted.txt`) — 실패한 2단계는 걸러지지 않은 후보를 그대로 돌려주기 때문이다. 3단계 뒤에는 성공한 실행이 하나도 없는 조건이 있거나 다른 모델로 대체된 실행이 있을 때만 심사 전에 중단하고(`aborted.txt`), 한 조건의 일부 실행만 실패했으면 성공한 실행만 채점해 실패를 보고서(`failed_runs`, `report.md`의 "실패한 실행")에 적는다. 3단계 결과(`stage3_raw.json`)와 조건별 조판본은 심사 전에 써 두어, 심사 도중 실행이 죽어도 비용을 치른 3단계 결과가 남는다. 심사 호출 한 건이 실패하거나 응답이 완결되지 않으면(거부·출력 한도·스키마 불일치·필수 항목 누락) 그 실행만 채점 없음(`unscored_runs`)으로 남기고 보고서는 만든다. 채점된 실행이 하나도 없으면 보고서를 쓴 뒤 실행을 실패로 끝낸다.
- 흐름: 수집 → 1차 중복 제거 → 본문 복원(공통 입력) → 2단계 조건(`gemini-3.8-flash`/`gemini-4-hydrogen`) → 3단계 조건(2단계 통과 후보: Sonnet 사고 끔·Sonnet adaptive low/medium·Haiku 5.5·Opus 5.5·Fable 5·Opus 5 effort medium·Gemini 4 Hydrogen·Gemini 4 Neon 사고 수준 MEDIUM, 2단계 생략 후보: Sonnet 사고 끔·Sonnet medium·Opus 5.5 medium — 모든 조건이 운영 코드 `classify`를 그대로 호출한다) → 심사 모델(기본 `claude-fable-5-2`, effort high)이 모델명 없이 채점(남은 중복·과거·무관·섹션 오류·중요 누락 건수, 종합 점수, 2단계 그룹·과거 판정 정답 여부).
- 심사 호출(2026-12-25): 요청을 후보 목록(공통 앞부분, 캐시 표시)과 조건별 편집 결과로 나눈다. 동시에 보낸 요청은 서로의 캐시를 읽지 못하므로, 후보 목록이 같은 호출 중 한 건을 먼저 보내 응답이 흘러나오기 시작한 뒤 나머지를 보낸다(`run_judges`). 먼저 보낸 호출이 응답을 시작하지 못하고 끝나면 캐시가 쓰이지 않은 것이므로 다음 호출을 대신 먼저 보낸다(3번까지) — 그대로 한꺼번에 보내면 모든 호출이 캐시 쓰기 값을 낸다. 캐시 쓰기는 입력 단가의 1.25배, 읽기는 Fable 5.2 기준 0.025배다. 실제로 읽힌 양은 보고서의 `judge_cache_write_tokens`·`judge_cache_read_tokens`로 확인한다.
- 보고서(2026-12-25): 3단계 표에 `판정오류합`(중복+과거+무관+섹션오류+중요누락을 실행별로 더한 값의 평균)과 `채점/실행` 열을 둔다. `현행일치`는 측정 기준 조건 `GN-medium`(기본 설정, 2026-12-25 전환 전의 운영 조건) 1회차와의 선정 일치도다(그 조건이 없는 묶음에서는 `S-off`, `report.json`의 `ref`·`overlap_vs_ref`). 3단계가 한 줄 요약을 만들지 않게 되면서(2026-12-25) 심사 항목과 표에서 요약 점수를 뺐다 — 그 전 측정의 종합 점수는 요약을 함께 본 값이라 이후 측정과 그대로 견줄 수 없다.
- 실행: `workflow_dispatch`만(API 키를 쓰므로 브랜치 push로는 실행하지 않음). 입력 `repeats`(기본 3, 스크립트가 1~5만 허용)·`eval_set`(`claude` 기본/`confirm`/`stage2`/`full`, 비었거나 모르는 값이면 전체 조건). Secrets는 `ANTHROPIC_API_KEY`·`GEMINI_API_KEY`와, 운영 생성 단계와 같은 수집 키 `NAVER_CLIENT_ID`·`NAVER_CLIENT_SECRET`을 쓴다(2026-12-25 추가 — 네이버 검색은 키가 없으면 오류 없이 빠지고, 운영 발송본 링크의 대부분이 이 경로에서 온다. 시험 `test_model_eval_gets_every_secret_the_production_generate_step_gets`가 운영 생성 단계가 받는 키를 측정도 받는지 확인한다). 기존 묶음(`confirm`·`stage2`·`full`)은 12-12 측정과 같은 후보 풀로 재도록 네이버 검색 없이 모으고, 조건도 그대로다(`full`은 13개 조건 — 5.6 조건은 `claude` 묶음에만 있다). 심사 모델 `EVAL_JUDGE_MODEL`·`EVAL_JUDGE_EFFORT`.
- `EVAL_SET=claude`(워크플로 기본, 2026-12-25): 3단계를 Claude로 바꿀지 판단하기 위한 측정 — 현행 `GN-medium`(Gemini 4 Neon, MEDIUM) 대 `O56-high`(`claude-opus-5-6`)·`S56-high`(`claude-sonnet-5-6`). Claude 두 조건은 `classify_thinking: adaptive`·`classify_effort: high`·`classify_max_tokens: 64000`으로 돈다(5.6 모델은 사고를 끌 수 없고 effort 기본값이 medium이라 명시한다). 입력은 운영(`src/main.py generate`)과 같은 순서로 만든다: 수집 → 2차 동적 검색 → 보충 매체 분리 → 1차 중복 제거 → 본문 복원 → 기발송 제외 → 분류 전 발행일 재검증 → 2단계(`gemini-4-hydrogen`) 1회. 네이버 키가 없으면 운영과 같은 후보를 모을 수 없으므로 시작하지 않고, 보고서에 2단계 입력 중 네이버 검색 건수(`stage2_input_naver`)를 적는다. 3단계에는 최근 발송 제목도 운영처럼 넘기고, 심사에게도 같은 제목 목록과 규칙(이미 발송한 사건의 새 진전 없는 재보도는 빼는 것이 맞다)을 준다 — 심사가 모르면 규칙대로 뺀 기사를 중요 누락으로 센다. 전문 블로그 글은 넣지 않는다. 2단계는 한 번만 돌리고 채점하지 않으며, 심사는 3단계 결과(조건 3 × 반복)만 한다. 운영의 입력 순서가 바뀌면 `eval_models.stage2_input`도 함께 고친다.
  - 판정 기준(결과를 보기 전에 정함): **Neon 이상** — 판정오류합 평균이 Neon 이하이고 종합 점수 평균이 Neon 이상이며 실행 오류(거부·형식 실패) 0건. **동급** — 차이가 판정오류합 1건 이내·종합 0.5점 이내(반복 3회로는 우열을 가릴 수 없는 범위, 전환 여부는 운영자가 정한다). **미달** — 그 밖, 현행 유지.
  - 1회 비용 추정(반복 3회, 후보 약 390건 가정, 실측 전): Claude 약 $12~16(Opus 5.6 ×3 약 $4~6.5, Sonnet 5.6 ×3 약 $2~3.3, 심사 ×9 약 $6) + Gemini 약 $3. 출력(사고 포함) 토큰은 가정이며, 심사 캐시가 읽히지 않으면 합계가 약 $30으로 는다.
  - 한계: 심사 모델(Fable 5.2)이 후보 둘과 같은 회사 모델이라 편향 가능성을 배제할 수 없다 — 조건별 조판본(`newsletter_<조건>_<회차>.txt`)을 사람이 함께 본다. 하루치 후보 3회 반복이라 변동이 크다(12-12의 두 측정에서 같은 조건인 2단계 경유 Neon의 오류 합이 2.5와 0.67로 갈렸다). Gemini 조건은 운영 코드가 일시 오류·차단·형식 이상에 같은 모델로 최대 3회까지 다시 시도한 뒤의 결과이고 Claude 조건은 1회 시도라, 실행 오류 건수는 이 차이를 감안해 읽는다(다시 시도한 횟수는 보고서에 남지 않는다). Opus 5.6은 30일 데이터 보관 설정이 필요해, 데이터 무보관(ZDR) 조직의 키로는 사전 점검에서 실패한다.
  - **3차 실측 결과(2026-12-25, run 51778801089, 커밋 8ca953d)**: 반복 3회, 2단계 입력 576건(네이버 검색 539건), 3단계 입력 375건, 심사 `claude-fable-5-2`/high, 실행 오류·미채점 0건.

    | 조건 | 판정오류합(심사, 실행별 → 평균) | 일관 재집계(실행별 → 평균) | 종합(10) | 선정 건수 | 3단계 $/회 | 지연 |
    |---|---|---|---|---|---|---|
    | `GN-medium`(당시 현행) | 1·3·3 → 2.33 | 1·4·4 → 3.0 | 7·7·7 | 112·102·106 | 0.736 | 140초 |
    | `O56-high` | 0·2·0 → 0.67 | 1·2·0 → 1.0 | 8·7·8 | 100·99·100 | 1.035 | 54초 |
    | `S56-high` | 1·2·3 → 2.0 | 3·4·7 → 4.67 | 7·8·8 | 80·78·80 | 0.602 | 94초 |

    - 판정(원 심사 수치 기준 — 아래 독립 검증에서는 지지되지 않았다): `O56-high`는 미리 정한 기준으로 **Neon 이상**(판정오류합 0.67 ≤ 2.33, 종합 7.67 ≥ 7.0, 실행 오류 0건). `S56-high`는 심사 합계로는 Neon 이하지만 재집계에서 뒤집힌다(4.67 대 3.0 — 선정이 약 80건으로 적어 누락이 많다).
    - 일관 재집계: 심사가 한 번이라도 지적한 11개 항목(중복 쌍 4·과거 1·무관 1·누락 5) 가운데 5개를 실행마다 다르게 적용했다. 재집계는 지적된 항목을 모든 실행에 똑같이 적용해 다시 센 산술이며 새 판정이 아니다. 재집계를 나누면 중복은 Neon 2.0·Opus 0.33·Sonnet 1.0, 중복 외는 Neon 1.0·Opus 0.67·Sonnet 3.67이다 — Opus의 우위(2.0건) 가운데 1.67건이 중복 건수 차이다.
    - 한계: ① 측정은 3단계 출력만 채점한다. 운영은 그 뒤에 주제 누락 점검과 최종 중복 점검(§3.4)을 더 거치므로, 중복에서 난 차이는 발송본에서는 더 작을 수 있다. ② 당시 3단계는 한 줄 요약도 만들었고 종합 점수는 요약을 함께 본 값이다(그 뒤 요약 제거). ③ 하루치 후보 3회 반복이고 심사가 후보 둘과 같은 회사 모델이다.
    - **독립 검증(2026-12-26)**: 측정 자료를 눈가림 묶음으로 만들어 다른 회사 모델(Google Gemini 계열 에이전트, Antigravity)에 재판정을 맡겼다. 검증자는 실행 결과를 열기 전에 기준표를 정하고 9개 실행에 같은 기준을 적용했다(열람 중 추가한 기준 3건은 표시해 전 실행에 다시 적용).
      - 확인된 것: 조건별 평균표, 일관 재집계의 산술, 원 심사가 11개 항목 중 5개를 실행마다 다르게 적용한 사실, 비용·공식 단가, 측정 범위의 한계. 원본 아티팩트와 바이트 단위로 같음.
      - **지지되지 않은 것: "`O56-high`가 Neon 이상"**. 독립 판정의 판정오류합 평균은 Neon 2.33 · Opus 3.67 · Sonnet 2.00, 종합(10)은 8.67 · 7.00 · 7.67이다. Opus의 열세는 거의 '무관' 판정에서 나온다 — 섹션 정의에는 맞지만 독자와 먼 기사(무인 전자담배 매장 고시, 공해 보호 총회)를 3회 모두 실었고, 정당 계파 공방 기사를 '판결' 섹션에 2회 넣었다. 원 심사는 같은 기사를 뺀 Neon 실행에는 '누락'으로 감점하고 '판결'에 넣은 Claude 실행은 감점하지 않았다(비대칭). 이 항목별 사실은 원본 `report.json`과 대조해 일치함을 확인했다.
      - 검증의 한계(검증자 기재 포함): 검증자가 Neon과 같은 회사 모델이다. 경계선 기사 3건을 오류에서 빼면 1.00 · 1.33 · 1.67로 박빙이다. 종합 점수는 수록 폭이 넓을수록, 요약이 좋을수록 높게 준 값인데 그 뒤 기사 엄선(총량 60건)을 켜고 요약을 없앴다. 두 측정 모두 하루치(성탄절)이고 엄선 이전 지시문 기준이다.
      - 결론: **이 자료로는 Opus와 Neon의 품질 우열을 가릴 수 없다.** 위 "Neon 이상" 판정은 원 심사 수치에 한정된 것으로 읽는다. 사용자 결정(2026-12-26): **Opus 5.6 유지**. 결정 때 보고된 사정은 품질 차이가 확인되지 않았다는 점, 비용을 Claude Max 크레딧으로 충당한다는 점, 응답 54초 대 140초, 그리고 Gemini 선불 크레딧이 소진된 날(실행 51855640363)에도 Claude 경로로 발송된 점이다. 확신이 필요하면 엄선 지시문·최종 발송본 기준으로 5~7일치를 두 회사 심사 또는 사람이 정한 정답표로 다시 잰다.
    - 측정 비용(보고서 기록분): Claude $12.14(심사 7.23 + Opus 3.11 + Sonnet 1.81), Gemini $2.87. 사전 점검·동적 검색 몫은 기록되지 않는다.
    - 결정(2026-12-25 사용자): 이 저장소의 3단계 분류를 `claude-opus-5-6`으로 바꾼다. 불러 쓰는 실행의 기본 설정은 Neon 그대로 둔다(§4 "운영 설정 파일"). 측정 묶음의 '현행' 기준(`GN-medium`)은 바꾸지 않았다.
- 2단계 실측(2026-12-12, run 48985398794, 후보 137건, 각 3회): 과거 기사 제외 중 심사가 최근 기사로 본 오판 flash 9/19(회당 3건)·hydrogen 2/11(회당 0.7건). 각 1회차 결과를 Neon에 넣은 최종본은 회당 오류 합 flash 4.33·hydrogen 3.33, 종합 6.0·6.33(차이는 변동 범위 수준). 2단계 정확도 차이와 월 약 +$5 비용을 근거로 hydrogen으로 전환했다.
- `EVAL_SET=stage2`: 2단계 flash 대 hydrogen 비교. 각 2단계 1회차 결과를 기본 설정의 3단계(Neon)에 넣고, 3단계 심사는 2단계 이전 전체 후보 기준으로 해 2단계가 잘못 뺀 중요 기사(중요 누락)·놓친 과거 기사(과거 잔존)가 점수에 반영된다. 2단계 각 조건은 반복 횟수만큼 따로 채점한다. 측정에서는 `gemini_content_filter`를 강제로 켜고, 2단계 토큰 사용이 0이면(필터 미실행) 실패로 기록해 중단한다. 기사는 2단계 이전 위치(`_eval_idx`)로 되돌려 채점하고, hydrogen 3단계 입력은 `candidates_stage3_input_hydrogen.json`으로 남긴다. 실행: Actions → model-eval → Run workflow(`eval_set=stage2`).
- `EVAL_SET=confirm`: Neon 확정 전 확인 측정 — 2단계 통과+Neon, 2단계 생략+Neon, 2단계 생략+Opus 5.5 medium, 반복 3회. 3단계는 운영 코드(`classify`)를 그대로 호출한다.
- 측정의 한계: 2단계 과거 기사 판정은 필터가 표시한 기사의 정답 여부만 채점해, 필터가 놓친 과거 기사(재현율)는 지표에 없다. 3단계 채점은 심사 모델 판단이며 사람이 확인한 정답이 아니다.
- 1차 실측(2026-12-12, run 48960700960): 3단계 오류 합계(심사 기준) Sonnet 사고 끔 11 · Gemini 4 Neon medium 2.5 · Opus 5.5 medium 3 · Gemini 4 Hydrogen medium 3.5 · Haiku 5.5 25. 2단계 생략은 품질 차이 없음(Sonnet 10.5 vs 11, Opus 4 vs 3). flash 2단계는 정상 기사 1건을 2회 모두 과거 기사로 오판.
- 한계: 심사도 LLM 판단이므로 절대 정답이 아니다. 하루치 후보로만 잰다.

`src/dedupe.py`의 `CONTENT_EXCERPT_CHARS`(기본 500) — 2단계·3단계 모델에 넘기는 본문 발췌 길이. 코드 상수이며 config.yaml에는 없음(비용에 직접 영향, §6 참조).

---

## 5. 비기능 요구사항

- **비용**(2026-12-25 기준): 인프라 0원(공개 저장소 기준 Actions 무제한). 유료 결제(자동 충전) 전제.
  - Claude(3단계 Opus 5.6): 실행당 약 $1.04 → 월 약 $31. 3차 실측(run 51778801089) 3회 평균이며 후보 375건·입력 약 22.7만 토큰 기준이다. 재전송이 일어난 날은 최대 2배가 든다. 운영자의 Claude Max 요금제 월 API 크레딧(약 $100, 2026-12-25 운영자 설명)으로 충당하는 것을 전제로 한 전환이다 — 크레딧이 저장소 키의 Console 조직에 적용되는지는 운영자가 확인한다(SETUP).
  - Gemini(보조 단계): 실행당 약 $0.93 → 월 약 $28. 운영 실행 51670376175(2026-12-24 21:34 UTC) 로그의 토큰 수에 측정 스크립트 단가를 곱한 값으로, 2단계 hydrogen $0.72 + 주제 누락 점검 $0.22다. 2차 동적 검색어와 최종 중복 점검은 토큰이 로그에 남지 않아 빠져 있다. 분류가 Neon으로 대체된 날은 Neon 몫(같은 실행 기준 $0.89)이 더 든다.
  - 전환 전: 같은 실행 기준 Gemini만 약 $1.83(3단계 Neon $0.89 포함) → 월 약 $55. 이전 문서의 '실행당 약 $0.50, 월 약 $15'(2026-12-12 실측)는 후보가 137건이던 때의 값이다 — 네이버 검색 추가(2026-12-18) 뒤 2단계 입력이 576건으로 늘었다(3차 실측)
- **토큰/시간 상한**: 후보 185건 상한(1차) → Gemini 4 Hydrogen으로 추가 축소 → 분류 호출 1회(운영: Claude 최대 2회, 그래도 실패하면 Neon 최대 3회 / 기본 설정: Neon 최대 3회). 본문 발췌는 `CONTENT_EXCERPT_CHARS`로 상한 고정
- **안정성**: RSS 개별 키워드 실패는 건너뛰고 계속, 링크 복원·본문 추출·발행시각 추출 실패는 각각 그레이스풀 폴백, 2단계 Gemini 필터 실패는 원본 후보로 계속 진행. 3단계는 이 저장소 운영에서 Claude Opus 5.6 → 같은 모델 재전송 1회 → Gemini 4 Neon 대체 순으로 넘어가고(대체되면 실행 페이지 경고), Neon까지 실패하면 워크플로 실패(GitHub 알림)로 드러낸다. 기본 설정(불러 쓰는 실행)은 Neon이 재시도 후에도 실패하면 대체 없이 워크플로 실패다. 이때 당일분은 발송되지 않으며, 다음 예약 실행이 자동으로 다시 보내지는 않으므로 수동 재실행(`force=true`)으로 복구한다(백업 크론은 2026-10-09 단순화로 제거 — §3.8)
- **보안**: 모든 키는 GitHub Secrets, 저장소에 평문 저장 금지. 불러 쓰는 경우 키는 부르는 쪽 저장소의 Secrets에만 있고, 이 저장소·릴리스·발송본에는 들어가지 않는다. 키를 쓰는 워크플로(`newsletter.yml`·`model-eval.yml`)는 PR·푸시로 돌지 않으며, PR에서 도는 `selftest.yml`은 키를 쓰지 않는다

---

## 6. 제약사항 및 리스크

| 리스크 | 내용 및 대응 |
|---|---|
| "가장 열람 많은 기사" 판단 | RSS는 조회수를 제공하지 않음 → **주요 언론사 순위 + 기사 상세도**를 대리 지표로 사용 |
| naver.me 단축링크 | 네이버 비공식 단축 API가 없어 재현 불가 → 언론사 원문 링크 사용 |
| **사용자 편집본 대조(2026-12-22)** | 편집본 기사 44건 중 33건은 같은 사건이 발송본에 있었고, 9건은 없었으며, 2건은 앞 단계·다른 측면 기사로 실렸다. 원인: (1) 후보 상한 — 대표 2,867건 중 531건만 통과하는데 매체 1곳만 보도한 조간 기사는 매체 순위로만 갈려 부고·환율 기사보다 뒤로 밀림(해병 1사단 작전권). (2) 진행 단계가 다른 제목의 병합(합참의장). (3) 지역지 제외(인천일보·강원일보·경기일보). (4) 해외 블로그 미수집. (5) 실행(06:31 수집) 뒤 게재(파이낸셜뉴스 06:45)나 법률신문 '판사회의 캘린더' 같은 비기사 페이지는 수집 대상이 아님(캘린더는 고정 링크로 수록). **대응**: §3.1 보조 매체·전문 블로그·키워드, §3.3 단계 구분·우선순위 점수·국방 상한, §3.4 주제 누락 점검. 구글 RSS만으로 재구성한 같은 시점 배치의 국방 대표 312건 중 순위: 1사단 작전권 244→59, 임시초소 312→67, 캠프마켓(경기일보) 308→40. 네이버 수집분이 더해진 실제 배치에서는 미확인. 이후 대조를 위해 기사별 도달 단계를 `out/trace.json`에 남기고 워크플로 아티팩트 `selection-trace`(14일 보관)로 올린다 |
| **변호사 수작업본과의 차이(2026-12-18 대조)** | 12-14~18 수작업본과 같은 날 발송본의 기사 일치는 4~6건/33~40건. 원인(실측): (1) 생성 시각 — 수작업본 207건 중 38건이 05:07 이후, 28건은 실제 생성 시각 20분 전 이후 게재(일정 기사 전부 05:00·06:00 게재)라 수집 자체가 불가능. 생성 트리거('매일 아침 브리핑' 루틴의 워크플로 호출)가 06:05 KST(서머타임 기간 05:05) 전후라 일정 기사를 놓치기 쉬움 — 생성 시각을 06:40 이후로 늦추는 것이 근본 대응 → 2026-12-19 06:47로 변경 → 2026-12-21 사용자 지시로 06:30 아침 브리핑에 맞춰 06:20으로 앞당김(06:20 이후 게재되는 일정 기사는 다시 놓칠 수 있음), (2) 키워드 — 수작업본 185건 중 99건은 제목에 설정 키워드가 없고, 제목 일치 86건 중 30건은 100건 상한에 걸린 키워드뿐 → 키워드 확대·포화 분할 검색, (3) 1차 중복 제거의 특이어 오병합·후보 상한 → 신호 끔·상한 상향(§3.3), (4) 비주요 매체 잡음 → 주요 매체 한정(§3.1). 대응 후에도 구글이 색인하지 않는 기사(법률신문 평석 일부·국방일보·일부 단독, 185건 중 14건)는 네이버 검색 API 없이 못 잡는다 |
| **GitHub Actions `schedule` 지연 (계속 악화, 2026-10-09 설계 단순화)** | 목표 시각을 05:40→05:27로 앞당겨도, 05:27~05:55 4회 분산+06:28 대기+06:45 백업으로 버퍼를 키워도 지연 폭(53→53→66→73→80→92분+)이 줄지 않음을 실측 확인 — `workflow_dispatch`는 매번 수 초 내 시작되는 반면 `schedule`은 별도의 정체된 큐를 타는 것으로 판단(목표 시각·복잡도와 무관). 사용자 요청으로 "06:30 이전 수신 보장" 목표를 내려놓고 06:30 단일 트리거+즉시 발송으로 단순화(§3.8) — 지연 시 수신도 그만큼 늦어짐을 감수. 근본 해결책(외부 스케줄러의 `workflow_dispatch` 직접 호출)은 검토됐으나 외부 서비스 의존성 때문에 미적용 |
| **구글 뉴스 링크 복원 전면 실패(2026-09-23 발견)** | `requirements.txt`가 `googlenewsdecoder>=0.1.6`로 상한 없이 고정돼 있어, 0.1.x→0.2.x로 라이브러리가 올라가며 반환 dict 키가 `status`→`success`로 바뀐 걸 코드가 반영 못 해 매 실행 100% 실패(예외 없이 조용히 폴백만 탐→그마저 RSS 링크는 실제 302 리다이렉트가 아니라 무력) → `result.get("status")`를 `result.get("success")`로 수정, `googlenewsdecoder`를 `>=0.2.1,<0.3`로 상한 고정, 미해결 건수를 `log.warning`으로 노출해 재발 시 즉시 드러나도록 함 |
| **의존성 무제한 상한이 조용한 회귀의 근본 원인** | 위 사고 조사 중 `anthropic`(요구사항 `>=0.60`이었으나 실제 설치는 1.8.0), `google-genai`(`>=0.3`이었으나 실제 2.25.0)도 상한 없이 메이저 버전을 여러 차례 건너뛰어온 걸 확인 — 매 실행 `pip install`이 그 시점 최신 버전을 새로 받아오는 구조라 언제든 같은 유형의 무통보 회귀가 재발할 수 있음. **정책**: `requirements.txt`의 모든 의존성에 다음 메이저 버전(0.x대는 다음 마이너) 상한을 걸어 현재 검증된 버전대로 고정(2026-09-23) — 라이브러리가 상한을 넘는 새 버전을 내면 조용히 깨지는 대신 CI의 `pip install` 자체가 실패해 드러남. 트레이드오프: 버그 수정·보안 패치를 받으려면 상한을 의도적으로 올리고 재검증하는 작업이 필요(자동으로 따라가지 않음) |
| **간접 의존성 충돌 및 구글 뉴스 링크 복원 전면 재발(2026-10-04 발견)** | 직접 의존성만 상한을 걸었으나, `googlenewsdecoder`의 하위 의존성인 `selectolax`가 상한 없이 방치되어 2026-10-03 15:23(UTC) 배포된 `selectolax 1.0.0`(구형 파서 삭제)으로 자동 업그레이드됨 → `googlenewsdecoder` import 시 `ImportError`로 모듈 로드가 무력화되어 10/04~10/06 3일간 모든 링크가 구글 긴 링크로 노출됨. **대응**: (1) `requirements.txt`에 `selectolax>=0.4.12,<1.0`을 직접 명시해 상한 고정, (2) `src/collect.py`에 외부 라이브러리 없이 `requests`와 정규식만으로 Google RPC를 직접 호출해 원문 URL을 복원하는 **자체 내장 디코더(`_decode_google_news_standalone`)**를 2차 안전망으로 탑재하여 향후 라이브러리 고장 시에도 100% 자립 복원 가능하도록 개선 |
| **멀티스레드 C-extension 메모리 충돌(2026-10-21 발견)** | `resolve_links` 병렬 실행 시 `trafilatura`(`lxml` C 라이브러리)와 `selectolax`가 glibc 메모리 할당자와 충돌해 `free(): invalid pointer`(SIGABRT, exit code 134)로 중단되는 간헐적 문제 발생. **대응**: `trafilatura.extract` 호출부를 `threading.Lock()`으로 직렬화 보호하고, C 바인딩이 없는 순수 Python 자체 디코더를 1차로 우선 사용하도록 변경 |
| **의존성 상한 의도적 상향(2026-12-07)** | 상한 정책에 따라 막혀 있던 메이저 업데이트를 재검증 후 반영: `anthropic>=2.17,<3`, `google-genai>=3.7,<4`, `selectolax>=1.0.2,<2`, `googlenewsdecoder>=0.2.2,<0.3`(0.2.2부터 `selectolax` 1.x와 함께 import·디코딩 정상 — 실제 구글 뉴스 RSS 링크 3건 복원 실측). 워크플로 액션은 `actions/checkout@v7`·`actions/setup-python@v7`. 검증 범위: 새 버전 설치·전 모듈 import·SDK 호출 인자(`output_config`·`thinking`·`response_json_schema`) 수용 여부·링크 복원. **Claude·Gemini 실제 호출은 API 키가 없는 환경이라 미검증** — 병합 후 첫 `workflow_dispatch` 실행 로그로 확인할 것 |
| 사설 저장소일 경우 | Actions 무료 2,000분/월 한도 내 운영 가능하나 대기시간 포함 시 빠듯 → **공개 저장소 권장** |
| **버전 호출 릴리스에 따르는 위험(2026-12-25)** | (1) **동시 장애** — 결함 있는 버전에 `v1`을 옮기면 `@v1`을 따라오는 사람 전원이 같은 날 영향을 받는다. PR 점검·시험판·버전 고정으로 줄일 뿐 없애지 못한다. (2) **공급망** — `v1`은 움직이는 태그라, 운영자 계정이 탈취되면 받는 사람의 키를 받는 코드가 바뀔 수 있다. 받는 사람 안내에 고정 방법(`@v1.0.0`·커밋 SHA)을 적었고, 태그 보호는 운영자가 저장소 설정에서 정한다. 고정은 이 저장소의 코드만 고정한다 — 파이썬 의존성은 `requirements.txt`의 버전 범위 안에서 실행할 때마다 새로 설치하고(잠금 파일 없음) GitHub 공식 액션은 메이저 태그(`@v7`)로 받으므로, 범위 안의 의존성 새 버전이 오염되면 고정한 사람의 키도 그 코드에 노출된다. (3) **유지 기대** — Apache-2.0 제7조로 보증 의무는 없지만, 릴리스하면 외부 변화에 맞춰 고쳐 줄 것이라는 사실상의 기대가 생긴다. (4) **secret 추가** — 다른 계정에서 부를 때는 secret을 하나씩 넘겨야 해서, 새 선택 연동을 추가하면 받는 사람이 실행 파일에 한 줄을 더해야 쓸 수 있다(더하지 않으면 그 단계만 건너뜀). (5) **두 벌의 실행 단계** — `newsletter.yml`과 복합 액션이 같은 단계를 따로 갖고 있어 한쪽만 고치면 어긋난다(`CLAUDE.md` 릴리스 규칙으로 완화, 나중에 `newsletter.yml`이 `run.yml`을 부르게 합치는 것은 별도 결정). (6) **공개 유지** — 릴리스 뒤 저장소를 비공개로 바꾸면 받는 사람 전원이 중단된다. (7) **약관·저작권** — 여러 사람이 각자 돌리면 수집 부하와 노출이 사람 수만큼 는다. 구글 뉴스 비공식 호출, 네이버 페이지 수집, 기사 본문의 AI 분석은 약관 조문과 판례를 갖춰 따로 검토할 사안이며 여기서는 결론을 내지 않았다(미검토). (8) **전체 경로 미검증(2026-12-25)** — 다른 저장소에서 불러 실행하는 경로는 시작용 저장소에서 키 없이 수동 실행해 호출(`run.yml@v1.0.0-rc.1`, 릴리스 뒤 `run.yml@v1`), 프로그램 체크아웃(`job.workflow_repository`·`job.workflow_sha`), 복합 액션 로딩, 필수 키 조기 확인, 실패 뒤 단계 처리(추적 파일 업로드 단계는 실행, 커밋·발송은 건너뜀)까지 실측했다. 키를 등록한 전체 실행은 사용자 결정으로 하지 않았다 — 데이터 폴더에서의 실제 생성, 부르는 저장소에 `newsletters/`만 커밋·푸시, 추적 파일 업로드(파일이 있을 때), 발송은 한 번도 실행된 적이 없다. `release.yml`은 시험판 경로(태그·사전 릴리스 생성, `v1` 미이동)와 정식 경로(`v1.0.0` 태그·릴리스 생성, `v1` 이동)를 모두 실측했다. 이 구간의 결함은 첫 사용자의 실행에서 드러난다. 이 구간(복합 액션의 커밋·발송 단계, `run.yml`의 체크아웃)을 바꾼 뒤에는 시작용 저장소에서 키와 함께 한 번 돌려 확인한다 |
| RSS `pubDate` 누락/부정확 | 발행일 확인 불가 기사는 수집 단계에서 엄격 배제. `pubDate`가 부정확한 경우는 §3.6 신선도 이중 검증으로 보완 |
| **Google `pubDate` 재색인 오염 + 발행일 추출 실패의 fail-open(2026-12-18 발견)** | JTBC `/video/` 페이지는 `article:published_time` 없이 `uploadDate`(JSON-LD, 230KB 지점)만 있어 150KB 탐색 상한·패턴 누락으로 `page_published=None` → URL에도 날짜 없음 → "둘 다 없으면 통과" 규칙으로 5월 기사가 발송됨. **대응**: §3.2 패턴 확장·탐색 상한 1MB, §3.6 분류 전 재검증·최종 fail-closed·기발송 URL 차단. 발행일 표기가 전혀 없는 소규모 매체 기사는 정상 기사라도 분류 전에 제외(의도된 동작, `freshness_drop_unverified: false`로 이전 동작 복귀 가능). 잔여 위험:, 1차 중복 제거 클러스터 대표가 과거 기사로 빠지면 같은 클러스터의 최신 기사도 함께 빠짐 |
| **URL에 발행일이 없는 언론사(네이버 등)** | 이전 버전은 URL 임베디드 날짜에만 의존해 이 경우 신선도 재검증이 무력화됐음 → 원문 페이지 메타태그 기반 실제 발행 시각(`page_published`)을 최우선 신호로 추가해 해결 |
| **본문 전체 수집에 따른 비용 증가** | 2단계(Gemini)·3단계(Claude) 모두 본문 발췌를 사용하면서 Claude 입력 토큰이 크게 증가한 사례 실측(후보 133건, `CONTENT_EXCERPT_CHARS`=1200자 기준 입력 ~13만 토큰, 실행당 ~$0.3). `CONTENT_EXCERPT_CHARS`를 500자로 낮춰 비용을 예산 범위로 재조정 — 늘릴수록 판단 품질↑·비용↑ 트레이드오프이므로 필요 시 재조정 |
| **sonnet-5 / 최신 Claude 모델 thinking 정책 변경 대응** | sonnet-5 계열은 thinking이 기본 활성화라 비활성화하지 않으면 `max_tokens`를 소진해 빈 응답(StopIteration)으로 실패할 수 있음. 최신 모델(sonnet-5-5 등)에서는 `thinking: {"type": "disabled"}` 대신 `thinking: {"type": "between_tools"}`를 요구(400 Bad Request)하므로, `classify.py`에서 `between_tools` → `disabled` → 파라미터 제외 순으로 유연한 순차 폴백 구조를 적용해 버전 간 호환성 확보 |
| **Gemini 무료 할당량 0 문제** | 일부 Google Cloud 프로젝트/계정에서 새 프로젝트로 키를 재발급해도 `quota_limit_value: 0`이 지속되는 사례 확인(결제 계정 연결·1시간 경과 후에도 미해결, 최종적으로 키를 재발급하자 해소) → 코드는 이 경우도 그레이스풀 스킵으로 처리하므로 나머지 파이프라인엔 영향 없음. 해결은 SETUP.md 참조 |
| **Gemini 모델 버전 노후화(404)** | 신규 발급 키/프로젝트에서는 구버전 모델이 "no longer available to new users"로 404를 반환하는 사례 확인(`gemini-2.5-flash` → `gemini-3.5-flash`로 대응) → `gemini_model` config 값을 계정에서 실제 사용 가능한 모델로 주기적으로 갱신 필요, 확인 안 되면 이 역시 그레이스풀 스킵 |
| **원문 페이지 접근 실패(봇 차단 등)** | `resolve_links`가 개별 기사 단위로 실패해도 예외 전파 없이 `full_text`/`page_published`를 `None`으로 남기고 계속 진행 — 본문은 RSS 요약(description)으로 대체되고, 발행일은 URL 날짜도 없으면 최종 재검증에서 미확인으로 제외됨(`freshness_drop_unverified`). 단, 네이버 검색 API로 들어온 기사는 네이버 등록 시각(`naver_published`)이 수집 범위 안이면 페이지를 못 읽어도 남는다(§3.6 2-1) |
| **텔레그램 2번째 청크 `ConnectionResetError` 및 분할 경계 누락(2026-12-05·12-10 발견)** | 전문이 4,000자를 넘어 2개 청크로 분할 발송될 때 (1) 첫 청크 전송 직후 연속 호출된 두 번째 `requests.post`에서 `ConnectionResetError(104, 'Connection reset by peer')`가 간헐적으로 발생해 재시도 없이 루프가 중단되면서 뒷부분(12/10은 5번 일정 섹션 본문 전체)만 누락되었고, (2) 단순 줄바꿈(`\n`) 기준 분할이라 섹션 제목만 1번 청크 말미에 고립되거나 기사 제목과 URL 줄이 1·2번 청크로 찢어지는 현상(12/02·03·05)이 함께 확인됨. **대응**: (1) `src/deliver.py`에 `_request_with_retry`(일시적 연결·타임아웃 오류 및 HTTP `429`/`5xx` 발생 시 `Connection: close`로 새 연결을 열어 최대 4회 지수 백오프 재시도)를 도입해 청크별 개별 재시도 및 텔레그램 API 호출에 적용, (2) 다중 청크 간 0.5초 간격 유지 및 `_split_text`가 완결된 기사(URL 줄/단일 불릿) 뒤·섹션 경계에서만 분할하도록 개선, (3) `workflow_dispatch`에서 재생성 없이 기존 당일 아카이브로 텔레그램 재발송할 수 있게 보강(현재 `resend` 입력) |
| **공용 러너 IP의 `news.google.com` `HTTP 429` 속도 제한으로 인한 키워드·링크 복원 일부 누락(2026-12-02·12-10 발견)** | GitHub Actions 공용 러너 IP에서 83개 키워드 RSS 병렬 수집(`workers=8`) 직후 후보 ~140건의 구글 뉴스 링크 복원(`workers=12`, 기사당 2회 이상 연속 호출)이 백오프 없이 몰리면서 간헐적으로 일부 키워드 수집과 링크 복원이 `429 Too Many Requests`로 실패해 긴 `news.google.com/rss/articles/...` 링크가 본문에 그대로 노출됨. **대응**: (1) `src/collect.py`에 `news.google.com` 전용 `_google_news_request`(공유 세마포어 동시성 4·요청 간 최소 0.1초 간격·한 스레드 `429` 감지 시 전체 워커 공유 쿨다운 및 최대 4회 지수 백오프 재시도)를 도입, (2) `collect_all`과 `resolve_links` 모두 1차 실패분에 대해 3초 쿨다운 후 저속(`workers=2`) 2차 재시도 패스를 추가, (3) Gemini·Claude 호출(~30~50초 자연 쿨다운) 직후 최종 선정 기사에 미복원 링크가 남아 있으면 `generate()`에서 마지막으로 한 번 더 복원 재시도 |
| **분류 모델 대체가 조용히 이어짐(2026-12-25)** | Claude 크레딧 소진, 키 만료·권한 문제, 조직의 데이터 보관 설정 변경(Opus 5.6은 30일 보관이 필요해 무보관(ZDR) 조직의 키는 400으로 거절된다) 등으로 매일 Neon으로 대체되면 Gemini 비용이 다시 나간다. 대응: 실행 페이지의 `분류 모델 대체` 경고와 로그(`3단계 분류 모델: …`). 한계: 경고는 실행 페이지에만 보이고 알림(메일·텔레그램)은 오지 않는다 |
| **Opus 5.6 전환 근거의 한계(2026-12-25, 2026-12-26 갱신)** | 근거는 하루치 후보 3회 반복 측정 한 번이고, 심사가 후보와 같은 회사 모델이며, 3단계 출력만 채점했다(§4 3차 실측 결과의 한계). 독립 검증(2026-12-26)에서 "Opus가 Neon 이상"이라는 결론은 지지되지 않았다 — 품질 우열은 가려지지 않았고 Opus는 섹션 정의에는 맞지만 독자와 먼 기사를 싣는 경향을 보였다. 사용자는 이를 보고 Opus 유지를 결정했다(2026-12-26). 대응: 발송본 품질이 나빠 보이면 `config.operating.yaml`의 분류 키 7개를 지워 Neon으로 되돌린다(`newsletter.yml`의 `NEWSLETTER_CONFIG_OVERRIDE` 줄을 지우면 기사 엄선까지 함께 꺼진다 — §4 운영 설정 파일). Claude 2회와 Neon 3회가 모두 실패하는 날은 생성이 10분 이상 늦어진다 — 출력 한도에서 끊기는 실패는 시도마다 64K 토큰까지 받아 더 길다(작업 제한 90분 안) |
| **Gemini 선불 크레딧 소진(2026-12-26 발생)** | 실행 51855640363에서 Gemini 호출 4건이 모두 `402 RESOURCE_EXHAUSTED`(prepayment credits are depleted)로 실패해 2차 동적 검색·2단계 콘텐츠 필터·주제 누락 점검·최종 중복 점검이 건너뛰어졌다(선택 단계라 발송은 됨). 그 상태에서는 ① 중복·과거 기사 거름망이 3단계 하나뿐이고 ② 2단계가 줄여 주지 못한 후보가 모두 3단계로 가 Claude 비용이 는다(그 실행 입력 560건·약 $1.41, 실측 평균 $1.04) ③ 3단계의 Neon 대체 경로도 실패한다 — Claude가 실패하면 발송이 없다. 실행은 성공으로 끝나 알아채기 어렵다. 대응: AI Studio에서 충전(자동 충전 권장, SETUP §1). 로그의 `402`·`건너뜀` 줄로 확인 |
| **기사 엄선으로 인한 누락(2026-12-25)** | 엄선은 재현율과 맞바꾼다. 2026-12-18 대조에서 수작업본과의 일치가 4~6건/33~40건이어서 후보·정원을 넓힌 것이 분량 증가의 원인이었고, 엄선은 그 반대 방향이다. 선정 기준이 모델 판단이라 날마다 흔들릴 수 있고(3차 실측의 반복 일치 0.877), 실제 모델로 검증하지 않은 채 적용한다. 총량 상한의 코드 단계는 섹션 사이의 중요도를 비교하지 못한다. 대응: 뺀 기사는 로그와 `out/trace.json`에 남으므로 발송본과 대조해 기준을 조정한다. `config.operating.yaml`의 `curation.enabled: false`로 즉시 되돌린다. 분류 모델 전환(Opus 5.6)과 같은 PR이라 첫 실행에서 두 변화가 함께 나타난다 — 원인을 가르려면 하나를 끄고 본다 |
| **쉰 다음 첫 호의 한계(2026-12-26)** | 월요일 호는 사흘치를 한 번에 다룬다. (1) 네이버 검색 API는 키워드당 최신 1,000건까지만 준다 — 기사가 아주 많은 키워드는 금요일분이 잘릴 수 있다(구글의 날짜 분할 재검색이 일부 메운다). (2) 후보 상한(`candidate_limits`)과 총량 상한(60건)이 그대로라 사흘치가 하루치와 같은 자리에서 경쟁한다 — 금·토의 중간 중요도 기사는 평일보다 더 많이 빠진다. (3) 수집·링크 복원 요청이 늘어 실행이 길어지고 구글 429 가능성이 커진다. (4) 지시문의 기간 문구는 단위 시험으로만 확인했고 실제 모델의 판단은 첫 월요일 호에서 처음 확인된다. (5) 법정 공휴일은 쉬지 않는다. (6) 1단계에서 하루 넘게 떨어진 같은 사건 기사를 묶지 않으므로 여러 날 이어진 사건이 후보 자리를 2~3개 차지한다 — 후보 상한 안에서 작은 사건이 밀릴 수 있고, 한 건으로 줄이는 일은 2·3단계 모델 판단에 달려 있다(2단계가 건너뛰어지는 날은 3단계 혼자 맡는다). (7) 쉬는 날에 평소 시각보다 늦게 수동 발행하면 그만큼 금요일 아침분이 어느 호에도 실리지 않는다(§3.9). 대응: 첫 월요일 호의 로그(수집 범위·후보 수·선정 수)와 발송본을 확인하고, 모자라면 월요일만 상한을 올리는 방안을 검토 |

---

## 7. 마일스톤

| 단계 | 내용 | 상태 |
|---|---|---|
| M1 | PRD 확정 | 본 문서 |
| M2 | 수집·중복제거·분류·조판 파이프라인 구현 | v1.0 포함 |
| M3 | 텔레그램 발송 | v1.0 포함 |
| M4 | GitHub Actions 스케줄 + 백업 크론 | v1.0 포함 |
| M5 | 24시간 시효 필터 + 판결 키워드 추가 | v1.1 포함 |
| M6 | 사용자 설정(Gemini 키·텔레그램 봇·Secrets 등록) — SETUP.md 참조 | 사용자 작업 |
| M7 | sonnet-5 전환(thinking 비활성화) + daily_summary | v2.0 포함 |
| M8 | 3단계 필터링(로컬 특이단어 신호 + Gemini 콘텐츠 필터 + Claude 최종 안전망) + 신선도 이중 검증(페이지 메타태그) | v2.0 포함 |
| M9 | 3단계 분류 Gemini 4 Neon(MEDIUM) 전환(대체 경로 없음, 같은 모델 재시도) + 발송 채널 텔레그램 단일화 — 2026-12-12 모델 비교 실측 근거 | v3.0 |
| M10 | 버전 호출 릴리스 — 데이터 폴더 분리(`NEWSLETTER_DATA_DIR`·설정 덮어쓰기), 호출 진입점 `run.yml`, PR 점검 `selftest.yml`, 수동 릴리스 `release.yml`·`CHANGELOG.md`(2026-12-25, PR #21·#23 병합). 같은 날 시험판 `v1.0.0-rc.1`과 시작용 저장소 `newsletter_v2-starter`를 거쳐 정식 `v1.0.0` 릴리스(`@v1` 태그 생성, 시작용 저장소 `@v1` 전환) 완료. 실측한 범위와 하지 않은 범위는 §6 위험 (8) | v1.0.0 릴리스 |
| M11 | 이 저장소 3단계 분류를 Claude Opus 5.6으로 전환(실패 시 재전송 뒤 Gemini 4 Neon 대체) — 운영 설정 파일(`NEWSLETTER_CONFIG_OVERRIDE`·`config.operating.yaml`), Claude 재전송, 대체 경고. 근거: 3차 실측(2026-12-25), 사용자 결정. 불러 쓰는 실행의 기본 설정은 그대로 | 2026-12-25 |
| M12 | 기사 엄선 — 선택 설정 `curation`(주요·관심 뉴스만, 같은 쟁점 압축, 총량 상한 60건, 주제 누락 점검 5건). 이 저장소 운영에만 적용, 기본 설정은 그대로. 사용자 결정(2026-12-25) | 2026-12-25 |
| M13 | '오늘의 조간 1면 톱' 기능 삭제 — 모듈·조판 섹션·설정 키 `frontpage`·시험용 명령. 사용자 지시(2026-12-25) | 2026-12-25 |
| M14 | 주말 쉼 — 선택 설정 `rest_weekdays`(이 저장소 운영 토·일), 쉰 다음 첫 호가 쉰 날의 수집 범위까지 맡음(검색 기간·네이버 쪽 수·지시문 기간 연동), 수동 입력 `run_on_rest_day`. 사용자 지시(2026-12-26) | 2026-12-26 |
| M15 | 날짜 쉼 — 선택 설정 `rest_dates`(이 저장소 운영 2027년 신정), 쉰 다음 첫 호가 날짜 휴무 몫까지 맡음. 사용자 지시(2026-12-27) | 2026-12-27 |
| 추후 | 임시 서브섹션 운영, 수신자 확대, 품질 튜닝, 2단계 hydrogen 전환 측정, `newsletter.yml`을 `run.yml` 호출로 통합, 측정 묶음의 '현행' 기준을 운영 조건(Opus 5.6)으로 갱신, 보조 단계(2단계·주제 누락 점검·최종 중복 점검)의 Claude 전환 여부 측정 | 백로그 |

---

## 8. 문서 동기화 원칙

프로그램(코드·설정·워크플로)이 바뀌면 아래 문서 중 영향받는 부분을 함께 갱신한다 — 순서는 상관없지만 같은 커밋/작업 단위에서 처리한다.

| 문서 | 갱신 대상 |
|---|---|
| `PRD.md`(본 문서) | 요구사항·아키텍처·파이프라인 단계·config 키·Secrets·리스크가 바뀌었을 때 — "지금 구현을 그대로 재현할 수 있는 상세도" 유지가 기준 |
| `README.md` | 기능 요약·동작 방식 다이어그램·프로젝트 구조·설정표·비용·발송 채널표가 바뀌었을 때 |
| `SETUP.md` | 새 Secret·새 외부 서비스 연동·설정 절차·트러블슈팅이 추가/변경됐을 때 |
| `CHANGELOG.md` | 이 프로그램을 불러 쓰는 사람에게 보이는 변경이 있을 때(다음 버전 항목에 적는다) |

기준: **"이 변경으로 인해 위 문서 중 하나라도 사실과 달라졌는가?"** — 그렇다면 같은 작업에서 함께 고친다.
