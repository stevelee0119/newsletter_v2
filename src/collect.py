"""구글 뉴스 RSS 수집기.

키워드별 Google News RSS(한국판)를 병렬 조회해 최근 기사를 모은다.
"""

from __future__ import annotations

import email.utils
import json
import logging
import random
import re
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

log = logging.getLogger(__name__)

# trafilatura(lxml C 바인딩) 멀티스레드 동시 메모리 해제 충돌(SIGABRT) 방지용 락
_trafilatura_lock = threading.Lock()
# 원문 페이지 요청 결과(호스트, HTTP 상태) 집계 — 실행 서버에서 막히는 매체를 로그로 확인하기 위함
_page_status_lock = threading.Lock()
_page_status: dict[tuple[str, str], int] = {}


def _note_page_status(url: str, status: str) -> None:
    host = urllib.parse.urlsplit(url).netloc
    with _page_status_lock:
        _page_status[(host, status)] = _page_status.get((host, status), 0) + 1

# news.google.com 공용 러너 IP 429(Too Many Requests) 방지용 동시성·속도 제어
_GOOGLE_RSS_WORKERS = 4
_GOOGLE_RESOLVE_WORKERS = 8
_GOOGLE_MAX_CONCURRENCY = 4
_GOOGLE_MIN_INTERVAL = 0.10  # news.google.com 요청 간 최소 간격(초)
_GOOGLE_RETRYABLE_STATUS = {429, 500, 502, 503, 504}
_GOOGLE_MAX_ATTEMPTS = 4
_GOOGLE_BASE_DELAY = 1.5

_google_sem = threading.Semaphore(_GOOGLE_MAX_CONCURRENCY)
_google_rate_lock = threading.Lock()
_google_next_allowed = 0.0

KST = timezone(timedelta(hours=9))
RSS_BASE = "https://news.google.com/rss/search"
HEADERS = {"User-Agent": "Mozilla/5.0 (newsletter-bot)"}
# 기사 URL에 새겨진 발행일: 20261217 / 2026-12-17 / 2026/12/17 (앞이 숫자가 아닐 것 — 숫자 ID 오인 방지)
_URL_DATE_RE = re.compile(r"(?<!\d)(20\d{2})([/-]?)(\d{2})\2(\d{2})")
# 원문 발행 시각 패턴 — 우선순위 순. JSON 값은 Next.js RSC처럼 따옴표가 \" · \\\" 로 이스케이프된 경우도 허용.
_Q = r'\\*"'
_META_DATE_PATTERNS = [
    # 네이버 뉴스 기사 페이지(n.news.naver.com): 최초 게재 시각(수정 시각 _ARTICLE_MODIFY_DATE_TIME과 구분)
    re.compile(r'_ARTICLE_DATE_TIME["\'][^>]*data-date-time=["\']([^"\']+)["\']'),
    re.compile(r'property=["\']article:published_time["\'][^>]*content=["\']([^"\']+)["\']', re.I),
    re.compile(r'content=["\']([^"\']+)["\'][^>]*property=["\']article:published_time["\']', re.I),
    re.compile(r'itemprop=["\']datePublished["\'][^>]*content=["\']([^"\']+)["\']', re.I),
    re.compile(r'name=["\'](?:publish(?:ed)?[-_]?date|pubdate)["\'][^>]*content=["\']([^"\']+)["\']', re.I),
    re.compile(_Q + r'datePublished' + _Q + r'\s*:\s*' + _Q + r'([^"\\]+)'),
    # 영상 기사(schema.org VideoObject) — JTBC /video/ 등은 datePublished 없이 uploadDate만 둔다
    re.compile(_Q + r'uploadDate' + _Q + r'\s*:\s*' + _Q + r'([^"\\]+)'),
    # JTBC 자체 필드(최초 게재/입력 시각)
    re.compile(_Q + r'articlePublicationDate' + _Q + r'\s*:\s*' + _Q + r'([^"\\]+)'),
    re.compile(_Q + r'articleInputDate' + _Q + r'\s*:\s*' + _Q + r'([^"\\]+)'),
]
# 최후 순위: 메타태그 없는 소규모 언론사 CMS의 본문 상단 표기("입력 2026.12.16 08:21" 등)
_BYLINE_DATE_RE = re.compile(
    r"(?:입력|등록|승인|게재|기사입력|발행)\s*(?:일시|시간)?(?:\s|<[^>]{0,60}>)*[:：]?(?:\s|<[^>]{0,60}>)*"
    r"(20\d{2})[.\-/]\s?(\d{1,2})[.\-/]\s?(\d{1,2})\.?\s*(?:\([^)]{1,3}\)\s*)?(\d{1,2}):(\d{2})"
)
_DATE_ONLY_RE = re.compile(r"^\s*\d{4}-\d{2}-\d{2}\s*$")
# 발행 시각 탐색 범위 상한(문자). JTBC 등 Next.js 페이지는 메타·JSON-LD가 220KB 뒤에 있어
# 예전 150KB 상한으로는 못 찾았다(2026-12-18 5월 기사 유입 원인).
_PAGE_SCAN_LIMIT = 1_000_000
# URL 날짜로 인정하는 범위(이보다 오래되거나 미래면 숫자 ID를 날짜로 오인한 것으로 본다)
_URL_DATE_MAX_AGE_DAYS = 400


def _wait_google_slot() -> None:
    """news.google.com 요청 간 최소 간격 및 429 공유 쿨다운을 대기."""
    global _google_next_allowed
    with _google_rate_lock:
        now = time.monotonic()
        wait_until = max(now, _google_next_allowed)
        _google_next_allowed = wait_until + _GOOGLE_MIN_INTERVAL
    sleep_sec = wait_until - now
    if sleep_sec > 0:
        time.sleep(sleep_sec)


def _bump_google_cooldown(seconds: float) -> None:
    """한 스레드에서 429 감지 시 다른 워커도 함께 잠시 멈추도록 공유 쿨다운을 연장."""
    global _google_next_allowed
    with _google_rate_lock:
        target = time.monotonic() + seconds
        if target > _google_next_allowed:
            _google_next_allowed = target


def _google_retry_delay(
    attempt: int, base_delay: float, resp: requests.Response | None = None
) -> float:
    if resp is not None and resp.status_code == 429:
        retry_after = resp.headers.get("Retry-After")
        if retry_after:
            try:
                return max(float(retry_after), 1.0) + random.uniform(0.1, 0.4)
            except ValueError:
                pass
    return base_delay * (2 ** (attempt - 1)) + random.uniform(0.1, 0.5)


def _google_news_request(
    method: str,
    url: str,
    *,
    label: str = "Google News",
    max_attempts: int = _GOOGLE_MAX_ATTEMPTS,
    base_delay: float = _GOOGLE_BASE_DELAY,
    **kwargs,
) -> requests.Response:
    """news.google.com 전용 HTTP 호출 — 동시성 제한, 최소 간격, 429/5xx 지수 백오프 재시도."""
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        req_kwargs = dict(kwargs)
        if attempt > 1:
            headers = dict(req_kwargs.get("headers") or {})
            headers.setdefault("Connection", "close")
            req_kwargs["headers"] = headers
        try:
            with _google_sem:
                _wait_google_slot()
                resp = requests.request(method, url, **req_kwargs)
            if resp.status_code in _GOOGLE_RETRYABLE_STATUS and attempt < max_attempts:
                delay = _google_retry_delay(attempt, base_delay, resp)
                if resp.status_code == 429:
                    _bump_google_cooldown(min(delay, 4.0))
                log.debug(
                    "%s 일시적 HTTP %d (시도 %d/%d) — %.1f초 후 재시도",
                    label, resp.status_code, attempt, max_attempts, delay,
                )
                time.sleep(delay)
                continue
            return resp
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            last_exc = e
            if attempt >= max_attempts:
                raise
            delay = _google_retry_delay(attempt, base_delay)
            log.debug(
                "%s 네트워크 오류 (시도 %d/%d): %s — %.1f초 후 재시도",
                label, attempt, max_attempts, e, delay,
            )
            time.sleep(delay)
    assert last_exc is not None
    raise last_exc


# 구글 뉴스 RSS는 검색어당 최대 100건(관련도순)만 준다 — 이 수에 닿으면 '포화'로 보고 날짜 분할 검색
_RSS_CAP = 100
# 구글 뉴스 after:/before: 연산자의 날짜 경계는 미국 태평양시 기준(실측: after:12-17 before:12-18 =
# KST 12-17 17:00~12-18 16:59)
_GOOGLE_DATE_TZ = ZoneInfo("America/Los_Angeles")


def _rss_url(keyword: str, query: str | None = None) -> str:
    query = query or f'"{keyword}" when:1d'
    return f"{RSS_BASE}?{urllib.parse.urlencode({'q': query, 'hl': 'ko', 'gl': 'KR', 'ceid': 'KR:ko'})}"


def _window_query(keyword: str, lookback_hours: float) -> str | None:
    """수집 범위가 하루를 넘으면 그 일수만큼 찾는 검색어, 하루 이내면 None(기본 검색어 'when:1d' 그대로).

    쉰 다음 첫 호는 수집 범위가 며칠로 늘어난다 — 'when:1d'로는 그 앞 날짜의 기사를 구글에서 받지 못한다.
    """
    from .rest_days import window_days

    days = window_days(lookback_hours)
    return None if days == 1 else f'"{keyword}" when:{days}d'


def _split_queries(keyword: str, since: datetime, now: datetime) -> list[str]:
    """포화 키워드를 태평양시 날짜 단위 검색어로 나눈다(수집 범위에 걸친 날짜마다 1개)."""
    start = since.astimezone(_GOOGLE_DATE_TZ).date()
    end = now.astimezone(_GOOGLE_DATE_TZ).date()
    out = []
    d = start
    while d <= end:
        out.append(f'"{keyword}" after:{d.isoformat()} before:{(d + timedelta(days=1)).isoformat()}')
        d += timedelta(days=1)
    return out


class MediaResolver:
    """언론사 표기 정규화(별칭·도메인 → media_rank 표준 이름)와 주요 매체 허용 판정."""

    def __init__(self, config: dict):
        self.rank = list(config.get("media_rank") or [])
        self._rank_set = set(self.rank)
        self.aliases = dict(config.get("media_aliases") or {})
        domains = [
            (d.lower().lstrip("."), name)
            for name, ds in (config.get("media_domains") or {}).items()
            for d in (ds or [])
        ]
        # 긴 도메인 우선(biz.chosun.com=조선비즈가 chosun.com=조선일보보다 먼저)
        self.domains = sorted(domains, key=lambda x: -len(x[0]))
        self.major_only = bool(config.get("major_media_only", False))
        self.blocklist = set(config.get("source_blocklist") or [])
        # 보조 매체(지역지): 국방 키워드로 수집됐고 제목에 군 관련 어휘가 있는 기사만 받는다
        self.supplement = set(config.get("supplement_media") or [])
        self._supplement_terms = [
            *((config.get("keywords") or {}).get("defense") or []),
            *((config.get("priority_title_terms") or {}).get("defense") or []),
        ]

    def from_url(self, url_or_host: str) -> str | None:
        text = (url_or_host or "").strip()
        host = urllib.parse.urlsplit(text if "://" in text else f"//{text}").netloc.lower().split(":")[0]
        for dom, name in self.domains:
            if host == dom or host.endswith("." + dom):
                return name
        return None

    def canonical(self, source: str, link: str | None = None, source_url: str | None = None) -> str:
        s = (source or "").strip()
        if s in self.aliases:
            return self.aliases[s]
        if s in self._rank_set or s in self.supplement:
            return s
        if "." in s and " " not in s:  # 출처 표기가 도메인·URL인 경우(www.dt.co.kr 등)
            name = self.from_url(s)
            if name:
                return name
        if link and "news.google.com" not in link:
            name = self.from_url(link)
            if name:
                return name
        # 구글 뉴스 RSS <source url="https://매체 홈"> — 별칭에 없는 출처 표기 변형이라도 매체 도메인으로 정규화
        # (구글 링크는 도메인을 알 수 없어 위에서 건너뜀, Sourcery PR #10 지적)
        if source_url:
            name = self.from_url(source_url)
            if name:
                return name
        return s

    def allowed(self, source: str) -> bool:
        if source in self.blocklist:
            return False
        return source in self._rank_set if self.major_only else True

    def _supplement_ok(self, a: dict) -> bool:
        return (a["source"] in self.supplement and a["source"] not in self.blocklist
                and a.get("category") == "defense" and any(t in a["title"] for t in self._supplement_terms))

    def apply(self, articles: list[dict]) -> list[dict]:
        """출처를 표준 이름으로 바꾸고 허용되지 않은 매체 기사를 뺀다."""
        kept, dropped = [], {}
        for a in articles:
            a["source"] = self.canonical(a.get("source", ""), a.get("link"), a.get("source_url"))
            if self.allowed(a["source"]) or self._supplement_ok(a):
                kept.append(a)
            else:
                dropped[a["source"]] = dropped.get(a["source"], 0) + 1
        if dropped:
            top = sorted(dropped.items(), key=lambda x: -x[1])[:10]
            log.info(
                "주요 매체 외 기사 제외: %d건 (%d개 매체, 상위: %s)",
                sum(dropped.values()), len(dropped), ", ".join(f"{k} {v}" for k, v in top),
            )
        return kept


def _parse_pubdate(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None


def _url_published_date(url: str, today=None):
    """기사 URL에 포함된 발행일(YYYYMMDD·YYYY-MM-DD·YYYY/MM/DD, 국내 언론사 URL 관례)을 추출.

    구글 뉴스의 pubDate는 원문 재크롤링/업데이트 시점으로 갱신되는 경우가 있어
    실제 최초 발행일보다 최신으로 표시될 수 있다. URL에 새겨진 발행일은 대부분
    바뀌지 않으므로 pubDate 신뢰도를 보강하는 2차 신호로 사용한다(날짜 단위 정밀도).
    오늘 기준 _URL_DATE_MAX_AGE_DAYS일보다 오래됐거나 내일 이후인 값은 숫자 ID를
    날짜로 오인한 것으로 보고 무시한다(예: 서울경제 기사 ID 20121105).
    """
    today = today or datetime.now(KST).date()
    for match in _URL_DATE_RE.finditer(url):
        try:
            d = datetime(int(match.group(1)), int(match.group(3)), int(match.group(4))).date()
        except ValueError:
            continue
        if today - timedelta(days=_URL_DATE_MAX_AGE_DAYS) <= d <= today + timedelta(days=1):
            return d
    return None


def _parse_iso(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def _extract_published(html: str, url: str):
    """원문 HTML에서 (발행 시각 datetime 또는 None, 발행일 date 또는 None)을 추출.

    1순위: 메타태그·JSON(_META_DATE_PATTERNS, 우선순위 순) 중 시각까지 있는 값.
    2순위: 본문 상단 "입력 YYYY.MM.DD HH:MM" 표기(_BYLINE_DATE_RE, KST로 해석).
    3순위: 위 패턴에서 날짜만 있는 값(예: JTBC <meta name="published_date" content="2026-12-12">) —
    자정으로 해석하면 정상 기사가 과탈락하므로 date로 돌려주고 날짜 단위로 비교한다.
    htmldate 같은 추정형 도구는 쓰지 않는다: 실측에서 메타 없는 페이지의 날짜를 틀리게 골라
    (전파신문 12-16 기사를 12-01로) fail-closed 판정과 결합하면 과탈락을 낳았다.
    """
    head = html[:_PAGE_SCAN_LIMIT]
    date_only = None
    for pat in _META_DATE_PATTERNS:
        for m in pat.finditer(head):
            value = m.group(1)
            if _DATE_ONLY_RE.match(value):
                if date_only is None:
                    try:
                        date_only = datetime.strptime(value.strip(), "%Y-%m-%d").date()
                    except ValueError:
                        pass
                continue
            dt = _parse_iso(value)
            if dt:
                return (dt if dt.tzinfo else dt.replace(tzinfo=KST)), None
            break  # 파싱 불가 값 — 다음 패턴으로
    m = _BYLINE_DATE_RE.search(head)
    if m:
        try:
            y, mo, d, hh, mm = (int(x) for x in m.groups())
            return datetime(y, mo, d, hh, mm, tzinfo=KST), None
        except ValueError:
            pass
    return None, date_only


_TRUNC_TAIL_RE = re.compile(r"\s*(?:\.{2,}|…|⋯)\s*$")
_OG_TITLE_RES = (
    re.compile(r'<meta[^>]+(?:property|name)=["\'](?:og:title|twitter:title)["\'][^>]*?content=["\']([^"\']+)["\']', re.I),
    re.compile(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*?(?:property|name)=["\'](?:og:title|twitter:title)["\']', re.I),
    re.compile(r"<title[^>]*>([^<]+)</title>", re.I),
)
_TITLE_SEP_RE = re.compile(r"\s+(?:[-|:·ㆍ]|::)\s+")


def _alnum(text: str) -> str:
    return re.sub(r"[\W_]+", "", text or "")


def restore_full_title(title: str, html_text: str) -> str | None:
    """말줄임(...·…)으로 잘린 제목을 원문 페이지의 og:title 등으로 복원. 복원 불가면 None.

    네이버 검색 API는 긴 제목을 '...'로 잘라 주므로, 원문 페이지 제목이 잘린 앞부분으로 시작할 때만
    (따옴표·공백 차이는 무시) 그 제목을 쓰고 끝의 '- 매체명' 같은 사이트 꼬리표는 떼어낸다.
    """
    import html as _html

    if not _TRUNC_TAIL_RE.search(title or ""):
        return None
    stem = _alnum(_TRUNC_TAIL_RE.sub("", title))
    if len(stem) < 6:
        return None
    for pat in _OG_TITLE_RES:
        for m in pat.finditer(html_text[:_PAGE_SCAN_LIMIT]):
            cand = " ".join(_html.unescape(m.group(1)).split())
            if not _alnum(cand).startswith(stem):
                continue
            full = cand
            for sep in reversed(list(_TITLE_SEP_RE.finditer(cand))):
                head, tail = cand[: sep.start()].rstrip(), cand[sep.end():]
                if len(tail) <= 20 and _alnum(head).startswith(stem) and len(_alnum(head)) > len(stem):
                    full = head
                    break
            if len(_alnum(full)) > len(stem):
                return full
    return None


def _fetch_page_info(url: str, article: dict | None = None) -> tuple[datetime | None, str | None, object]:
    """기사 원문 페이지를 1회 요청해 (발행 시각, 본문 전체 텍스트, 발행일)을 추출.

    발행 시각/발행일: _extract_published 참고. URL에 날짜가 새겨져 있지 않은
    언론사(JTBC·네이버 뉴스 등 아이디 기반 URL)에도 적용 가능한 신선도 신호다.
    본문: trafilatura로 광고/네비게이션 등을 제거한 본문만 추출한다(중복·과거
    기사 판단을 제목만으로는 놓치는 경우를 보완하기 위해 LLM에 전달).
    모두 베스트 에포트이며 실패해도 예외를 전파하지 않고 None을 반환한다.
    """
    try:
        resp = requests.get(url, headers=HEADERS, timeout=12)
        _note_page_status(url, str(resp.status_code))
        # charset 헤더 없는 EUC-KR 페이지가 ISO-8859-1로 해석돼 한글(입력·등록 표기, 본문)이 깨지는 것 방지
        if (resp.encoding or "").lower() in ("iso-8859-1", "latin-1") and resp.apparent_encoding:
            resp.encoding = resp.apparent_encoding
        html = resp.text
    except Exception as e:
        _note_page_status(url, type(e).__name__)
        return None, None, None

    published, published_date = _extract_published(html, url)

    # 네이버 검색 API가 '...'로 자른 제목은 원문 페이지 제목으로 복원
    if article is not None:
        full_title = restore_full_title(article.get("title", ""), html)
        if full_title:
            log.info("잘린 제목 복원: %s → %s", article["title"][:30], full_title[:60])
            article["title"] = full_title

    full_text = None
    try:
        import trafilatura

        # C-extension(lxml)의 멀티스레드 메모리 해제 충돌 방지를 위해 락 사용
        with _trafilatura_lock:
            full_text = trafilatura.extract(
                html, url=url, include_comments=False, include_tables=False, favor_precision=True
            )
    except Exception as e:
        log.debug("본문 추출 실패 (%s): %s", url, e)

    return published, full_text, published_date


def _clean_title(title: str, source: str) -> str:
    # 구글 뉴스 제목은 "제목 - 언론사" 형태
    suffix = f" - {source}"
    if source and title.endswith(suffix):
        title = title[: -len(suffix)]
    return title.strip()


def _fetch_keyword_once(
    keyword: str, category: str, since: datetime, query: str | None = None
) -> tuple[list[dict], Exception | None, int]:
    """단일 키워드 RSS를 조회해 (기사 목록, 실패 예외 또는 None, RSS 항목 수)를 반환.

    query를 주면 기본 검색어('"키워드" when:1d') 대신 그 검색어로 조회한다(포화 분할 검색용).
    RSS 항목 수는 기간 필터 전 원래 개수 — 구글 상한(100)에 닿았는지 판단하는 데 쓴다.
    """
    try:
        resp = _google_news_request(
            "GET",
            _rss_url(keyword, query),
            label=f"RSS({query or keyword})",
            headers=HEADERS,
            timeout=20,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
    except Exception as e:
        return [], e, 0

    articles = []
    n_items = 0
    for item in root.iter("item"):
        n_items += 1
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        source = (item.findtext("source") or "").strip()
        source_el = item.find("source")
        source_url = (source_el.get("url") or "").strip() if source_el is not None else ""
        desc = (item.findtext("description") or "").strip()
        pub = _parse_pubdate(item.findtext("pubDate"))
        if not title or not link:
            continue
        # 발행 시각을 확인할 수 없거나 수집 범위(기본 24시간)보다 오래된 기사는 제외
        if pub is None or pub < since:
            continue
        articles.append(
            {
                "title": _clean_title(title, source),
                "link": link,
                "source": source,
                "source_url": source_url or None,
                "description": re.sub(r"<[^>]+>", "", desc)[:300],
                "published": pub.astimezone(KST).isoformat() if pub else None,
                "keyword": keyword,
                "category": category,
            }
        )
    return articles, None, n_items


def _run_rss_jobs(
    jobs: list[tuple[str, str, str | None]], since: datetime, label: str
) -> tuple[list[dict], dict[tuple, int]]:
    """(키워드, 카테고리, 검색어) 작업들을 병렬 조회(실패분은 쿨다운 후 1회 재시도).

    반환: (기사 목록, {작업: RSS 항목 수}) — 끝내 실패한 작업은 항목 수 사전에 없다.
    """
    results: list[dict] = []
    counts: dict[tuple, int] = {}
    failed: list[tuple] = []
    with ThreadPoolExecutor(max_workers=_GOOGLE_RSS_WORKERS) as pool:
        futures = {pool.submit(_fetch_keyword_once, kw, cat, since, q): (kw, cat, q) for kw, cat, q in jobs}
        for fut in as_completed(futures):
            job = futures[fut]
            arts, err, n = fut.result()
            if err is not None:
                failed.append(job)
            else:
                results.extend(arts)
                counts[job] = n

    if failed:
        log.info("RSS %s 실패 %d/%d개 — 3초 쿨다운 후 재수집 시도", label, len(failed), len(jobs))
        time.sleep(3.0)
        recovered = 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = {pool.submit(_fetch_keyword_once, kw, cat, since, q): (kw, cat, q) for kw, cat, q in failed}
            for fut in as_completed(futures):
                job = futures[fut]
                arts, err, n = fut.result()
                if err is not None:
                    log.warning("RSS 수집 실패 (%s): %s", job[2] or job[0], err)
                else:
                    recovered += 1
                    results.extend(arts)
                    counts[job] = n
        if recovered:
            log.info("RSS 재수집으로 %d/%d개 복구 완료", recovered, len(failed))
    return results, counts


def collect_all(config: dict) -> list[dict]:
    """config의 전체 키워드를 수집한다.

    1) 구글 뉴스 RSS — 키워드별 '"키워드" when:1d' 병렬 조회(실패분 쿨다운 후 재수집). 수집 범위(lookback_hours)가
       하루를 넘으면 그 일수만큼 찾는다('when:3d' 등).
    2) 결과가 RSS 상한(100건)에 닿은 키워드는 태평양시 날짜 단위로 나눠 다시 조회해 합친다
       (split_saturated_queries, 기본 true).
    3) 네이버 뉴스 검색 API(선택, 키 있을 때만) — naver.collect_naver 참고.
    4) 언론사 표기를 표준 이름으로 바꾸고 주요 매체(major_media_only)만 남긴다.
    """
    now = datetime.now(timezone.utc)
    lookback = config.get("lookback_hours", 28)
    since = now - timedelta(hours=lookback)

    # 검색어의 기간은 설정값만 따른다 — 설정에 없을 때 수집 시효에 두는 여유(28시간) 때문에 이틀치를 찾지 않게 한다.
    days = config.get("lookback_hours", 24)
    jobs = [(kw, cat, _window_query(kw, days)) for cat, kws in config["keywords"].items() for kw in kws]
    results, counts = _run_rss_jobs(jobs, since, "1차 수집")

    if config.get("split_saturated_queries", True):
        saturated = [job for job, n in counts.items() if n >= _RSS_CAP]
        if saturated:
            split_jobs = [(kw, cat, q) for kw, cat, _ in saturated for q in _split_queries(kw, since, now)]
            log.info(
                "RSS 상한(%d건) 도달 키워드 %d개 — 날짜 분할 검색 %d건 추가: %s",
                _RSS_CAP, len(saturated), len(split_jobs), ", ".join(j[0] for j in saturated),
            )
            extra, _ = _run_rss_jobs(split_jobs, since, "분할 검색")
            results.extend(extra)

    try:
        from .naver import collect_naver

        naver = collect_naver(config, since)
    except Exception as e:  # 선택 연동 — 실패해도 구글 수집분으로 계속
        log.warning("네이버 뉴스 검색 실패(건너뜀): %s", e)
        naver = []
    # 네이버 결과를 앞에 둔다: 같은 (매체, 제목)이면 dedupe가 먼저 본 것(네이버 링크)을 남긴다
    results = naver + results

    n_raw = len(results)
    results = MediaResolver(config).apply(results)
    log.info("수집 완료: %d건 → 매체 필터 후 %d건 (키워드 %d개)", n_raw, len(results), len(jobs))
    return results


def _decode_google_news_standalone(url: str) -> str | None:
    """구글 뉴스 RSS 암호화 링크를 외부 라이브러리 없이 자체 복원(1차 디코더).

    googlenewsdecoder 라이브러리가 간접 의존성 충돌(예: selectolax deprecation)이나
    API 스키마 변경으로 실패할 때를 대비한 독립 실행 디코더.
    Google News batchexecute RPC 엔드포인트를 직접 호출해 원문 언론사 URL을 복원하며,
    _google_news_request를 통해 동시성 제한·429 백오프 재시도를 자동 적용한다.
    """
    # 1. 기사 고유 식별자(ID) 추출
    match = re.search(r"articles/([^/?]+)", url)
    if not match:
        return None
    art_id = match.group(1)

    page_url = f"https://news.google.com/rss/articles/{art_id}"
    try:
        # 2. 기사 페이지 요청하여 RPC 요청용 서명(signature)과 타임스탬프 파싱
        resp = _google_news_request(
            "GET",
            page_url,
            label="Google News 기사 페이지",
            headers=HEADERS,
            timeout=12,
        )
        if resp.status_code != 200:
            return None
        sg_m = re.search(r'data-n-a-sg="([^"]+)"', resp.text)
        ts_m = re.search(r'data-n-a-ts="([^"]+)"', resp.text)
        if not (sg_m and ts_m):
            return None
        sig, ts = sg_m.group(1), ts_m.group(1)

        # 3. Google News batchexecute RPC 요청 본문 구성
        ctx = [
            ["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None, None, None, None, 0, 1],
            "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0,
        ]
        inner = ["garturlreq", ctx, art_id, int(ts) if ts.isdigit() else ts, sig]
        envelopes = [["Fbv4je", json.dumps(inner, separators=(",", ":")), None, "0"]]
        body = f"f.req={urllib.parse.quote(json.dumps([envelopes], separators=(',', ':')))}"

        # 4. Google RPC 엔드포인트 호출
        post_resp = _google_news_request(
            "POST",
            "https://news.google.com/_/DotsSplashUi/data/batchexecute",
            label="Google News batchexecute",
            headers={
                "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                **HEADERS,
            },
            data=body,
            timeout=12,
        )
        if post_resp.status_code != 200:
            return None

        # 5. RPC 응답 파싱 및 원문 URL 추출
        text = post_resp.text
        if "\n\n" in text:
            text = text.split("\n\n", 1)[1]
        text = text.lstrip()
        if text.startswith(")]}'"):
            text = text.split("\n", 1)[1] if "\n" in text else text[4:]
        data = json.loads(text.lstrip())

        for row in data:
            if isinstance(row, list) and len(row) >= 3 and (row[0] == "wrb.fr" or (len(row) > 1 and row[1] == "Fbv4je")):
                payload = json.loads(row[2]) if isinstance(row[2], str) else row[2]
                if isinstance(payload, list) and len(payload) >= 2 and payload[0] == "garturlres":
                    return payload[1]
    except Exception as e:
        log.debug("자체 구글 뉴스 링크 복원 실패 (%s): %s", url[:40], e)
    return None


def resolve_links(articles: list[dict], max_workers: int = _GOOGLE_RESOLVE_WORKERS) -> None:
    """기사의 구글 뉴스 리다이렉트 링크를 실제 원문 URL로 병렬 복원하고,
    복원 성공 시 원문 페이지 메타태그에서 실제 발행 시각과 본문 전체를 추출.

    Gemini 2차 중복 제거와 Claude 3단계 상세 분류가 구글 RSS snippet 대신
    article["full_text"](본문 전체)와 article["page_published"](실제 발행
    시각)를 사용하므로, 최종 발송 전 소수에게만 적용하던 이전 방식에서
    앞당겨 실행하도록 바뀌었다. 1차 병렬 복원 후에도 일시적 429 등으로 미복원된
    기사가 남으면 쿨다운 후 저속(workers=2)으로 2차 재시도한다. 실패해도 예외를
    전파하지 않고 구글 링크를 유지하며 full_text/page_published는 None으로 남는다.
    """
    if not articles:
        return

    # 1. 서드파티 라이브러리 googlenewsdecoder 로드 시도
    try:
        from googlenewsdecoder import gnewsdecoder
    except Exception as e:
        log.warning("googlenewsdecoder 모듈 로드 실패(자체 내장 디코더로 대체 사용): %s", e)
        gnewsdecoder = None

    def _resolve(article: dict) -> None:
        url = article["link"]
        if "news.google.com" in url:
            # 1차 시도: C 라이브러리(selectolax) 충돌 없고 429 백오프가 내장된 순수 Python 자체 디코더 우선 사용
            try:
                standalone_url = _decode_google_news_standalone(url)
                if standalone_url:
                    article["link"] = standalone_url
            except Exception as e:
                log.debug("자체 내장 디코더 복원 실패 (%s): %s", article["title"][:30], e)

            # 2차 시도: 외부 라이브러리 googlenewsdecoder 시도 (동시성·간격 제어 적용)
            if "news.google.com" in article["link"] and gnewsdecoder is not None:
                try:
                    with _google_sem:
                        _wait_google_slot()
                        result = gnewsdecoder(url, interval=0.3)
                    if (result.get("success") or result.get("status")) and result.get("decoded_url"):
                        article["link"] = result["decoded_url"]
                except Exception as e:
                    log.debug("googlenewsdecoder 복원 실패 (%s): %s", article["title"][:30], e)

            # 3차 시도: HTTP 리다이렉트 추적
            if "news.google.com" in article["link"]:
                try:
                    resp = _google_news_request(
                        "GET",
                        url,
                        label="Google News 리다이렉트",
                        max_attempts=2,
                        headers=HEADERS,
                        timeout=15,
                        allow_redirects=True,
                    )
                    if "news.google.com" not in resp.url:
                        article["link"] = resp.url
                except Exception as e:
                    log.debug("링크 리다이렉트 실패 (%s): %s", article["title"][:30], e)

        # 원문 URL 복원 성공 시 실제 발행 시각과 본문 추출 (이미 추출된 경우 생략)
        if "news.google.com" not in article["link"] and "page_published" not in article:
            # 네이버 검색 결과는 n.news.naver.com 링크인데, GitHub 실행 서버에서는 그 페이지 요청이 대부분 시간
            # 초과된다(2026-12-19 실측 134건 ReadTimeout, 건당 12초). 언론사 원문 링크를 먼저 읽고, 발행 시각이나
            # 본문을 못 얻었을 때만 네이버 페이지를 읽는다. 싣는 링크는 네이버 것을 유지한다
            original = article.get("original_link")
            first, second = article["link"], None
            if original and original != article["link"]:
                first, second = original, article["link"]
            published, full_text, published_date = _fetch_page_info(first, article)
            if second and ((published is None and published_date is None) or not full_text
                           or _TRUNC_TAIL_RE.search(article.get("title", ""))):
                s_published, s_text, s_date = _fetch_page_info(second, article)
                if published is None and published_date is None:
                    published, published_date = s_published, s_date
                full_text = full_text or s_text
            article["page_published"] = published
            article["page_published_date"] = published_date
            if full_text:
                article["full_text"] = full_text

    with _page_status_lock:
        _page_status.clear()
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        list(pool.map(_resolve, articles))

    remaining = [a for a in articles if "news.google.com" in a["link"]]
    if remaining:
        log.info(
            "구글 뉴스 링크 1차 미복원 %d/%d건 — 3초 쿨다운 후 2차 재시도",
            len(remaining), len(articles),
        )
        time.sleep(3.0)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(_resolve, remaining))
        recovered = len(remaining) - sum(1 for a in remaining if "news.google.com" in a["link"])
        if recovered:
            log.info("구글 뉴스 링크 2차 재시도로 %d/%d건 추가 복원 완료", recovered, len(remaining))

    with _page_status_lock:
        failed = sorted(((n, h, s) for (h, s), n in _page_status.items() if s != "200"), reverse=True)
    if failed:
        log.info("원문 페이지 요청 실패(건수 호스트 상태): %s", ", ".join(f"{n} {h} {s}" for n, h, s in failed[:8]))

    unresolved = sum(1 for a in articles if "news.google.com" in a["link"])
    if unresolved:
        log.warning(
            "구글 뉴스 링크 복원 실패: %d/%d건 — 모든 복원 단계(1차/2차/3차 및 재시도) 실패",
            unresolved, len(articles),
        )


def filter_resolved_freshness(
    articles: list[dict],
    lookback_hours: int,
    *,
    drop_unverified: bool = False,
    defer_unresolved: bool = False,
    now: datetime | None = None,
) -> list[dict]:
    """resolve_links() 이후 원문 기준 발행 시점으로 신선도를 재검증.

    구글 뉴스 pubDate는 원문 재크롤링 시점으로 갱신되어 실제 발행일보다 최신으로
    표시되는 경우가 있다(2026-12-18: 2026-05-06 JTBC 영상 기사가 pubDate 12-17로 유입).
    판정 순서:
      (1) page_published(원문 메타·JSON 발행 시각) — now-lookback 이전이면 제외.
      (2) page_published_date(원문의 날짜만 있는 값) — now-lookback이 속한 KST 날짜보다 앞이면 제외.
      (2') 그것도 없고 네이버 검색 API로 들어온 기사면 네이버 등록 시각(naver_published) — (1)과 같은 기준.
      (2'') 그것도 없으면 URL 발행일 — 위 날짜에서 하루 더 여유(실제 게재보다 앞설 수 있음).
      (3) 셋 다 없으면 '미확인' — drop_unverified=True면 제외(fail-closed), 아니면 유지.
    defer_unresolved=True면 링크가 아직 news.google.com(원문 미복원)인 미확인 기사는
    원문 매체를 알 수 없으므로 제외를 미루고 유지한다(최종 복원 재시도 후 다시 판정).
    분류 전 적용(defer_unresolved=True)은 원문은 열렸지만 발행일 표기가 아예 없는 매체
    기사를 섹션 정원 배정 전에 빼고, 최종 적용은 남은 미확인 기사까지 뺀다.
    now: 기준 시각(파이프라인 시작 시각). 생략하면 호출 시각.
    """
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    strict_cutoff = now_utc - timedelta(hours=lookback_hours)
    cutoff_date = strict_cutoff.astimezone(KST).date()
    # URL 날짜는 원문 최초 등록일이라 실제 게재보다 앞설 수 있어(아시아경제 URL 12-08 → 입력 12-09 07:53,
    # 연합뉴스 AKR20261209… → 게재 12-17) 하루 여유를 둔다. 원문 표기를 못 찾았을 때만 쓰는 최후 신호다.
    url_cutoff_date = cutoff_date - timedelta(days=1)
    today = now_utc.astimezone(KST).date()

    kept = []
    deferred = 0
    for a in articles:
        page_dt = a.get("page_published")
        if page_dt is not None:
            page_dt_utc = page_dt.astimezone(timezone.utc) if page_dt.tzinfo else page_dt.replace(tzinfo=timezone.utc)
            if page_dt_utc < strict_cutoff:
                log.warning(
                    "발행일 재검증에서 제외 (%s, %s): 페이지 실제 발행시각=%s, pubDate=%s",
                    a["title"][:40], a.get("source"), page_dt_utc.isoformat(), a.get("published"),
                )
                continue
            kept.append(a)
            continue

        day, basis, limit = a.get("page_published_date"), "페이지 발행일", cutoff_date
        if day is None and a.get("naver_published"):
            try:
                naver_dt = datetime.fromisoformat(a["naver_published"]).astimezone(timezone.utc)
            except (TypeError, ValueError):
                naver_dt = None
            if naver_dt is not None:
                if naver_dt < strict_cutoff:
                    log.warning(
                        "발행일 재검증에서 제외 (%s, %s): 네이버 등록시각=%s",
                        a["title"][:40], a.get("source"), naver_dt.isoformat(),
                    )
                    continue
                kept.append(a)
                continue
        if day is None:
            day, basis, limit = _url_published_date(a["link"], today), "URL 발행일", url_cutoff_date
        if day is not None:
            if day < limit:
                log.warning(
                    "발행일 재검증에서 제외 (%s, %s): %s=%s, pubDate=%s",
                    a["title"][:40], a.get("source"), basis, day.isoformat(), a.get("published"),
                )
                continue
            kept.append(a)
            continue

        if drop_unverified and not (defer_unresolved and "news.google.com" in a["link"]):
            log.warning(
                "발행일 확인 불가로 제외 (%s, %s): %s, pubDate=%s",
                a["title"][:40], a.get("source"), a["link"][:80], a.get("published"),
            )
            continue
        deferred += 1
        kept.append(a)
    if deferred:
        log.info("발행일 확인 불가 %d건 — 이 단계에서는 유지(최종 재검증에서 다시 판정)", deferred)
    return kept


def _normalize_url(url: str) -> str:
    """같은 기사의 표기 차이(스킴·www/m·amp 경로·끝 슬래시)를 없앤 비교용 키."""
    p = urllib.parse.urlsplit(url.strip())
    host = re.sub(r"^(www|m|mobile)\.", "", p.netloc.lower())
    path = re.sub(r"/amp(?=/)", "", p.path).rstrip("/")
    return f"{host}{path}" + (f"?{p.query}" if p.query else "")


def filter_previously_sent(articles: list[dict], archive_dir, today_name: str, days: int) -> list[dict]:
    """최근 days일치 발송본(newsletters/*.md, 당일 파일 제외)에 이미 실린 기사 URL을 제외.

    구글 뉴스가 재크롤링한 기사의 pubDate를 갱신하면 같은 기사가 다음 날 다시 수집된다
    (12월 JTBC 영상 기사 3건이 이틀 연속 발송됨). 신선도 재검증의 보완 장치다.
    days<=0이면 아무것도 하지 않는다.
    """
    if days <= 0 or not articles:
        return articles
    from pathlib import Path

    files = sorted(p for p in Path(archive_dir).glob("*.md") if p.name != today_name)[-days:]
    sent = set()
    for p in files:
        for u in re.findall(r"https?://\S+", p.read_text(encoding="utf-8")):
            sent.add(_normalize_url(u))
    kept = []
    for a in articles:
        if _normalize_url(a["link"]) in sent:
            log.info("이전 발송본에 이미 실린 기사 제외 (%s, %s)", a["title"][:40], a.get("source"))
            continue
        kept.append(a)
    return kept
