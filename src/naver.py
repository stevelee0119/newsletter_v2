"""네이버 뉴스 검색 API 수집기(선택 연동).

구글 뉴스 RSS는 검색어당 100건·관련도순이라 넓은 키워드에서 기사가 묻힌다. 네이버 뉴스 검색 API는
최신순(sort=date)으로 100건씩 최대 1,000건까지 넘겨 볼 수 있어 수집 범위(기본 24시간) 안의 기사를
빠짐없이 훑기에 유리하다. NAVER_CLIENT_ID·NAVER_CLIENT_SECRET 환경변수(GitHub Secret)가 없으면
아무것도 하지 않는다(그레이스풀 스킵).

API(2026-12-19 이관): GET https://naverapihub.apigw.ntruss.com/search/v1/news — NAVER API HUB(네이버 클라우드
  플랫폼). 네이버 개발자센터(openapi.naver.com) 검색 API는 2026-07-31부터 신규 신청이 막혀 API HUB로 옮겼다
  (공지 https://developers.naver.com/notice/article/32530).
  헤더 X-NCP-APIGW-API-KEY-ID(Client ID) / X-NCP-APIGW-API-KEY(Client Secret),
  인자 query·display(≤100)·start(≤1000)·sort(sim|date)
  응답 items[]: title(<b> 강조 태그 포함)·originallink(언론사 원문)·link(네이버 제휴 매체면
  n.news.naver.com 기사, 아니면 원문과 같음)·description·pubDate(RFC 822, +0900). 언론사 이름 필드는 없다 —
  원문 도메인을 config media_domains로 언론사 이름에 대응시킨다(대응 못 하면 주요 매체 필터에서 빠짐).
  하루 호출 한도 25,000회(월 775,000회).
"""

from __future__ import annotations

import email.utils
import html
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests

log = logging.getLogger(__name__)

API_URL = "https://naverapihub.apigw.ntruss.com/search/v1/news"
_DISPLAY = 100
_MAX_START = 1000
_WORKERS = 4
_TAG_RE = re.compile(r"<[^>]+>")


def auth_headers(cid: str, secret: str) -> dict:
    """NAVER API HUB 인증 헤더."""
    return {"X-NCP-APIGW-API-KEY-ID": cid, "X-NCP-APIGW-API-KEY": secret}


def _clean(text: str) -> str:
    return html.unescape(_TAG_RE.sub("", text or "")).strip()


def _parse_date(text: str | None) -> datetime | None:
    try:
        return email.utils.parsedate_to_datetime(text) if text else None
    except (TypeError, ValueError):
        return None


def parse_items(items: list[dict], keyword: str, category: str, since: datetime, resolver) -> tuple[list[dict], bool]:
    """API 응답 items를 수집기 기사 dict로 바꾼다. 반환: (기사 목록, 수집 범위보다 오래된 항목을 만났는지)."""
    out: list[dict] = []
    reached_old = False
    for it in items:
        pub = _parse_date(it.get("pubDate"))
        if pub is None:
            continue
        if pub < since:
            reached_old = True
            continue
        title = _clean(it.get("title", ""))
        original = (it.get("originallink") or "").strip()
        naver_link = (it.get("link") or "").strip()
        link = naver_link if "news.naver.com" in naver_link else (original or naver_link)
        if not title or not link:
            continue
        source = resolver.from_url(original) if original else None
        out.append(
            {
                "title": title,
                "link": link,
                "original_link": original or None,
                "source": source or (re.sub(r"^www\.", "", original.split("/")[2]) if original.count("/") >= 2 else ""),
                "description": _clean(it.get("description", ""))[:300],
                "published": pub.isoformat(),
                "keyword": keyword,
                "category": category,
                "via": "naver",
                # 네이버가 기사를 받은 시각. 원문 페이지에서 발행 시각을 못 읽을 때 신선도 재검증의 마지막 신호로 쓴다
                "naver_published": pub.isoformat(),
            }
        )
    return out, reached_old


class _Breaker:
    """연속 실패 차단기 — API가 멈추거나 계속 거부하면 남은 키워드 요청을 내지 않는다.

    키워드 160여 개가 요청마다 15초 시간 초과를 3회씩 겪으면 수집이 30분 넘게 늦어진다(Sourcery PR #11 지적).
    요청 실패가 limit번 연달아 나면 열려서, 이후 요청은 바로 건너뛰고 RSS 결과로만 진행한다. 성공하면 0으로 되돌린다.
    """

    def __init__(self, limit: int):
        self.limit = max(1, limit)
        self._fails = 0
        self._lock = threading.Lock()
        self.open = False

    def record(self, ok: bool) -> None:
        with self._lock:
            if ok:
                self._fails = 0
                return
            self._fails += 1
            if not self.open and self._fails >= self.limit:
                self.open = True
                log.warning("네이버 검색 요청 %d번 연속 실패 — 남은 키워드 요청을 건너뜀", self._fails)


def _search(
    session: requests.Session, keyword: str, category: str, since: datetime, resolver, max_pages: int,
    breaker: _Breaker | None = None,
) -> list[dict]:
    results: list[dict] = []
    for page in range(max_pages):
        start = 1 + page * _DISPLAY
        if start > _MAX_START or (breaker is not None and breaker.open):
            break
        params = {"query": keyword, "display": _DISPLAY, "start": start, "sort": "date"}
        resp = None
        for attempt in range(3):
            try:
                resp = session.get(API_URL, params=params, timeout=15)
            except requests.RequestException as e:
                log.debug("네이버 검색 요청 오류 (%s, %d): %s", keyword, attempt + 1, e)
                resp = None
            if resp is not None and resp.status_code not in (429, 500, 502, 503, 504):
                break
            if breaker is not None and breaker.open:
                break
            time.sleep(1.0 * (attempt + 1))
        if breaker is not None:
            breaker.record(resp is not None and resp.status_code == 200)
        if resp is None or resp.status_code != 200:
            code = resp.status_code if resp is not None else "연결 실패"
            body = resp.text[:200] if resp is not None else ""
            log.warning("네이버 검색 실패 (%s, start=%d): %s %s", keyword, start, code, body)
            break
        try:
            items = resp.json().get("items") or []
            arts, reached_old = parse_items(items, keyword, category, since, resolver)
        except Exception as e:  # 한 키워드의 응답 이상이 다른 키워드 수집분까지 버리지 않게(Sourcery PR #10 지적)
            log.warning("네이버 검색 응답 처리 실패 (%s, start=%d): %s", keyword, start, e)
            break
        results.extend(arts)
        if reached_old or len(items) < _DISPLAY:
            break
    return results


def collect_naver(config: dict, since: datetime) -> list[dict]:
    """config 키워드 전체를 네이버 뉴스 검색 API로 최신순 수집. 키가 없거나 꺼져 있으면 []."""
    opts = config.get("naver_search") or {}
    if opts.get("enabled", True) is False:
        return []
    cid, secret = os.environ.get("NAVER_CLIENT_ID"), os.environ.get("NAVER_CLIENT_SECRET")
    if not (cid and secret):
        log.info("네이버 API 키 없음 — 네이버 뉴스 검색 건너뜀")
        return []
    from .collect import MediaResolver
    from .rest_days import window_days

    resolver = MediaResolver(config)
    # 수집 범위가 며칠이면(쉰 다음 첫 호) 그 일수만큼 더 넘겨 본다 — 최신순이라 앞 날짜 기사는 뒤쪽에 있다.
    # API가 주는 한도(키워드당 최신 1,000건)는 넘지 못한다. 범위 밖 기사를 만나면 어차피 일찍 멈춘다.
    pages = int(opts.get("max_pages", 5)) * window_days(config.get("lookback_hours", 24))
    max_pages = max(1, min(pages, _MAX_START // _DISPLAY))
    jobs = [(kw, cat) for cat, kws in config["keywords"].items() for kw in kws]
    session = requests.Session()
    session.headers.update(auth_headers(cid, secret))

    breaker = _Breaker(int(opts.get("max_consecutive_failures", 8)))
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
        for arts in pool.map(lambda j: _search(session, j[0], j[1], since, resolver, max_pages, breaker), jobs):
            results.extend(arts)
    log.info("네이버 뉴스 검색: %d건 (키워드 %d개)", len(results), len(jobs))
    return results
