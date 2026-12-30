"""2026-12-30 사용자 완성본 대조에서 확인한 누락 원인의 재발 방지 시험 — 후보 상한, 매체, 연말 결산, 고정 링크."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from scripts import build_site as B
from src import classify as K
from src import dedupe as D
from src import deliver
from src import format_newsletter as F
from src import settings as S
from src.collect import MediaResolver

ROOT = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
OPERATING = S.load_config(S.resolve_paths(ROOT, {"NEWSLETTER_CONFIG_OVERRIDE": "config.operating.yaml"}))
KST = timezone(timedelta(hours=9))
DASHBOARD = "https://url.kr/btr35d"  # 방문 수를 이 단축 주소로 집계하므로 원래 주소로 바꾸지 않는다


def art(title, source="연합뉴스", category="law", **kw):
    return {"title": title, "source": source, "category": category, "keyword": "법조", "link": f"https://x.kr/{title}",
            "published": "2026-12-30T05:00:00+09:00", **kw}


def titles(arts):
    return [a["title"] for a in arts]


# ---- 후보 상한 ----
def test_exempt_media_survives_the_cap_without_taking_a_slot():
    strong = art("대법원 법관 인사 발표")
    weak = art("환율 하락 마감")
    lawtimes = art("떠나는 후배에게 '90도 인사'", "법률신문")
    cfg = {**CFG, "candidate_limits": {"law": 1}, "candidate_limit_exempt_media": ["법률신문"]}
    dropped = []
    kept = D.dedupe([weak, lawtimes, strong], cfg, dropped)
    assert set(titles(kept)) == {strong["title"], lawtimes["title"]}  # 법률신문이 연합 기사의 자리를 뺏지 않는다
    assert titles(dropped) == [weak["title"]]


def test_without_exempt_media_every_outlet_is_capped():
    arts = [art("대법원 법관 인사 발표"), art("떠나는 후배에게 '90도 인사'", "법률신문")]
    cfg = {k: v for k, v in CFG.items() if k != "candidate_limit_exempt_media"}
    assert len(D.dedupe(arts, {**cfg, "candidate_limits": {"law": 1}})) == 1


def test_default_candidate_settings():
    assert CFG["candidate_limits"] == {"special_counsel": 55, "defense": 320, "law": 400, "rulings": 75, "commentary": 25}
    assert CFG["candidate_limit_exempt_media"] == ["법률신문"]


# ---- 매체 ----
def test_two_added_outlets_are_collected_by_name_and_by_domain():
    got = MediaResolver(CFG).apply([
        art("이름 표기 가", "로이슈"), art("이름 표기 나", "시대신문"),
        art("도메인 표기 가", "m.lawissue.co.kr"),
        art("네이버 원문 주소", "", link="https://www.sidae.com/article/2026122916300000000"),
    ])
    assert [a["source"] for a in got] == ["로이슈", "시대신문", "로이슈", "시대신문"]


# ---- 연말 결산 ----
def test_year_end_rule_keeps_law_times_roundups():
    rule3 = next(line for line in K._system({}).split("\n3. ")[1:]).split("\n4. ")[0]
    assert "연말 결산" in rule3
    exception = rule3.split("연말 결산", 1)[1]
    assert "법률신문" in exception and "탈락 사유가 아니다" in exception


def test_calendar_words_alone_do_not_make_two_titles_the_same_story():
    """12-30 실제 제목 — '2026년'이 겹친다는 이유로 1차에서 한 건으로 묶이면 위 예외가 적용될 기회가 없다."""
    arts = [art(t, "법률신문") for t in ("【오늘의 법조】 2026년 12월 29일", "2026년 10대 법조 뉴스", "2026년 10대 판결·결정")]
    assert set(titles(D.dedupe(arts, CFG))) == set(titles(arts))


def test_same_story_with_calendar_words_still_merges():
    a = art("군사법원법 개정안 국회 통과…2027년 7월 시행")
    b = art("국회, 군사법원법 손질…2027년 7월부터 개정안 적용", "KBS")
    assert len(D.dedupe([a, b], CFG)) == 1


def test_durations_still_count_as_shared_words():
    a = art("가사소송법 35년 만에 전면 손질")
    b = art("양육비 미지급 제재 강화한 가사소송법, 35년 묵은 틀 바꾼다", "KBS")
    assert len(D.dedupe([a, b], CFG)) == 1  # '35년'은 달력 표기가 아니라 사건의 내용이다


# ---- 고정 링크 ----
def _issue(sections, day=30, config=OPERATING):
    return F.format_newsletter(sections, config, datetime(2026, 12, day, 6, 30, tzinfo=KST))


def test_operating_issue_ends_special_counsel_with_the_trial_dashboard():
    lines = _issue({"special_counsel": [art("특검 162명 충원", category="special_counsel")]}).splitlines()
    at = lines.index("⭐ 특검 관련 군인 재판현황(내란, 해병, 2차종합) * 12. 30. 기준")
    assert lines[at + 1] == DASHBOARD
    assert lines.index("• 특검 162명 충원(연합)") < at < lines.index("2️⃣ 국방·군 법무 분야")


def test_dashboard_date_follows_the_issue_date():
    assert "* 12. 31. 기준" in _issue({}, day=31)


def test_judges_calendar_is_replaced_only_in_the_operating_issue():
    assert "판사회의 캘린더" not in _issue({"law_judiciary": [art("대법원 인사")]})
    default = _issue({"law_judiciary": [art("대법원 인사")]}, config=CFG)
    assert "판사회의 캘린더" in default and DASHBOARD not in default  # 불러 쓰는 실행에는 운영자의 페이지를 싣지 않는다


def test_telegram_split_never_separates_the_dashboard_title_from_its_link():
    text = _issue({"special_counsel": [art(f"특검 기사 {i}", category="special_counsel") for i in range(6)]})
    for limit in range(150, 420, 7):
        for chunk in deliver._split_text(text, limit):
            assert not chunk.rstrip().splitlines()[-1].startswith("⭐"), limit


def test_web_archive_links_the_dashboard():
    issue = B.parse_issue("2026-12-30", _issue({"special_counsel": [art("특검 162명 충원")]}))
    assert f'<span class="marker-pin">⭐</span> <a href="{DASHBOARD}"' in issue.body_html
