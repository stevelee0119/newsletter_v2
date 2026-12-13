"""조간 1면 톱 수집 — 네이버 뉴스 '신문보기'(언론사가 제공한 지면 게재 목록)에서
각 신문 오늘자 A1면의 첫 기사 제목을 가져온다.

출처 (신문별 동일, 언론사 코드 oid만 다름 — config.yaml `frontpage.papers`):
  1순위: https://news.naver.com/main/list.naver?mode=LPOD&mid=sec&oid={oid}&listType=paper&date={YYYYMMDD}
         (`<h4 class="paper_h4">A1면</h4>` 바로 뒤 목록의 첫 `<dt><a>`)
  2순위: https://media.naver.com/press/{oid}/newspaper?date={YYYYMMDD}
         (`<span class="page_notation"><em>A1</em>면</span>` 블록의 첫 기사)

못 찾으면 추측하지 않고 None을 돌려준다(조판에서 "확인 못 함"). 어떤 오류가 나도
예외를 밖으로 내지 않아 뉴스레터 생성 본 흐름을 막지 않는다.
"""

from __future__ import annotations

import html
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests

log = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9",
}

DEFAULT_PAPERS = [
    {"name": "조선일보", "oid": "023"},
    {"name": "중앙일보", "oid": "025"},
    {"name": "동아일보", "oid": "020"},
    {"name": "매일경제", "oid": "009"},
    {"name": "한국경제", "oid": "015"},
    {"name": "국민일보", "oid": "005"},
    {"name": "한겨레", "oid": "028"},
    {"name": "서울신문", "oid": "081"},
    {"name": "경향신문", "oid": "032"},
    {"name": "세계일보", "oid": "022"},
]

_OLD_A1_RE = re.compile(r'<h4 class="paper_h4">\s*A?1면\s*</h4>(.*?)(?:<h4 class="paper_h4">|$)', re.S)
_OLD_ITEM_RE = re.compile(r'<dt>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_NEW_A1_RE = re.compile(
    r'<span class="page_notation"><em>A?1</em>면</span>(.*?)(?:<span class="page_notation">|$)', re.S
)
_NEW_ITEM_RE = re.compile(r'<a [^>]*href="([^"]+)"[^>]*>.*?<strong>(.*?)</strong>', re.S)
_ARTICLE_ID_RE = re.compile(r"/(\d{3})/(\d{10})")


def _clean(text: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return re.sub(r"\s+", " ", text).strip()


def _article_link(href: str) -> str:
    m = _ARTICLE_ID_RE.search(href)
    return f"https://n.news.naver.com/mnews/article/{m.group(1)}/{m.group(2)}" if m else href


def _get(url: str, timeout: float) -> str | None:
    for attempt in range(2):
        try:
            resp = requests.get(url, headers=_HEADERS, timeout=timeout)
            if resp.status_code == 200:
                return resp.text
            log.info("1면 출처 HTTP %s: %s", resp.status_code, url)
        except requests.RequestException as e:
            log.info("1면 출처 요청 실패(%d회차): %s — %s", attempt + 1, url, e)
    return None


def _first_a1(page: str | None, block_re: re.Pattern, item_re: re.Pattern) -> dict | None:
    if not page:
        return None
    block = block_re.search(page)
    if not block:
        return None
    item = item_re.search(block.group(1))
    if not item:
        return None
    title = _clean(item.group(2))
    if not title:
        return None
    return {"title": title, "link": _article_link(item.group(1))}


def fetch_one(oid: str, ymd: str, timeout: float = 10.0) -> dict | None:
    """한 신문의 A1면 첫 기사 {'title','link','via'} 또는 None."""
    old_url = (
        "https://news.naver.com/main/list.naver?mode=LPOD&mid=sec"
        f"&oid={oid}&listType=paper&date={ymd}"
    )
    found = _first_a1(_get(old_url, timeout), _OLD_A1_RE, _OLD_ITEM_RE)
    if found:
        return {**found, "via": "naver-list"}
    new_url = f"https://media.naver.com/press/{oid}/newspaper?date={ymd}"
    found = _first_a1(_get(new_url, timeout), _NEW_A1_RE, _NEW_ITEM_RE)
    if found:
        return {**found, "via": "naver-media"}
    return None


def fetch_frontpages(config: dict, now: datetime) -> dict | None:
    """설정된 신문들의 오늘자 1면 톱. 비활성화면 None.

    반환: {"sunday": bool, "items": [{"name", "title"|None, "link"|None}, ...]}
    """
    cfg = config.get("frontpage") or {}
    if not cfg.get("enabled", True):
        return None
    papers = cfg.get("papers") or DEFAULT_PAPERS
    if now.weekday() == 6:  # 일요일 — 조간 미발행
        log.info("1면 톱: 일요일이라 조간 미발행 — 수집 생략")
        return {"sunday": True, "items": []}

    ymd = now.strftime("%Y%m%d")
    timeout = float(cfg.get("timeout_seconds", 10))

    def _safe(paper: dict) -> dict:
        try:
            got = fetch_one(str(paper["oid"]), ymd, timeout)
        except Exception as e:  # 어떤 오류도 본 흐름을 막지 않는다
            log.warning("1면 톱 수집 예외(%s): %s", paper.get("name"), e)
            got = None
        if got:
            log.info("1면 톱 %s: %s (%s)", paper["name"], got["title"], got["via"])
            return {"name": paper["name"], "title": got["title"], "link": got["link"]}
        log.info("1면 톱 %s: 확인 못 함", paper["name"])
        return {"name": paper["name"], "title": None, "link": None}

    with ThreadPoolExecutor(max_workers=min(len(papers), 5)) as ex:
        items = list(ex.map(_safe, papers))
    ok = sum(1 for i in items if i["title"])
    log.info("1면 톱 수집: %d/%d", ok, len(items))
    return {"sunday": False, "items": items}
