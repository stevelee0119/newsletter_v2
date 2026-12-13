"""임시 시험 스크립트(PR 병합 전 삭제): 발송 없이 1면 수집 경로를 점검한다."""
import logging
from src.frontpage import fetch_one, _get, _first_a1, _NEW_A1_RE, _NEW_ITEM_RE, DEFAULT_PAPERS
logging.basicConfig(level=logging.WARNING)
print("### 2순위(신형 페이지) 파서 단독 점검 — 오늘")
from datetime import datetime, timedelta, timezone
ymd = datetime.now(timezone(timedelta(hours=9))).strftime("%Y%m%d")
for p in DEFAULT_PAPERS:
    got = _first_a1(_get(f"https://media.naver.com/press/{p['oid']}/newspaper?date={ymd}", 10), _NEW_A1_RE, _NEW_ITEM_RE)
    print(f"  {p['name']}: {got}")
print("### 일요일(20261213) 지면 없음 처리")
for p in DEFAULT_PAPERS[:3]:
    print(f"  {p['name']}: {fetch_one(p['oid'], '20261213')}")
