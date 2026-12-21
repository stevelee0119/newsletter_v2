"""해외 국제법 전문 블로그 수집기(config expert_feeds).

국제인도법·무력사용법 글은 구글 뉴스 한국판·네이버 검색에 나오지 않아 블로그 RSS를 직접 읽는다
(2026-12-22 사용자 편집본에서 Articles of War·Just Security 글이 추가된 것을 계기로 도입).
주요 매체 필터·후보 상한을 거치지 않고 분류 단계로 바로 들어가며, 실을지는 3단계 분류가 정한다.
"""

from __future__ import annotations

import html
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import requests

from .collect import HEADERS, _parse_pubdate

log = logging.getLogger(__name__)

EXPERT_KEYWORD = "국제법 전문 블로그"  # 분류 지시문이 이 값으로 전문 블로그 글을 알아본다
_TAG_RE = re.compile(r"<[^>]+>")


def _text(value: str | None) -> str:
    return " ".join(html.unescape(_TAG_RE.sub(" ", html.unescape(value or ""))).split())


def parse_feed(content: bytes, name: str, since: datetime) -> tuple[list[dict], bool]:
    """RSS 본문 → (since 이후 글 목록, 그보다 오래된 글을 만났는지)."""
    posts, reached_old = [], False
    for item in ET.fromstring(content).iter("item"):
        title, link = _text(item.findtext("title")), (item.findtext("link") or "").strip().split("?")[0]
        pub = _parse_pubdate(item.findtext("pubDate"))
        if not title or not link or pub is None:
            continue
        if pub.tzinfo is None:
            pub = pub.replace(tzinfo=timezone.utc)
        if pub < since:
            reached_old = True
            continue
        summary = _text(item.findtext("description"))
        posts.append({
            "title": title, "link": link, "source": name, "category": "defense", "keyword": EXPERT_KEYWORD,
            "description": summary[:300], "full_text": summary, "published": pub.isoformat(),
            "page_published": pub, "coverage": 1, "marker": "✔️",
        })
    return posts, reached_old


def fetch_expert_posts(config: dict, since: datetime) -> list[dict]:
    """expert_feeds의 최근 글. 피드 하나가 실패해도 나머지로 계속한다."""
    out: list[dict] = []
    for feed in config.get("expert_feeds") or []:
        # 하루에 한 쪽(10건)을 넘겨 올리는 곳이 있어 오래된 글을 만날 때까지 최대 pages쪽을 읽는다
        for page in range(1, int(feed.get("pages", 1)) + 1):
            try:
                resp = requests.get(feed["url"], params={"paged": page} if page > 1 else None,
                                    headers=HEADERS, timeout=20)
                resp.raise_for_status()
                posts, reached_old = parse_feed(resp.content, feed["name"], since)
            except (requests.RequestException, ET.ParseError) as e:
                log.warning("전문 블로그 수집 실패(건너뜀) %s %d쪽: %s", feed["name"], page, e)
                break
            out.extend(posts)
            if reached_old:
                break
    unique = list({p["link"]: p for p in out}.values())
    log.info("전문 블로그 글: %d건", len(unique))
    return unique
