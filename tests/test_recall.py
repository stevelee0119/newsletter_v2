"""2026-12-22 사용자 편집본 대조에서 확인한 누락 원인의 재발 방지 시험."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from src import dedupe as D
from src import expert_feeds as E
from src.collect import MediaResolver
from src.format_newsletter import _bullets

CFG = yaml.safe_load((Path(__file__).parent.parent / "config.yaml").read_text(encoding="utf-8"))


def art(title, source="연합뉴스", category="defense", **kw):
    return {"title": title, "source": source, "category": category, "keyword": "국방부", "link": f"https://x.kr/{title}",
            "published": "2026-12-21T15:00:00+09:00", **kw}


def titles(arts):
    return [a["title"] for a in arts]


def test_new_stage_is_not_absorbed_by_earlier_stage():
    old = art("김규하 합참의장 후보자 청문보고서 채택", "국방일보")
    new = art("李대통령, 김규하 합참의장 임명안 재가…내정 3주만")
    assert set(titles(D.dedupe([old, new], CFG))) == {old["title"], new["title"]}


def test_same_stage_still_merges():
    a = art("李대통령, 김규하 합참의장 임명안 재가…내정 3주만")
    b = art("이 대통령, 김규하 합참의장 임명안 재가", "KBS")
    assert len(D.dedupe([a, b], CFG)) == 1


def test_single_outlet_defense_story_beats_irrelevant_ones_at_cap():
    noise = [art("[부고] 김진영 씨 외조부상"), art("환율 12.6원 내린 1332.4원")]
    story = art("해병 1사단 작전권, 31일 육군 → 해병대 환원된다", "노컷뉴스")
    dropped = []
    kept = D.dedupe([*noise, story], {**CFG, "candidate_limits": {"defense": 1}}, dropped)
    assert titles(kept) == [story["title"]]
    assert len(dropped) == 2


def test_stage2_keeps_article_with_latest_stage():
    arts = [art("청문보고서 채택", "국방일보"), art("임명안 재가", "이데일리")]
    order = D._group_order([0, 1], arts, {1}, CFG["media_rank"])
    assert order[0] == 1
    assert D._group_order([0, 1], arts, set(), CFG["media_rank"])[0] == 0


def test_supplement_media_only_for_military_titles():
    r = MediaResolver(CFG)
    got = r.apply([
        art("“군부대 ‘임시초소’ 운영에 사유재산권 침해”", "강원일보"),
        art("[단독] 軍 '가혹행위' 실태", "www.incheonilbo.com"),
        art("강릉 겨울축제 개막", "강원일보"),
        art("군부대 앞 도로 개통", "강원일보", category="law"),
        art("군부대 소식", "부산일보"),
    ])
    assert [a["source"] for a in got] == ["강원일보", "인천일보"]


def _feed(items):
    body = "".join(
        f"<item><title>{t}</title><link>https://b.org/{i}</link><pubDate>{d}</pubDate><description>&lt;p&gt;IHL&lt;/p&gt;</description></item>"
        for i, (t, d) in enumerate(items))
    return f'<?xml version="1.0"?><rss><channel>{body}</channel></rss>'.encode()


def test_expert_feed_keeps_recent_posts_only():
    since = datetime(2026, 12, 20, 21, 31, tzinfo=timezone.utc)
    xml = _feed([("Drone &#8211; Part II", "Mon, 21 Dec 2026 13:13:03 +0000"), ("Old", "Fri, 18 Dec 2026 19:47:04 +0000")])
    arts, reached_old = E.parse_feed(xml, "Lieber", since)
    assert titles(arts) == ["Drone – Part II"] and reached_old
    assert arts[0]["page_published"].tzinfo and arts[0]["full_text"] == "IHL"


def test_expert_feed_failure_does_not_raise(monkeypatch):
    def boom(*a, **k):
        raise E.requests.ConnectionError("x")
    monkeypatch.setattr(E.requests, "get", boom)
    assert E.fetch_expert_posts(CFG, datetime.now(timezone.utc) - timedelta(hours=24)) == []


def test_expert_post_format():
    assert _bullets([art("IHL", "Lieber", marker="✔️", link="https://l")], CFG)[0] == "✔️ IHL"
