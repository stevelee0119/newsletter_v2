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

import requests

log = logging.getLogger(__name__)

# trafilatura(lxml C 바인딩) 멀티스레드 동시 메모리 해제 충돌(SIGABRT) 방지용 락
_trafilatura_lock = threading.Lock()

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
_URL_DATE_RE = re.compile(r"(20\d{6})")
_META_DATE_PATTERNS = [
    re.compile(r'property=["\']article:published_time["\'][^>]*content=["\']([^"\']+)["\']', re.I),
    re.compile(r'content=["\']([^"\']+)["\'][^>]*property=["\']article:published_time["\']', re.I),
    re.compile(r'itemprop=["\']datePublished["\'][^>]*content=["\']([^"\']+)["\']', re.I),
    re.compile(r'name=["\']publish(?:ed)?-?date["\'][^>]*content=["\']([^"\']+)["\']', re.I),
    re.compile(r'"datePublished"\s*:\s*"([^"]+)"'),
]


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


def _rss_url(keyword: str) -> str:
    query = f'"{keyword}" when:1d'
    return f"{RSS_BASE}?{urllib.parse.urlencode({'q': query, 'hl': 'ko', 'gl': 'KR', 'ceid': 'KR:ko'})}"


def _parse_pubdate(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None


def _url_published_date(url: str):
    """기사 URL에 포함된 발행일(YYYYMMDD, 국내 언론사 URL 관례)을 추출.

    구글 뉴스의 pubDate는 원문 재크롤링/업데이트 시점으로 갱신되는 경우가 있어
    실제 최초 발행일보다 최신으로 표시될 수 있다. URL에 새겨진 발행일은 대부분
    바뀌지 않으므로 pubDate 신뢰도를 보강하는 2차 신호로 사용한다.
    """
    for match in _URL_DATE_RE.finditer(url):
        try:
            return datetime.strptime(match.group(1), "%Y%m%d").date()
        except ValueError:
            continue
    return None


def _parse_iso(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def _fetch_page_info(url: str) -> tuple[datetime | None, str | None]:
    """기사 원문 페이지를 1회 요청해 (실제 발행 시각, 본문 전체 텍스트)를 추출.

    발행 시각: 메타태그(article:published_time 등)에서 정규식으로 추출한다.
    URL에 날짜가 새겨져 있지 않은 언론사(네이버 뉴스 등 아이디 기반 URL 포함)
    에도 적용 가능한, 더 신뢰도 높은 신선도 신호다.
    본문: trafilatura로 광고/네비게이션 등을 제거한 본문만 추출한다(중복·과거
    기사 판단을 제목만으로는 놓치는 경우를 보완하기 위해 Claude/Gemini에 전달).
    둘 다 베스트 에포트이며 실패해도 예외를 전파하지 않고 None을 반환한다.
    """
    try:
        resp = requests.get(url, headers=HEADERS, timeout=12)
        html = resp.text
    except Exception:
        return None, None

    published = None
    for pat in _META_DATE_PATTERNS:
        m = pat.search(html[:150_000])
        if m:
            dt = _parse_iso(m.group(1))
            if dt:
                published = dt if dt.tzinfo else dt.replace(tzinfo=KST)
                break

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

    return published, full_text


def _clean_title(title: str, source: str) -> str:
    # 구글 뉴스 제목은 "제목 - 언론사" 형태
    suffix = f" - {source}"
    if source and title.endswith(suffix):
        title = title[: -len(suffix)]
    return title.strip()


def _fetch_keyword_once(
    keyword: str, category: str, since: datetime
) -> tuple[list[dict], Exception | None]:
    """단일 키워드 RSS를 조회해 (기사 목록, 실패 예외 또는 None)을 반환."""
    try:
        resp = _google_news_request(
            "GET",
            _rss_url(keyword),
            label=f"RSS({keyword})",
            headers=HEADERS,
            timeout=20,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
    except Exception as e:
        return [], e

    articles = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        source = (item.findtext("source") or "").strip()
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
                "description": re.sub(r"<[^>]+>", "", desc)[:300],
                "published": pub.astimezone(KST).isoformat() if pub else None,
                "keyword": keyword,
                "category": category,
            }
        )
    return articles, None


def fetch_keyword(keyword: str, category: str, since: datetime) -> list[dict]:
    """단일 키워드의 RSS를 조회해 기사 dict 목록을 반환."""
    articles, err = _fetch_keyword_once(keyword, category, since)
    if err is not None:  # 개별 키워드 실패는 건너뜀
        log.warning("RSS 수집 실패 (%s): %s", keyword, err)
    return articles


def collect_all(config: dict) -> list[dict]:
    """config의 전체 키워드를 병렬 수집 (429 등 실패 키워드는 쿨다운 후 2차 재수집)."""
    since = datetime.now(timezone.utc) - timedelta(hours=config.get("lookback_hours", 28))
    blocklist = set(config.get("source_blocklist") or [])

    jobs = []
    for category, keywords in config["keywords"].items():
        for kw in keywords:
            jobs.append((kw, category))

    results: list[dict] = []
    failed_jobs: list[tuple[str, str, Exception]] = []
    with ThreadPoolExecutor(max_workers=_GOOGLE_RSS_WORKERS) as pool:
        futures = {
            pool.submit(_fetch_keyword_once, kw, cat, since): (kw, cat) for kw, cat in jobs
        }
        for fut in as_completed(futures):
            kw, cat = futures[fut]
            arts, err = fut.result()
            if err is not None:
                failed_jobs.append((kw, cat, err))
            else:
                results.extend(arts)

    if failed_jobs:
        log.info(
            "RSS 1차 수집 실패 키워드 %d/%d개 — 3초 쿨다운 후 재수집 시도",
            len(failed_jobs), len(jobs),
        )
        time.sleep(3.0)
        recovered = 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            retry_futures = {
                pool.submit(_fetch_keyword_once, kw, cat, since): (kw, cat)
                for kw, cat, _ in failed_jobs
            }
            for fut in as_completed(retry_futures):
                kw, _ = retry_futures[fut]
                arts, err = fut.result()
                if err is not None:
                    log.warning("RSS 수집 실패 (%s): %s", kw, err)
                else:
                    recovered += 1
                    results.extend(arts)
        if recovered:
            log.info("RSS 2차 재수집으로 %d/%d개 키워드 복구 완료", recovered, len(failed_jobs))

    if blocklist:
        results = [a for a in results if a["source"] not in blocklist]

    log.info("수집 완료: %d건 (키워드 %d개)", len(results), len(jobs))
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
            published, full_text = _fetch_page_info(article["link"])
            article["page_published"] = published
            if full_text:
                article["full_text"] = full_text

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

    unresolved = sum(1 for a in articles if "news.google.com" in a["link"])
    if unresolved:
        log.warning(
            "구글 뉴스 링크 복원 실패: %d/%d건 — 모든 복원 단계(1차/2차/3차 및 재시도) 실패",
            unresolved, len(articles),
        )


def filter_resolved_freshness(articles: list[dict], lookback_hours: int) -> list[dict]:
    """resolve_links() 이후 실제 발행 시각으로 신선도를 재검증(2차 안전망).

    구글 뉴스 pubDate는 원문 재크롤링/업데이트 시점으로 갱신되어 실제 최초
    발행일보다 최신으로 표시되는 경우가 있다. 최종 선정된 소수의 기사만 대상
    으로, (1) 원문 페이지 메타태그의 실제 발행 시각(page_published, 시간 단위
    정밀도)을 최우선으로 쓰고, 없으면 (2) URL에 새겨진 발행일(국내 언론사 URL
    관례, 날짜 단위 정밀도라 하루 여유를 둠)로 보조 판단한다. 둘 다 못 구하면
    (예: 네이버 뉴스처럼 URL에 날짜가 없고 메타태그 추출도 실패) 통과시킨다 —
    구글 pubDate 기준으로는 이미 수집 단계에서 24시간 이내로 필터링된 상태다.
    """
    now_utc = datetime.now(timezone.utc)
    strict_cutoff = now_utc - timedelta(hours=lookback_hours)
    lenient_cutoff_date = (now_utc - timedelta(hours=lookback_hours)).astimezone(KST).date() - timedelta(days=1)

    kept = []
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

        url_date = _url_published_date(a["link"])
        if url_date is not None and url_date < lenient_cutoff_date:
            log.warning(
                "발행일 재검증에서 제외 (%s, %s): URL 발행일=%s, pubDate=%s",
                a["title"][:40], a.get("source"), url_date.isoformat(), a.get("published"),
            )
            continue
        kept.append(a)
    return kept
