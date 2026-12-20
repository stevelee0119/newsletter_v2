"""6️⃣ 오늘의 주요 일정 종합 — 정해진 매체의 정형 일정 기사를 LLM 없이 직접 찾는다.

뉴시스 '[오늘의 주요일정]법조(12월18일 금요일)', 뉴스1 '[오늘의 국회일정] (18일, 금)'처럼 매일 같은
매체가 같은 제목 형식으로 내는 기사라, 키워드 검색 결과에 섞어 LLM에게 고르게 하는 것보다 제목
정규식으로 정확히 집는 편이 안정적이다(config schedules 참고). 구글 뉴스 RSS를 검색하고, 네이버 API
키가 있으면 네이버 검색도 함께 본다. 못 찾은 항목은 link=None으로 돌려 '확인 못 함'으로 표기한다.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone

import requests

log = logging.getLogger(__name__)


def _title_regex(pattern: str, now: datetime) -> re.Pattern:
    return re.compile(pattern.replace("{m}", str(now.month)).replace("{d}", str(now.day)))


def _google_candidates(spec: dict, since: datetime) -> list[dict]:
    from .collect import _fetch_keyword_once

    hours = spec.get("window_hours")
    query = f"{spec['query']} when:{max(1, -(-int(hours) // 24)) if hours else 1}d"
    arts, err, _ = _fetch_keyword_once(spec["label"], "schedule", since, query)
    if err is not None:
        log.warning("일정 기사 검색 실패 (%s): %s", spec["label"], err)
    return arts


def _feed_candidates(spec: dict, since: datetime, resolver) -> list[dict]:
    """spec feeds(언론사 RSS)의 항목 — 구글 뉴스가 색인하지 않는 일정 기사 보완(예: 뉴시스 사회 RSS)."""
    import email.utils
    import xml.etree.ElementTree as ET

    out: list[dict] = []
    for url in spec.get("feeds") or []:
        try:
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (newsletter-bot)"}, timeout=15)
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
        except Exception as e:
            log.warning("일정 기사 RSS 실패 (%s, %s): %s", spec["label"], url, e)
            continue
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            try:
                pub = email.utils.parsedate_to_datetime(item.findtext("pubDate") or "")
            except (TypeError, ValueError):
                continue
            if pub.tzinfo is None:  # '-0000' 등 시간대 없는 표기 — UTC로 보고 비교(TypeError로 일정 전체 유실 방지)
                pub = pub.replace(tzinfo=timezone.utc)
            if not title or not link or pub < since:
                continue
            out.append({"title": title, "link": link, "source": resolver.from_url(link) or "",
                        "published": pub.isoformat()})
    return out


def _naver_candidates(spec: dict, since: datetime, resolver) -> list[dict]:
    cid, secret = os.environ.get("NAVER_CLIENT_ID"), os.environ.get("NAVER_CLIENT_SECRET")
    if not (cid and secret):
        return []
    from .naver import API_URL, auth_headers, parse_items

    try:
        resp = requests.get(
            API_URL,
            params={"query": spec["query"].replace('"', ""), "display": 50, "sort": "date"},
            headers=auth_headers(cid, secret),
            timeout=15,
        )
        resp.raise_for_status()
        arts, _ = parse_items(resp.json().get("items") or [], spec["label"], "schedule", since, resolver)
        return arts
    except Exception as e:
        log.warning("일정 기사 네이버 검색 실패 (%s): %s", spec["label"], e)
        return []


def pick(spec: dict, candidates: list[dict], now: datetime) -> dict | None:
    """후보 중 제목 정규식·허용 매체에 맞는 기사 1건(매체 우선순위 → 최신순)."""
    rx = _title_regex(spec["title"], now)
    sources = list(spec.get("sources") or [])
    matched = [a for a in candidates if rx.search(a["title"]) and (not sources or a["source"] in sources)]
    if not matched:
        return None
    matched.sort(key=lambda a: (
        sources.index(a["source"]) if a["source"] in sources else len(sources),
        0 if "news.naver.com" in a["link"] else 1,
        -(datetime.fromisoformat(a["published"]).timestamp() if a.get("published") else 0),
    ))
    return matched[0]


def fetch_schedules(config: dict, now: datetime) -> list[dict]:
    """config schedules 항목별 {label, title, source, link(None이면 확인 못 함), show_title} 목록. 요일 밖 항목은 생략."""
    from .collect import MediaResolver, resolve_links

    specs = config.get("schedules") or []
    resolver = MediaResolver(config)
    lookback = int(config.get("lookback_hours", 24))
    out: list[dict] = []
    for spec in specs:
        if spec.get("weekdays") is not None and now.weekday() not in spec["weekdays"]:
            continue
        since = now.astimezone(timezone.utc) - timedelta(hours=int(spec.get("window_hours") or lookback))
        cands = (_naver_candidates(spec, since, resolver) + _feed_candidates(spec, since, resolver)
                 + _google_candidates(spec, since))
        for a in cands:
            a["source"] = resolver.canonical(a.get("source", ""), a.get("link"))
        best = pick(spec, cands, now)
        if best is None:
            log.info("일정 기사 확인 못 함: %s", spec["label"])
            out.append({"label": spec["label"], "title": None, "source": None, "link": None,
                        "show_title": bool(spec.get("show_title"))})
            continue
        out.append({"label": spec["label"], "title": best["title"], "source": best["source"], "link": best["link"],
                    "show_title": bool(spec.get("show_title"))})

    pending = [o for o in out if o["link"] and "news.google.com" in o["link"]]
    if pending:
        # 원문 링크로 바꿔 싣는다(발행일·본문 추출은 필요 없지만 resolve_links가 함께 수행 — 실패해도 무방)
        resolve_links(pending, max_workers=2)
    found = sum(1 for o in out if o["link"])
    log.info("일정 기사: %d/%d건 확인", found, len(out))
    return out
