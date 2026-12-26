"""2차 동적 검색 — 그날 많이 보도된 사건의 핵심어로 한 번 더 검색해, 설정 키워드에 없는 관련 기사를 보탠다.

2026-12-19 사용자 지시("사전 설정된 키워드는 아니지만 관련된 기사를 추가로 반영"). 흐름:
  1) 1차 수집분을 로컬 중복 제거(dedupe)해 사건 묶음과 보도 매체 수(coverage)를 얻는다.
  2) coverage 상위 묶음의 대표 제목을 Gemini(gemini_model)에 보여, 국방·군 법무·법조 독자에게 중요한 그날의
     사건마다 짧은 검색어(2~4어절)와 카테고리를 받는다. 설정 키워드와 같은 검색어는 뺀다.
  3) 그 검색어로 구글 뉴스 RSS와(키가 있으면) 네이버 뉴스 검색을 1차와 같은 방식으로 돌려 기사를 보탠다.
     보탠 기사는 이후 단계(중복 제거·원문 수집·Gemini 필터·분류)를 1차 수집분과 똑같이 거친다.
GEMINI_API_KEY가 없거나 실패하면 아무것도 보태지 않는다(그레이스풀 스킵). config dynamic_search.enabled: false로 끈다.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import os
from datetime import datetime, timedelta, timezone

log = logging.getLogger(__name__)

_CATEGORIES = ("special_counsel", "defense", "law", "rulings")


def _ask_queries(titles: list[dict], existing: set[str], max_queries: int, config: dict) -> list[tuple[str, str]]:
    from google import genai

    prompt = (
        "다음은 오늘 수집된 국방·법무 뉴스 중 많은 매체가 보도한 사건의 대표 제목들이다(coverage=보도 매체 수).\n"
        "독자는 대한민국 군 법무관과 법조 종사자다. 이 독자에게 중요한 오늘의 사건마다, 네이버·구글 뉴스에서 그 "
        "사건의 관련 기사(후속·반응·분석)를 더 찾을 검색어를 하나씩 만들어라.\n"
        "- 검색어는 2~4어절의 고유한 사건 표현(인물·기관·사건명 조합, 예: '조작기소 특검', '조희대 탄핵').\n"
        "- '대통령', '검찰'처럼 넓은 일반어 하나만 쓰지 마라. 연예·스포츠·경제 시황 등 독자와 무관한 사건은 빼라.\n"
        f"- 아래 기존 키워드와 같은 검색어는 만들지 마라. 최대 {max_queries}개, 중요도 순.\n"
        f"- category는 {', '.join(_CATEGORIES)} 중 하나(특검·내란 재판=special_counsel, 군·안보=defense, "
        "법조·국회·정부·수사기관=law, 구체적 판결=rulings).\n\n"
        f"기존 키워드: {json.dumps(sorted(existing), ensure_ascii=False)}\n\n"
        f"대표 제목:\n{json.dumps(titles, ensure_ascii=False)}"
    )
    schema = {
        "type": "object",
        "properties": {
            "queries": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}, "category": {"type": "string", "enum": list(_CATEGORIES)}},
                    "required": ["query", "category"],
                },
            }
        },
        "required": ["queries"],
    }
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    response = client.models.generate_content(
        model=config.get("gemini_model", "gemini-3.5-flash"),
        contents=prompt,
        config={"response_mime_type": "application/json", "response_json_schema": schema},
    )
    result = json.loads(response.text)
    out: list[tuple[str, str]] = []
    seen = {k.replace(" ", "") for k in existing}
    for q in result.get("queries", []):
        query = str(q.get("query") or "").strip()
        cat = q.get("category")
        key = query.replace(" ", "")
        if not query or cat not in _CATEGORIES or key in seen or len(query) < 2:
            continue
        seen.add(key)
        out.append((query, cat))
        if len(out) >= max_queries:
            break
    return out


def expand(articles: list[dict], config: dict) -> list[dict]:
    """1차 수집분(articles)을 받아, 동적 검색어로 보탠 기사(매체 필터 적용)를 반환한다. 실패하면 []."""
    opts = config.get("dynamic_search") or {}
    if opts.get("enabled", True) is False:
        return []
    if not os.environ.get("GEMINI_API_KEY"):
        log.info("Gemini API 키 없음 — 2차 동적 검색 건너뜀")
        return []
    if importlib.util.find_spec("google.genai") is None:
        log.warning("google-genai 패키지 미설치 — 2차 동적 검색 건너뜀")
        return []

    from .collect import MediaResolver, _run_rss_jobs, _window_query
    from .dedupe import dedupe

    top_n = int(opts.get("top_clusters", 40))
    max_queries = int(opts.get("max_queries", 10))
    min_coverage = int(opts.get("min_coverage", 3))

    # 후보 상한 없이 사건 묶음만 얻는다(상한은 coverage 순 정렬 뒤 자르므로 상위 묶음은 같다)
    clusters = dedupe(list(articles), {**config, "candidate_limits": {}})
    clusters = [c for c in clusters if (c.get("coverage") or 1) >= min_coverage]
    clusters.sort(key=lambda c: -(c.get("coverage") or 1))
    titles = [{"title": c["title"], "coverage": c.get("coverage")} for c in clusters[:top_n]]
    if not titles:
        log.info("2차 동적 검색: 보도 매체 %d곳 이상 사건 없음 — 건너뜀", min_coverage)
        return []

    existing = {kw for kws in config["keywords"].values() for kw in kws}
    try:
        queries = _ask_queries(titles, existing, max_queries, config)
    except Exception as e:
        log.warning("2차 동적 검색어 생성 실패(건너뜀): %s", e)
        return []
    if not queries:
        log.info("2차 동적 검색: 생성된 검색어 없음")
        return []
    log.info("2차 동적 검색어 %d개: %s", len(queries), ", ".join(f"{q}({c})" for q, c in queries))

    now = datetime.now(timezone.utc)
    lookback = config.get("lookback_hours", 28)
    since = now - timedelta(hours=lookback)
    days = config.get("lookback_hours", 24)
    results, _ = _run_rss_jobs([(q, c, _window_query(q, days)) for q, c in queries], since, "2차 동적 검색")
    try:
        from .naver import collect_naver

        dyn_config = {**config, "keywords": {}}
        for q, c in queries:
            dyn_config["keywords"].setdefault(c, []).append(q)
        results = collect_naver(dyn_config, since) + results
    except Exception as e:  # 선택 연동 — 실패해도 구글 결과로 계속
        log.warning("2차 동적 검색 네이버 단계 실패(건너뜀): %s", e)
    n_raw = len(results)
    results = MediaResolver(config).apply(results)
    for a in results:
        a["dynamic_query"] = a.get("keyword")
    log.info("2차 동적 검색 수집: %d건 → 매체 필터 후 %d건", n_raw, len(results))
    return results
