"""수집 범위가 하루를 넘을 때(쉰 다음 첫 호) 검색이 그 범위를 따르는지 — 구글 검색어의 기간, 네이버 페이지 수."""
import urllib.parse
from datetime import datetime, timedelta, timezone

import pytest

from src import collect as C
from src import dynamic as D
from src import naver as N

KEYWORDS = {"defense": ["군사법원"], "law": ["대법원"]}


class _PassThrough:
    def __init__(self, config):
        pass

    def apply(self, articles):
        return articles


def _collect_jobs(monkeypatch, config):
    """collect_all을 돌려 구글 RSS에 넘긴 (키워드, 분야, 검색어) 작업을 돌려준다."""
    seen = []

    def run(jobs, since, label):
        seen.extend(jobs)
        return [], {}

    monkeypatch.setattr(C, "_run_rss_jobs", run)
    monkeypatch.setattr(C, "MediaResolver", _PassThrough)
    monkeypatch.setattr(N, "collect_naver", lambda config, since: [])
    C.collect_all({"keywords": KEYWORDS, **config})
    return seen


def test_default_search_is_still_one_day():
    query = urllib.parse.parse_qs(urllib.parse.urlparse(C._rss_url("군사법원")).query)["q"][0]
    assert query == '"군사법원" when:1d'


def test_one_day_window_uses_the_default_query(monkeypatch):
    jobs = _collect_jobs(monkeypatch, {"lookback_hours": 24})
    assert jobs == [("군사법원", "defense", None), ("대법원", "law", None)]


def test_missing_window_setting_keeps_the_default_query(monkeypatch):
    """설정에 lookback_hours가 없으면 수집 시효는 여유를 둔 28시간이지만 검색어는 이전과 같은 하루치다."""
    assert _collect_jobs(monkeypatch, {}) == [("군사법원", "defense", None), ("대법원", "law", None)]


def test_three_day_window_searches_three_days(monkeypatch):
    """월요일 호(72시간): 'when:1d'로는 금·토 기사를 구글에서 받지 못한다."""
    jobs = _collect_jobs(monkeypatch, {"lookback_hours": 72})
    assert jobs == [("군사법원", "defense", '"군사법원" when:3d'), ("대법원", "law", '"대법원" when:3d')]


def test_saturated_keyword_is_still_split_by_date_over_the_whole_window(monkeypatch):
    calls = []

    def run(jobs, since, label):
        calls.append((label, list(jobs)))
        return [], ({jobs[0]: C._RSS_CAP} if label == "1차 수집" else {})

    monkeypatch.setattr(C, "_run_rss_jobs", run)
    monkeypatch.setattr(C, "MediaResolver", _PassThrough)
    monkeypatch.setattr(N, "collect_naver", lambda config, since: [])
    C.collect_all({"keywords": KEYWORDS, "lookback_hours": 72})
    label, split = calls[1]
    assert label == "분할 검색"
    assert {kw for kw, _, _ in split} == {"군사법원"}
    assert len(split) >= 4 and all("after:" in q and "before:" in q for _, _, q in split)  # 72시간에 걸친 날짜마다


def test_dynamic_search_follows_the_window(monkeypatch):
    seen = []
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setattr(D, "_ask_queries", lambda titles, existing, max_queries, config: [("핵잠 특별법", "defense")])
    monkeypatch.setattr("src.dedupe.dedupe", lambda articles, config, *a, **k: [{"title": "사건", "coverage": 9}])
    monkeypatch.setattr(C, "_run_rss_jobs", lambda jobs, since, label: (seen.extend(jobs), ([], {}))[1])
    monkeypatch.setattr(C, "MediaResolver", _PassThrough)
    monkeypatch.setattr(N, "collect_naver", lambda config, since: [])
    D.expand([{"title": "사건"}], {"keywords": KEYWORDS, "lookback_hours": 72})
    assert seen == [("핵잠 특별법", "defense", '"핵잠 특별법" when:3d')]
    seen.clear()
    D.expand([{"title": "사건"}], {"keywords": KEYWORDS, "lookback_hours": 24})
    assert seen == [("핵잠 특별법", "defense", None)]


@pytest.mark.parametrize("hours,configured,expected", [
    (24, 5, 5),     # 평일: 설정값 그대로
    (48, 5, 10),    # 이틀치: 두 배
    (72, 5, 10),    # 사흘치: API 한도(최신 1,000건 = 10쪽)에서 멈춘다
    (72, 2, 6),
])
def test_naver_reads_more_pages_for_a_longer_window(monkeypatch, hours, configured, expected):
    pages = []
    monkeypatch.setenv("NAVER_CLIENT_ID", "id")
    monkeypatch.setenv("NAVER_CLIENT_SECRET", "secret")
    monkeypatch.setattr(C, "MediaResolver", _PassThrough)
    monkeypatch.setattr(N, "_search", lambda session, kw, cat, since, resolver, max_pages, breaker:
                        pages.append(max_pages) or [])
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    N.collect_naver({"keywords": KEYWORDS, "lookback_hours": hours,
                     "naver_search": {"enabled": True, "max_pages": configured}}, since)
    assert pages == [expected, expected]
