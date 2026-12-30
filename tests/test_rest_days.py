"""쉬는 요일·날짜와 그에 따른 수집 범위 계산(src/rest_days.py)."""
from datetime import date, datetime, timedelta, timezone

import pytest

from src.rest_days import coverage_period, is_rest_day, rest_dates, rest_weekdays, skipped_days, window_days

KST = timezone(timedelta(hours=9))
WEEKEND = frozenset({5, 6})
FRI, SAT, SUN, MON, TUE = (date(2026, 12, d) for d in (25, 26, 27, 28, 29))


def test_no_setting_means_no_rest_days():
    assert rest_weekdays({}) == frozenset()
    assert rest_weekdays({"rest_weekdays": []}) == frozenset()


def test_weekend_setting_is_read_as_weekdays():
    assert rest_weekdays({"rest_weekdays": [5, 6]}) == WEEKEND


@pytest.mark.parametrize("bad", ["토일", 5, [7], [-1], [5.0], [True], ["5"], {"sat": 5}])
def test_malformed_setting_is_a_config_error(bad):
    with pytest.raises(RuntimeError, match="rest_weekdays"):
        rest_weekdays({"rest_weekdays": bad})


def test_resting_every_day_is_a_config_error():
    with pytest.raises(RuntimeError, match="rest_weekdays"):
        rest_weekdays({"rest_weekdays": [0, 1, 2, 3, 4, 5, 6]})


def test_monday_follows_two_skipped_days():
    assert skipped_days(MON, WEEKEND) == 2


def test_other_days_follow_none():
    assert skipped_days(TUE, WEEKEND) == 0
    assert skipped_days(FRI, WEEKEND) == 0
    assert skipped_days(SAT, WEEKEND) == 0  # 금요일은 발행일


def test_sunday_run_follows_skipped_saturday():
    assert skipped_days(SUN, WEEKEND) == 1


def test_without_rest_days_nothing_is_skipped():
    assert skipped_days(MON, frozenset()) == 0


def test_rest_day_that_was_published_ends_the_gap():
    """쉬는 날에 실제로 낸 호가 있으면 그날까지는 이미 다뤘다 — 그 뒤의 쉰 날만 합친다."""
    assert skipped_days(MON, WEEKEND, lambda d: d == SAT) == 1
    assert skipped_days(MON, WEEKEND, lambda d: d == SUN) == 0


def test_long_rest_run_is_counted_fully():
    assert skipped_days(date(2026, 12, 29), frozenset({4, 5, 6, 0})) == 4  # 금~월 쉬고 화요일


@pytest.mark.parametrize("hours,days", [(24, 1), (12, 1), (25, 2), (48, 2), (72, 3), (0, 1)])
def test_window_days_rounds_up(hours, days):
    assert window_days(hours) == days


def test_one_day_window_has_no_special_period():
    now = datetime(2026, 12, 28, 6, 20, tzinfo=KST)
    assert coverage_period(now, 24) is None


def test_longer_window_gives_start_and_today_in_kst():
    now = datetime(2026, 12, 28, 6, 20, tzinfo=KST)
    assert coverage_period(now, 72) == (FRI, MON)
    # UTC로 받은 시각도 KST 날짜로 센다 (UTC 12-27 21:20 = KST 12-28 06:20)
    assert coverage_period(datetime(2026, 12, 27, 21, 20, tzinfo=timezone.utc), 72) == (FRI, MON)


NEW_YEAR = date(2027, 1, 1)  # 금요일
JAN_MON = date(2027, 1, 4)


def test_no_date_setting_means_no_rest_dates():
    assert rest_dates({}) == frozenset()
    assert rest_dates({"rest_dates": []}) == frozenset()


def test_rest_dates_accept_strings_and_yaml_dates():
    # YAML에서 따옴표 없는 날짜는 date 객체로 읽힌다 — 두 형태 모두 받는다.
    assert rest_dates({"rest_dates": ["2027-01-01", date(2027, 5, 5)]}) == frozenset({NEW_YEAR, date(2027, 5, 5)})


@pytest.mark.parametrize("bad", ["2027-01-01", 20270101, ["2027/01/01"], ["2027-13-01"], [20270101], [None],
                                 [datetime(2027, 1, 1, tzinfo=KST)]])
def test_malformed_rest_dates_are_a_config_error(bad):
    with pytest.raises(RuntimeError, match="rest_dates"):
        rest_dates({"rest_dates": bad})


def test_new_year_is_a_rest_day_by_date_not_weekday():
    assert NEW_YEAR.weekday() == 4  # 금요일 — 주말 설정만으로는 쉬지 않는다
    assert is_rest_day(NEW_YEAR, WEEKEND, frozenset({NEW_YEAR}))
    assert not is_rest_day(NEW_YEAR, WEEKEND)


def test_monday_after_new_year_and_weekend_follows_three_skipped_days():
    assert skipped_days(JAN_MON, WEEKEND, dates=frozenset({NEW_YEAR})) == 3
    # 신정에 실제로 낸 호가 있으면 그날까지는 이미 다뤘다 — 주말 몫만 합친다.
    assert skipped_days(JAN_MON, WEEKEND, lambda d: d == NEW_YEAR, frozenset({NEW_YEAR})) == 2
