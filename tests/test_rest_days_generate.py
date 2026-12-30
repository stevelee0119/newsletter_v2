"""생성 흐름(generate)에서 쉬는 요일·날짜 건너뛰기와, 쉰 다음 첫 호의 수집 범위 — 가짜 단계로 돌린다."""
from datetime import datetime, timedelta, timezone

import pytest

from src import main as M
from src.classify import SECTION_KEYS

KST = timezone(timedelta(hours=9))
WEEKEND = {"rest_weekdays": [5, 6]}
NEW_YEAR_REST = {"rest_weekdays": [5, 6], "rest_dates": ["2027-01-01"]}
NEW_YEAR = datetime(2027, 1, 1, 6, 20, tzinfo=KST)
JAN_MON = datetime(2027, 1, 4, 6, 20, tzinfo=KST)
SAT = datetime(2026, 12, 26, 6, 20, tzinfo=KST)
SUN = datetime(2026, 12, 27, 6, 20, tzinfo=KST)
MON = datetime(2026, 12, 28, 6, 20, tzinfo=KST)
TUE = datetime(2026, 12, 29, 6, 20, tzinfo=KST)


def _run(monkeypatch, tmp_path, now, config, issues=()):
    """generate()를 가짜 단계로 돌려 (반환값, 각 단계가 본 수집 범위 기록)을 돌려준다."""
    archive = tmp_path / "newsletters"
    archive.mkdir(exist_ok=True)
    for name in issues:
        (archive / f"{name}.md").write_text("• 지난 기사\nhttps://example.invalid/old\n", encoding="utf-8")
    monkeypatch.setattr(M, "ARCHIVE_DIR", archive)
    monkeypatch.setattr(M, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(M, "_now", lambda: now)
    seen = {}
    article = {"title": "defense_general-0", "link": "https://example.invalid/a", "source": "매체",
               "keyword": "군사법원", "category": "defense"}

    def collect(cfg):
        seen["collect"] = cfg.get("lookback_hours")
        return [dict(article)]

    def experts(cfg, since):
        seen["experts_since"] = since
        return []

    def freshness(arts, lookback_hours, **k):
        seen.setdefault("freshness", set()).add(lookback_hours)
        return arts

    def schedules(cfg, when):
        seen["schedules"] = cfg.get("lookback_hours")
        return []

    def recent(today_name, days):
        seen["recent_days"] = days
        return []

    def fake_classify(candidates, config, stats=None, recent_titles=None):
        seen["classify"] = config.get("lookback_hours")
        sections = {key: [] for key in SECTION_KEYS}
        sections["defense_general"] = list(candidates)
        return sections

    monkeypatch.setattr(M, "_load_config", lambda: {"classify_provider": "anthropic", "lookback_hours": 24, **config})
    monkeypatch.setattr(M, "collect_all", collect)
    monkeypatch.setattr(M, "expand_dynamic", lambda articles, config, *a, **k: [])
    monkeypatch.setattr(M, "dedupe", lambda arts, config, over_limit, merged: list(arts))
    monkeypatch.setattr(M, "fetch_expert_posts", experts)
    monkeypatch.setattr(M, "resolve_links", lambda articles, **k: None)
    monkeypatch.setattr(M, "filter_previously_sent", lambda arts, *a, **k: arts)
    monkeypatch.setattr(M, "filter_resolved_freshness", freshness)
    monkeypatch.setattr(M, "gemini_content_dedupe", lambda candidates, config: candidates)
    monkeypatch.setattr(M, "final_duplicate_check", lambda sections, config: sections)
    monkeypatch.setattr(M, "audit_pool", lambda arts, config: [])
    monkeypatch.setattr(M, "find_uncovered", lambda *a, **k: [])
    monkeypatch.setattr(M, "fetch_schedules", schedules)
    monkeypatch.setattr(M, "_recent_titles", recent)
    monkeypatch.setattr(M, "classify", fake_classify)
    return M.generate(force=True), seen


def test_rest_day_makes_no_newsletter(monkeypatch, tmp_path):
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    made, seen = _run(monkeypatch, tmp_path, SAT, WEEKEND)
    assert made is False
    assert seen == {}  # 수집을 시작하지 않는다
    assert not (tmp_path / "newsletters" / "2026-12-26.md").exists()
    assert not (tmp_path / "out" / "newsletter.txt").exists()  # 발송 단계가 보낼 것이 없다


def test_rest_day_is_skipped_even_when_forced_by_env(monkeypatch, tmp_path):
    """매일 들어오는 수동 실행은 force 기본값이 true다 — 그래도 쉬는 날은 건너뛴다."""
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    monkeypatch.setenv("FORCE_GENERATE", "true")
    made, seen = _run(monkeypatch, tmp_path, SUN, WEEKEND)
    assert made is False and seen == {}


def test_rest_day_can_be_run_on_request(monkeypatch, tmp_path):
    monkeypatch.setenv("RUN_ON_REST_DAY", "true")
    made, seen = _run(monkeypatch, tmp_path, SAT, WEEKEND)
    assert made is True
    assert (tmp_path / "newsletters" / "2026-12-26.md").exists()
    assert seen["collect"] == 24  # 금요일은 발행일이라 합칠 날이 없다


def test_every_day_publishes_without_the_setting(monkeypatch, tmp_path):
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    made, seen = _run(monkeypatch, tmp_path, SAT, {})
    assert made is True
    assert seen["collect"] == 24 and seen["recent_days"] == 2


def test_monday_covers_friday_morning_to_monday_morning(monkeypatch, tmp_path):
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    made, seen = _run(monkeypatch, tmp_path, MON, WEEKEND, issues=["2026-12-25"])
    assert made is True
    assert seen["collect"] == 72                      # 수집(구글·네이버·2차 검색)
    assert seen["experts_since"] == MON - timedelta(hours=72)   # 금요일 06:20부터
    assert seen["freshness"] == {72}                  # 발행일 재검증
    assert seen["classify"] == 72                     # 분류 지시문의 기간
    assert seen["recent_days"] == 4                   # 재보도 판단에 목·금 발송본까지 본다


def test_monday_keeps_schedule_search_on_one_day(monkeypatch, tmp_path):
    """'오늘의 주요 일정'은 오늘 날짜 기사만 찾는다 — 쉰 날만큼 넓히지 않는다."""
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    _, seen = _run(monkeypatch, tmp_path, MON, WEEKEND)
    assert seen["schedules"] == 24


def test_monday_after_a_published_saturday_adds_only_sunday(monkeypatch, tmp_path):
    """토요일에 이미 호를 냈으면(전환 첫 주, 수동 발행) 그 뒤의 일요일 몫만 합친다."""
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    _, seen = _run(monkeypatch, tmp_path, MON, WEEKEND, issues=["2026-12-26"])
    assert seen["collect"] == 48 and seen["recent_days"] == 3


def test_tuesday_is_an_ordinary_day(monkeypatch, tmp_path):
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    _, seen = _run(monkeypatch, tmp_path, TUE, WEEKEND, issues=["2026-12-28"])
    assert seen["collect"] == 24 and seen["freshness"] == {24} and seen["recent_days"] == 2


def test_bad_rest_setting_stops_before_collection(monkeypatch, tmp_path):
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    with pytest.raises(RuntimeError, match="rest_weekdays"):
        _run(monkeypatch, tmp_path, MON, {"rest_weekdays": "주말"})


def test_run_says_which_period_it_covers(monkeypatch, tmp_path, caplog):
    """첫 월요일 호를 로그로 확인할 수 있게 실제 수집 기간(시작~끝, KST)을 남긴다."""
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    with caplog.at_level("INFO"):
        _run(monkeypatch, tmp_path, MON, WEEKEND, issues=["2026-12-25"])
    assert "수집 기간: 2026-12-25 06:20 ~ 2026-12-28 06:20 (KST, 72시간)" in caplog.text


def test_hand_run_on_a_rest_day_warns_about_the_gap(monkeypatch, tmp_path, caplog):
    """수집 기간은 실행 시각에서 거꾸로 센다 — 쉬는 날 오후에 손으로 내면 그 앞(금요일 아침분)은 어느 호에도 실리지 않는다."""
    monkeypatch.setenv("RUN_ON_REST_DAY", "true")
    sunday_afternoon = datetime(2026, 12, 27, 15, 0, tzinfo=KST)
    with caplog.at_level("INFO"):
        _run(monkeypatch, tmp_path, sunday_afternoon, WEEKEND, issues=["2026-12-25"])
    assert "수집 기간: 2026-12-25 15:00 ~ 2026-12-27 15:00 (KST, 48시간)" in caplog.text
    warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert any("쉬는 날 수동 발행" in m and "2026-12-25 15:00" in m for m in warnings)


def test_ordinary_run_has_no_rest_day_warning(monkeypatch, tmp_path, caplog):
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    with caplog.at_level("INFO"):
        _run(monkeypatch, tmp_path, MON, WEEKEND, issues=["2026-12-25"])
    assert "쉬는 날 수동 발행" not in caplog.text


def test_new_year_rest_date_makes_no_newsletter(monkeypatch, tmp_path):
    """2027-01-01은 금요일이라 주말 설정만으로는 발행된다 — 날짜 휴무로 쉬어야 한다."""
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    monkeypatch.setenv("FORCE_GENERATE", "true")
    made, seen = _run(monkeypatch, tmp_path, NEW_YEAR, NEW_YEAR_REST, issues=["2026-12-31"])
    assert made is False and seen == {}
    assert not (tmp_path / "newsletters" / "2027-01-01.md").exists()


def test_monday_after_new_year_covers_four_days(monkeypatch, tmp_path):
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    made, seen = _run(monkeypatch, tmp_path, JAN_MON, NEW_YEAR_REST, issues=["2026-12-31"])
    assert made is True
    assert seen["collect"] == 96  # 12월 31일 아침 ~ 1월 4일 아침
    assert seen["experts_since"] == JAN_MON - timedelta(hours=96)
    assert seen["freshness"] == {96} and seen["classify"] == 96
    assert seen["schedules"] == 24  # 일정 검색은 오늘만


def test_bad_rest_dates_stop_before_collection(monkeypatch, tmp_path):
    monkeypatch.delenv("RUN_ON_REST_DAY", raising=False)
    with pytest.raises(RuntimeError, match="rest_dates"):
        _run(monkeypatch, tmp_path, JAN_MON, {"rest_dates": ["2027/01/01"]})
