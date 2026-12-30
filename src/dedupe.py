"""1차(로컬) 중복 제거 — URL 정규화 + 제목 유사도 클러스터링.

LLM 호출 전에 후보 수를 줄여 토큰·시간을 절약한다.

같은 사건을 다룬 기사라도 언론사마다 제목을 크게 다르게 쓰는 경우(인용구,
관점, 부가 설명 차이)가 많아 문자열 편집거리 기반 유사도(token_set_ratio)만
으로는 놓치는 중복이 많다. 이를 보완하기 위해 두 가지 보조 신호를 함께
사용한다:
1) 핵심 명사(2글자 이상 어절) 겹침 비율(overlap coefficient) — 전체적으로
   제목이 비슷한 경우를 잡는다.
2) 특이 공유 어절(distinctive shared token) — "림팩", "윤한홍"처럼 이번
   배치 전체에서 드물게만 등장하는(문서빈도가 낮은) 단어를 두 제목이 공유
   하면, 나머지 표현이 크게 달라 전체 겹침 비율은 낮더라도 같은 사건일
   가능성이 매우 높다고 판단한다("특검", "조사"처럼 흔한 단어는 문서빈도가
   높아 이 신호에 기여하지 않는다).

기사가 어떤 키워드로 수집됐는지(category)는 중복 판단과 무관하다 — 같은
사건이 서로 다른 키워드(예: "특검"과 "대통령")로 각각 수집될 수 있으므로,
유사도 비교는 카테고리와 무관하게 전체 기사 대상으로 수행한다. category는
이후 후보 상한(candidate_limits) 적용에만 사용한다.
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
import re
from datetime import datetime, timedelta, timezone

from rapidfuzz import fuzz

from .rest_days import coverage_period, window_days

log = logging.getLogger(__name__)

_BRACKET_RE = re.compile(r"[\[\(【〈<「](단독|속보|종합|영상|포토|사진|르포|인터뷰|기획|현장)[^\]\)】〉>」]*[\]\)】〉>」]")
_PUNCT_RE = re.compile(r"[^\w가-힣 ]")
_EXCLUSIVE_RE = re.compile(r"[\[\(【〈<「]\s*단독")
# 속보·사진·영상 표기 기사는 같은 사건의 대표로 고르지 않는다(본문이 짧거나 없음)
_FLASH_RE = re.compile(r"[\[\(【〈<「]\s*(속보|포토|사진|영상|현장영상|[^\]]{0,6}Pic)\s*[\]\)】〉>」]", re.I)


def normalize_title(title: str) -> str:
    t = _BRACKET_RE.sub(" ", title)
    t = _PUNCT_RE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip().lower()


# 연도·월은 같은 사건의 근거가 아니다. 두 제목이 겹치는 어절을 셀 때 뺀다 — '2026년 10대 법조 뉴스'와 '2026년 10대
# 판결·결정'이 '2026년' 때문에 한 건으로 묶였다(2026-12-30). '35년 만에' 같은 기간은 사건의 내용이라 그대로 센다.
_CALENDAR_RE = re.compile(r"(19|20)\d{2}년|\d{1,2}월")


def _significant_tokens(norm_title: str) -> set[str]:
    """2글자 이상 어절만 추출 (조사·단음절 어미 등 노이즈 제거)."""
    return {w for w in norm_title.split() if len(w) >= 2}


def _document_frequency(token_sets: list[set[str]]) -> dict[str, int]:
    df: dict[str, int] = {}
    for tokens in token_sets:
        for t in tokens:
            df[t] = df.get(t, 0) + 1
    return df


def _has_distinctive_shared_token(
    tokens_a: set[str], tokens_b: set[str], df: dict[str, int], n_docs: int, min_idf: float,
    max_df: int | None = None,
) -> bool:
    """두 제목이 이번 배치에서 드문(고유한) 단어를 공유하는지 판단.

    "특검", "조사"처럼 배치 전체에 흔한 단어는 문서빈도(df)가 높아 idf가
    낮으므로 신호에 기여하지 않고, "림팩", "윤한홍"처럼 소수 기사에만
    등장하는 단어는 idf가 높아 하나만 공유해도 같은 사건 신호로 취급한다.
    """
    if max_df is not None and max_df <= 0:
        return False
    for t in tokens_a & tokens_b:
        if max_df is not None and df.get(t, 1) > max_df:
            continue
        idf = math.log((n_docs + 1) / (df.get(t, 1) + 1))
        if idf >= min_idf:
            return True
    return False


def _is_similar(
    norm_a: str,
    tokens_a: set[str],
    norm_b: str,
    tokens_b: set[str],
    threshold: float,
    overlap_threshold: float,
    min_shared_tokens: int,
    df: dict[str, int],
    n_docs: int,
    distinctive_idf: float,
    distinctive_max_df: int | None = None,
) -> bool:
    """두 제목이 같은 사건을 다루는지 판단 (편집거리 유사도 OR 핵심어 겹침 OR 특이 공유 어절).
    진행 단계가 서로 다른 제목은 묶지 않는다."""
    if _different_stage(norm_a, norm_b):
        return False
    if fuzz.token_set_ratio(norm_a, norm_b) >= threshold:
        return True
    if not tokens_a or not tokens_b:
        return False
    shared = {t for t in tokens_a & tokens_b if not _CALENDAR_RE.fullmatch(t)}
    if len(shared) >= min_shared_tokens:
        overlap = len(shared) / min(len(tokens_a), len(tokens_b)) * 100
        if overlap >= overlap_threshold:
            return True
    return _has_distinctive_shared_token(tokens_a, tokens_b, df, n_docs, distinctive_idf, distinctive_max_df)


# 같은 사안의 진행 단계. 두 제목의 단계가 서로 다르면 제목이 비슷해도 묶지 않는다 — 묶으면 매체 순위로 대표를
# 고르므로 앞 단계 기사가 남고 최신 소식이 사라진다(2026-12-22: '합참의장 청문보고서 채택'이 '임명안 재가'를 흡수).
_STAGES = {
    "채택": re.compile(r"채택"),
    "임명": re.compile(r"재가|임명|취임"),
    "기소": re.compile(r"기소"),
    "구형": re.compile(r"구형"),
    "선고": re.compile(r"선고|파기환송"),
}


def _different_stage(title_a: str, title_b: str) -> bool:
    a, b = ({k for k, p in _STAGES.items() if p.search(t)} for t in (title_a, title_b))
    return bool(a and b and not a & b)


def _media_rank(source: str, rank_list: list[str]) -> int:
    try:
        return rank_list.index(source)
    except ValueError:
        return len(rank_list)


def _detail_score(article: dict) -> int:
    return (
        len(article.get("title", ""))
        + len(article.get("description", ""))
        + len(article.get("full_text") or "")
    )


def _priority_score(article: dict, config: dict) -> int:
    """후보 상한 적용 순서 점수 = 보도 매체 수 + 단독 3 + 제목의 분야 어휘 수(최대 3) + 보조 매체 2.

    네이버 본문 검색으로 들어온 무관 기사(부고·환율 등)와 조간 단독성 기사는 모두 매체 수가 1이라,
    매체 수만 보면 매체 순위로 갈려 군 관련 기사가 상한 밖으로 밀렸다(2026-12-22 해병 1사단 작전권 기사).
    """
    title = article["title"]
    terms = {
        *((config.get("keywords") or {}).get(article["category"]) or []),
        *((config.get("priority_title_terms") or {}).get(article["category"]) or []),
    }
    return (
        article["coverage"]
        + (3 if _EXCLUSIVE_RE.search(title) else 0)
        + min(3, sum(t in title for t in terms))
        # 보조 매체는 수집 때 이미 군 관련 제목만 통과했고 매체 순위가 맨 뒤라 가산이 없으면 늘 밀린다
        + (2 if article["source"] in (config.get("supplement_media") or []) else 0)
    )


# 수집 범위가 하루를 넘는 호(쉰 다음 첫 호)에서, 발행 시각이 이만큼 넘게 떨어진 기사는 1단계에서 묶지 않는다.
# 매일 냈다면 서로 다른 호의 후보였을 기사다. 묶으면 매체 순위로 대표를 고르므로 금요일의 '영장 청구'가 일요일의
# '영장 기각'을 흡수해 결과 기사가 사라진다(_STAGES가 막는 것과 같은 문제가 사흘치에서는 모든 사건에 생긴다).
# 묶지 않고 남기면 2단계(latest_stage_ids)와 3단계 규칙 2('진행 단계가 가장 나중인 쪽')가 고른다.
_SAME_ISSUE_HOURS = 24


def _published_at(article: dict) -> datetime | None:
    try:
        when = datetime.fromisoformat(article.get("published") or "")
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone(timedelta(hours=9)))


def _far_apart(a: datetime | None, b: datetime | None) -> bool:
    return a is not None and b is not None and abs(a - b) > timedelta(hours=_SAME_ISSUE_HOURS)


def dedupe(
    articles: list[dict], config: dict, over_limit: list[dict] | None = None, merged: list[dict] | None = None
) -> list[dict]:
    """중복 제거 후 카테고리별 상한을 적용한 후보 목록 반환.

    over_limit을 넘기면 상한에서 잘린 기사를, merged를 넘기면 다른 대표에 묶인 기사(merged_into = 대표 제목)를 채운다.
    """
    rank_list = config.get("media_rank") or []
    threshold = config.get("dedupe_threshold", 82)
    overlap_threshold = config.get("dedupe_overlap_threshold", 40)
    min_shared_tokens = config.get("dedupe_min_shared_tokens", 2)
    distinctive_idf = config.get("dedupe_distinctive_idf", 3.0)
    distinctive_max_df = config.get("dedupe_distinctive_max_df")

    # 1) 동일 URL / 동일 (제목, 언론사) 제거 — 키워드가 달라 중복 수집된 경우
    seen: dict[tuple, dict] = {}
    for a in articles:
        key = (a["source"], normalize_title(a["title"]))
        if key not in seen:
            seen[key] = a
    unique = list(seen.values())

    # 2) 언론사 순위 → 상세도 순으로 정렬 후 그리디 클러스터링 (카테고리 무관)
    unique.sort(key=lambda a: (bool(_FLASH_RE.search(a["title"])), _media_rank(a["source"], rank_list), -_detail_score(a)))

    # 배치 전체 기준 문서빈도 — 특이 공유 어절 판단에 사용(대표 선정 여부와 무관하게 고정)
    all_tokens = [_significant_tokens(normalize_title(a["title"])) for a in unique]
    df = _document_frequency(all_tokens)
    n_docs = len(unique)

    # 수집 범위가 하루 이내면 발행 시각을 보지 않는다(이전과 같은 묶음).
    long_window = window_days(config.get("lookback_hours", 24)) > 1
    representatives: list[dict] = []
    norm_cache: list[str] = []
    tokens_cache: list[set[str]] = []
    time_cache: list[datetime | None] = []
    cluster_sources: list[set[str]] = []
    for a, tokens in zip(unique, all_tokens):
        norm = normalize_title(a["title"])
        when = _published_at(a) if long_window else None
        hit = next(
            (
                i for i, (rep_norm, rep_tokens, rep_when) in enumerate(zip(norm_cache, tokens_cache, time_cache))
                if not _far_apart(when, rep_when) and _is_similar(
                    norm, tokens, rep_norm, rep_tokens,
                    threshold, overlap_threshold, min_shared_tokens, df, n_docs, distinctive_idf,
                    distinctive_max_df,
                )
            ),
            None,
        )
        if hit is None:
            representatives.append(a)
            norm_cache.append(norm)
            tokens_cache.append(tokens)
            time_cache.append(when)
            cluster_sources.append({a["source"]})
        else:
            cluster_sources[hit].add(a["source"])
            if merged is not None:
                a["merged_into"] = representatives[hit]["title"]
                merged.append(a)

    # 보도 매체 수(coverage) — 같은 사건을 다룬 매체가 많을수록 중요한 사건이라는 신호.
    # 후보 상한을 적용할 때 우선순위로 쓰고(_priority_score), 3단계 분류에도 참고값으로 넘긴다.
    for a, srcs in zip(representatives, cluster_sources):
        a["coverage"] = len(srcs)
    ordered = sorted(
        representatives,
        key=lambda a: (-_priority_score(a, config), _media_rank(a["source"], rank_list)),
    )

    # 3) 카테고리별 후보 상한 적용 (대표 기사가 최종 배정된 category 기준, 보도 매체 수 많은 순)
    # 상한 예외 매체는 늘 통과시키고 자리 수에도 넣지 않는다 — 단독 기획·해설이 많은 전문지는 보도 매체 수가 1이라 순위로는 늘 밀린다
    limits = config.get("candidate_limits") or {}
    exempt = set(config.get("candidate_limit_exempt_media") or [])
    counts: dict[str, int] = {}
    capped: list[dict] = []
    for a in ordered:
        if a["source"] in exempt:
            capped.append(a)
            continue
        cat = a["category"]
        limit = limits.get(cat, 999)
        if counts.get(cat, 0) < limit:
            capped.append(a)
            counts[cat] = counts.get(cat, 0) + 1
        elif over_limit is not None:
            over_limit.append(a)

    log.info(
        "중복 제거: %d건 -> 고유 %d건 -> 클러스터 대표 %d건 -> 후보 %d건",
        len(articles), len(unique), len(representatives), len(capped),
    )
    return capped


CONTENT_EXCERPT_CHARS = 500  # Gemini/Claude에 넘길 본문 발췌 길이(비용 통제 — 기사 서두에 핵심 정보가 몰려있는
# 국내 뉴스 작성 관행(역피라미드 구조)상 500자로도 중복·과거 기사 판단에 충분한 신호가 됨)


# 2단계 필터의 출력 한도(사고 + 답변). Gemini 4 계열은 적지 않으면 65,536토큰에서 끊긴다 — 후보 650건 안팎에서 이미
# 5만2천~6만1천을 썼고, 672건이던 2026-12-23호는 빈 응답이 와 2단계가 건너뛰어졌다. 65,536보다 크게 적으면 라이브러리가
# 끊긴 응답을 이어 받는다. 쓴 만큼만 과금된다. 이전 세대 모델은 이 한도가 확인되지 않아 보내지 않는다.
_STAGE2_MAX_OUTPUT_TOKENS = 131_072
_LONG_OUTPUT_MODELS = ("gemini-4-", "gemini-helium")


def _content_excerpt(article: dict) -> str:
    """본문 전체(full_text)가 있으면 그걸, 없으면 RSS 요약(description)을 발췌."""
    text = article.get("full_text") or article.get("description") or ""
    return text[:CONTENT_EXCERPT_CHARS]


def _published_hint(a: dict) -> str | None:
    """LLM 참고용 원문 발행 시점(시각 > 날짜 순, 없으면 None)."""
    dt = a.get("page_published")
    if dt is not None:
        return dt.astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
    d = a.get("page_published_date")
    if d is not None:
        return d.isoformat()
    if a.get("naver_published"):
        return a["naver_published"][:16].replace("T", " ")
    return None


def _group_order(group: list[int], articles: list[dict], latest: set[int], rank_list: list[str]) -> list[int]:
    """중복 묶음에서 남길 순서 — 최신 단계 기사, 매체 순위, 상세도 순."""
    return sorted(
        group,
        key=lambda i: (i not in latest, _media_rank(articles[i]["source"], rank_list), -_detail_score(articles[i])),
    )


def _now() -> datetime:
    return datetime.now(timezone(timedelta(hours=9)))


def _content_filter_prompt(payload: list[dict], now: datetime, period=None) -> str:
    """2단계 필터 지시문. period(수집 범위가 하루를 넘는 호의 (시작일, 오늘))가 없으면 이전 문구 그대로다.

    쉰 다음 첫 호는 며칠 치를 한꺼번에 다룬다 — '오늘·전날보다 앞이면 과거 기사'라는 기준을 그대로 두면 그 앞 날짜에
    처음 보도된 기사가 모두 빠지므로 실제 수집 기간으로 바꿔 준다.
    """
    today = now.strftime("%Y-%m-%d")
    if period:
        since = period[0].isoformat()
        scope = f"이번 호의 수집 기간은 {since}부터 오늘까지다(하루를 넘는다). 다음은 이 기간에 수집된"
        new_fact, earlier, cutoff, followup = "수집 기간에 새로 발생/발표된", "그 전에 이미", f"{since}보다", "수집 기간에 발표된"
    else:
        scope = "다음은 오늘 수집된"
        new_fact, earlier, cutoff, followup = "오늘 새로 발생/발표된", "이미 며칠 전에", "오늘·전날보다", "오늘 발표된"
    return (
        f"오늘(KST)은 {today}이다. {scope} 국방·법무 뉴스 기사 후보 목록이다"
        "(id, 제목, 원문 발행 시점 published(없으면 null), 본문 발췌).\n\n"
        "[작업 1] 중복 묶기: 제목이 서로 크게 다르더라도 본문 내용상 실제로는 같은 "
        "사건·발표·판결을 다루는 기사들을 찾아 id로 그룹화하라. 단순히 같은 주제 "
        "범주(예: 둘 다 '특검' 관련)라는 이유만으로 묶지 말고, 같은 특정 사건을 "
        "다루는 경우에만 묶는다. 한 묶음 안에서 사안의 진행 단계가 다르면(예: 청문보고서 채택 → 임명 재가, "
        "구형 → 선고) 가장 나중 단계까지 담은 기사들의 id를 latest_stage_ids에 넣어라. 단계가 모두 같은 묶음은 "
        "넣지 않는다.\n\n"
        f"[작업 2] 과거 기사 판단: 본문 내용상 {new_fact} 사실이 아니라, "
        f"{earlier} 일어난 사건을 새로운 진전 없이 재정리·재보도하는 기사라면 "
        f"id를 stale_ids에 넣어라. published가 {cutoff} 앞이면 stale_ids에 넣는다. 그 밖의 판단 근거는 본문에 명시된 구체적 날짜·시점 표현"
        "(예: '지난 O일', '앞서 O일')이지, 단순히 배경 설명으로 과거를 언급하는 "
        f"것만으로는 과거 기사로 보지 않는다. {followup} 후속 진전·반응·분석 기사는 "
        "과거 기사가 아니다. 애매하면 stale_ids에 넣지 말고 남겨라(과탈락 방지).\n\n"
        f"기사 목록:\n{json.dumps(payload, ensure_ascii=False)}"
    )


def gemini_content_dedupe(articles: list[dict], config: dict, stats: dict | None = None) -> list[dict]:
    """2단계 필터 — Gemini로 본문 전체를 분석해 (1) 같은 사건 기사 병합, (2) 과거 기사 제외.

    1단계(dedupe)는 제목 유사도 기반이라 표현이 크게 다른 동일 사건 기사를
    놓칠 수 있다. 이 단계는 원문 본문 전체(resolve_links가 채워둔 full_text,
    실패 시 RSS 요약으로 대체)를 근거로 Gemini에게 (1) 같은 사건인지, (2) 본문
    내용상 이미 지난 사건을 다루는 과거 기사인지 판단시켜 보완한다.
    GEMINI_API_KEY 미설정 시 건너뛴다(선택 기능).
    stats를 넘기면 모델·토큰·지연·모델 판단(duplicate_groups, stale_ids)을 채운다(모델 비교 측정용).
    """
    if config.get("gemini_content_filter", True) is False:
        log.info("gemini_content_filter=false — 2단계 콘텐츠 필터 생략(3단계가 같은 판단을 수행)")
        return articles
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        log.info("Gemini API 키 없음 — 2단계 콘텐츠 필터 건너뜀")
        return articles
    try:
        from google import genai
    except ImportError:
        log.warning("google-genai 패키지 미설치 — 2단계 콘텐츠 필터 건너뜀")
        return articles

    payload = [
        {
            "id": i,
            "title": a["title"],
            "published": _published_hint(a),
            "content": _content_excerpt(a),
        }
        for i, a in enumerate(articles)
    ]
    now = _now()
    prompt = _content_filter_prompt(payload, now, coverage_period(now, config.get("lookback_hours", 24)))
    schema = {
        "type": "object",
        "properties": {
            "duplicate_groups": {
                "type": "array",
                "items": {"type": "array", "items": {"type": "integer"}},
            },
            "latest_stage_ids": {"type": "array", "items": {"type": "integer"}},
            "stale_ids": {"type": "array", "items": {"type": "integer"}},
        },
        "required": ["duplicate_groups", "latest_stage_ids", "stale_ids"],
    }
    model = config.get("gemini_model", "gemini-3.5-flash")
    request = {"response_mime_type": "application/json", "response_json_schema": schema}
    if model.startswith(_LONG_OUTPUT_MODELS):
        request["max_output_tokens"] = _STAGE2_MAX_OUTPUT_TOKENS
    started = time.monotonic()
    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=request,
        )
        result = json.loads(response.text)
    except Exception as e:
        log.warning("Gemini 콘텐츠 필터 실패(건너뜀): %s", e)
        if stats is not None:
            stats.update(model=model, error=str(e)[:300])
        return articles

    usage = getattr(response, "usage_metadata", None)
    tokens = {
        "input_tokens": getattr(usage, "prompt_token_count", 0) or 0,
        "output_tokens": getattr(usage, "candidates_token_count", 0) or 0,
        "thinking_tokens": getattr(usage, "thoughts_token_count", 0) or 0,
    }
    log.info(
        "Gemini 2단계 필터 토큰 (모델 %s, in=%d out=%d thinking=%d)",
        model, tokens["input_tokens"], tokens["output_tokens"], tokens["thinking_tokens"],
    )
    if stats is not None:
        stats.update(model=model, latency_s=round(time.monotonic() - started, 1),
                     duplicate_groups=result.get("duplicate_groups", []),
                     stale_ids=result.get("stale_ids", []), **tokens)

    stale = {i for i in result.get("stale_ids", []) if isinstance(i, int) and 0 <= i < len(articles)}
    for i in stale:
        log.info("Gemini 과거 기사로 판단해 제외: %s", articles[i]["title"][:40])

    rank_list = config.get("media_rank") or []
    latest = {i for i in result.get("latest_stage_ids", []) if isinstance(i, int)}
    drop: set[int] = set(stale)
    for group in result.get("duplicate_groups", []):
        valid = [i for i in group if isinstance(i, int) and 0 <= i < len(articles) and i not in stale]
        if len(valid) < 2:
            continue
        drop.update(_group_order(valid, articles, latest, rank_list)[1:])

    kept = [a for i, a in enumerate(articles) if i not in drop]
    if drop:
        log.info("Gemini 2단계 필터(중복+과거 기사): %d건 -> %d건", len(articles), len(kept))
    return kept


def final_duplicate_check(sections: dict[str, list[dict]], config: dict) -> dict[str, list[dict]]:
    """최종 선정본 중복 점검 — 섹션 정원이 없어 수록 기사가 늘어도 같은 사건은 1건만 남긴다(2026-12-19 사용자 지시).

    3단계 분류 지시문에도 같은 규칙이 있지만, 한 번의 호출에서 수백 건을 다루다 보면 섹션을 달리해
    같은 사건이 두 번 실리는 경우가 남을 수 있다. 선정된 기사만(수십 건) Gemini에 다시 보여 같은 특정
    사건을 다룬 묶음을 받아, 각 묶음에서 섹션 순서·섹션 안 중요도 순으로 가장 앞선 기사만 남긴다.
    GEMINI_API_KEY가 없거나 호출이 실패하면 그대로 둔다(그레이스풀 스킵). config final_duplicate_check: false로 끈다.
    """
    flat = [(key, a) for key, arts in sections.items() for a in arts]
    if config.get("final_duplicate_check", True) is False or len(flat) < 2:
        return sections
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        log.info("Gemini API 키 없음 — 최종 중복 점검 건너뜀")
        return sections
    try:
        from google import genai
    except ImportError:
        log.warning("google-genai 패키지 미설치 — 최종 중복 점검 건너뜀")
        return sections

    payload = [
        {"id": i, "section": key, "title": a["title"], "source": a.get("source"), "content": _content_excerpt(a)[:500]}
        for i, (key, a) in enumerate(flat)
    ]
    prompt = (
        "다음은 오늘 국방·법무 뉴스레터에 실릴 최종 기사 목록이다(id, 섹션, 제목, 언론사, 본문 발췌).\n"
        "섹션이 서로 달라도 같은 특정 사건·발표·판결·인사를 다룬 기사들을 찾아 id로 묶어라. 같은 사건의 다른 "
        "측면(예: '○○ 소환'과 '○○ 출석')이나 다른 매체의 같은 보도도 같은 묶음이다. 단, 같은 사건의 서로 다른 "
        "단계가 각각 새 사실을 담은 독립 기사(예: 한 사건의 '기소'와 별개 인물의 '선고')이거나, 주제 범주만 같은 "
        "서로 다른 사건(예: 서로 다른 두 특검 수사)은 묶지 마라. 확신이 없으면 묶지 마라.\n\n"
        f"기사 목록:\n{json.dumps(payload, ensure_ascii=False)}"
    )
    schema = {
        "type": "object",
        "properties": {"duplicate_groups": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}}},
        "required": ["duplicate_groups"],
    }
    model = config.get("gemini_model", "gemini-3.5-flash")
    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config={"response_mime_type": "application/json", "response_json_schema": schema},
        )
        result = json.loads(response.text)
    except Exception as e:
        log.warning("최종 중복 점검 실패(건너뜀): %s", e)
        return sections

    groups = result.get("duplicate_groups") if isinstance(result, dict) else None
    if not isinstance(groups, list):
        log.warning("최종 중복 점검 응답 형식 이상(건너뜀): duplicate_groups=%r", type(groups).__name__)
        return sections
    drop: set[int] = set()
    for group in groups:
        if not isinstance(group, list):
            continue
        valid = sorted({i for i in group if isinstance(i, int) and 0 <= i < len(flat)})
        if len(valid) < 2:
            continue
        keep = valid[0]  # 섹션 순서·섹션 안 중요도 순으로 가장 앞선 기사
        for i in valid[1:]:
            if i not in drop:
                drop.add(i)
                log.info("최종 중복 점검으로 제외: %s (남김: %s)", flat[i][1]["title"][:40], flat[keep][1]["title"][:40])
    if not drop:
        log.info("최종 중복 점검: 중복 없음 (%d건)", len(flat))
        return sections
    out: dict[str, list[dict]] = {key: [] for key in sections}
    for i, (key, a) in enumerate(flat):
        if i not in drop:
            out[key].append(a)
    log.info("최종 중복 점검: %d건 -> %d건", len(flat), len(flat) - len(drop))
    return out

