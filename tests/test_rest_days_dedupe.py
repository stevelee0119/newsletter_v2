"""수집 범위가 하루를 넘는 호(쉰 다음 첫 호)의 1단계 로컬 중복 제거.

1단계는 제목이 비슷하면 묶고 매체 순위로 대표를 고른다. 사흘치를 한꺼번에 다루면 금요일의 '영장 청구'와 일요일의 '영장 기각'이
같은 묶음이 되어, 순위가 높은 매체의 금요일 기사가 남고 결과 기사가 사라진다 — 월요일 호가 이미 뒤집힌 소식을 싣게 된다.
하루를 넘게 떨어진 기사는 매일 냈다면 서로 다른 호의 후보였으므로 여기서 묶지 않고 뒤 단계(2·3단계의 '나중 단계 우선')에 맡긴다.
"""
from pathlib import Path

import yaml

from src.dedupe import dedupe

CONFIG = yaml.safe_load((Path(__file__).resolve().parents[1] / "config.yaml").read_text(encoding="utf-8"))
FRI = "2026-12-25T15:00:00+09:00"
SUN = "2026-12-27T02:00:00+09:00"
EARLY = "특검, 김아무개 전 장관 구속영장 청구"
LATE = "법원, 김아무개 전 장관 구속영장 기각"


def _article(title, source, published):
    return {"title": title, "source": source, "link": f"https://example.invalid/{source}/{title}",
            "published": published, "category": "law", "keyword": "특검", "summary": ""}


def _titles(hours, *articles):
    return sorted(a["title"] for a in dedupe([dict(a) for a in articles], {**CONFIG, "lookback_hours": hours}))


def test_one_day_window_clusters_as_before():
    """기본(하루) 범위의 동작은 그대로다 — 같은 묶음이 되고 순위 높은 매체가 남는다."""
    assert _titles(24, _article(EARLY, "법률신문", FRI), _article(LATE, "조선일보", SUN)) == [EARLY]


def test_later_outcome_survives_over_a_long_window():
    assert _titles(72, _article(EARLY, "법률신문", FRI), _article(LATE, "조선일보", SUN)) == sorted([EARLY, LATE])


def test_reports_within_a_day_still_merge_over_a_long_window():
    """같은 날 여러 매체가 낸 같은 사건 기사까지 풀지는 않는다."""
    assert _titles(72, _article(EARLY, "법률신문", FRI),
                   _article(LATE, "조선일보", "2026-12-25T21:00:00+09:00")) == [EARLY]


def test_articles_without_a_date_merge_as_before():
    assert _titles(72, _article(EARLY, "법률신문", None), _article(LATE, "조선일보", SUN)) == [EARLY]


def test_later_report_counts_its_own_coverage():
    """뒤 묶음의 보도 매체 수는 그 묶음의 것만 센다 — 금요일 기사 수가 일요일 결과 기사의 우선순위를 부풀리지 않는다."""
    out = dedupe([_article(EARLY, "법률신문", FRI), _article(EARLY + " 방침", "연합뉴스", FRI),
                  _article(LATE, "조선일보", SUN)], {**CONFIG, "lookback_hours": 72})
    assert {a["title"]: a["coverage"] for a in out} == {EARLY: 2, LATE: 1}
