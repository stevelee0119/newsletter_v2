"""쉬는 요일·날짜와 그에 따른 수집 범위 (2026-12-26·27 사용자 지시).

쉬는 요일(config rest_weekdays, 0=월 … 6=일)과 쉬는 날짜(config rest_dates, YYYY-MM-DD)에는 뉴스레터를
만들지도 보내지도 않는다. 대신 쉰 다음 첫 호가 쉬어서 내지 않은 날들의 수집 범위까지 맡는다 — 토·일을
쉬면 월요일 호는 금요일 아침부터 월요일 아침까지를 다룬다. 설정이 없거나 비어 있으면 매일 낸다(이전과 동일).
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Callable

KST = timezone(timedelta(hours=9))


def rest_weekdays(config: dict) -> frozenset[int]:
    """쉬는 요일 집합. 형식이 틀리면 조용히 매일 내지 않고 설정 오류로 멈춘다."""
    value = config.get("rest_weekdays")
    if value is None:
        return frozenset()
    if not isinstance(value, (list, tuple)) or any(
        isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 6 for v in value
    ):
        raise RuntimeError(f"rest_weekdays는 0(월)~6(일)의 정수 목록이어야 합니다: {value!r}")
    days = frozenset(value)
    if len(days) == 7:
        raise RuntimeError("rest_weekdays가 모든 요일을 쉬는 날로 지정했습니다 — 발행할 요일이 없습니다")
    return days


def rest_dates(config: dict) -> frozenset[date]:
    """쉬는 날짜 집합. 형식이 틀리면 조용히 매일 내지 않고 설정 오류로 멈춘다.

    YAML에서 따옴표 없는 2027-01-01은 날짜 객체로 읽히므로, 날짜 객체와 YYYY-MM-DD 문자열을 모두 받는다.
    """
    value = config.get("rest_dates")
    if value is None:
        return frozenset()
    if not isinstance(value, (list, tuple)):
        raise RuntimeError(f"rest_dates는 YYYY-MM-DD 날짜 목록이어야 합니다: {value!r}")
    days = set()
    for item in value:
        if isinstance(item, datetime):
            raise RuntimeError(f"rest_dates는 YYYY-MM-DD 날짜 목록이어야 합니다: {value!r}")
        if isinstance(item, date):
            days.add(item)
            continue
        if isinstance(item, str):
            try:
                days.add(date.fromisoformat(item))
                continue
            except ValueError:
                pass
        raise RuntimeError(f"rest_dates는 YYYY-MM-DD 날짜 목록이어야 합니다: {value!r}")
    return frozenset(days)


def is_rest_day(day: date, weekdays: frozenset[int], dates: frozenset[date] = frozenset()) -> bool:
    """그날이 쉬는 요일이거나 쉬는 날짜인지."""
    return day.weekday() in weekdays or day in dates


def skipped_days(
    today: date,
    rest: frozenset[int],
    has_issue: Callable[[date], bool] = lambda d: False,
    dates: frozenset[date] = frozenset(),
) -> int:
    """today 바로 앞에 이어진 '쉬어서 내지 않은 날'의 수.

    쉬는 요일이거나 쉬는 날짜이면서 그날 발송본이 없는 날만 센다 — 쉬는 날에 따로 낸 호가 있으면
    그날까지는 이미 다뤘다.
    """
    n = 0
    day = today - timedelta(days=1)
    while n < 6 and is_rest_day(day, rest, dates) and not has_issue(day):
        n += 1
        day -= timedelta(days=1)
    return n


def window_days(lookback_hours: float) -> int:
    """수집 범위가 걸치는 일수(24시간 단위로 올림, 최소 1)."""
    return max(1, math.ceil(float(lookback_hours) / 24))


def coverage_period(now: datetime, lookback_hours: float) -> tuple[date, date] | None:
    """수집 범위가 하루를 넘으면 (시작일, 오늘) KST 날짜, 아니면 None.

    LLM 지시문의 '오늘·전날' 기준을 실제 수집 기간으로 바꿀 때 쓴다. None이면 지시문은 이전 문구 그대로다.
    """
    if window_days(lookback_hours) < 2:
        return None
    start = now - timedelta(hours=float(lookback_hours))
    return start.astimezone(KST).date(), now.astimezone(KST).date()
