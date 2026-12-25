"""국방·특검 주제 누락 점검과 보충 매체 처리(2026-12-22 사용자 지시).

앞 단계의 선별은 보도 매체 수·매체 순위·제목 유사도에 기대므로, 한 매체만 다룬 새 주제가 상한에서 잘리거나 다른
기사에 잘못 묶여 사라질 수 있다. 분류가 끝난 뒤 싣지 않은 기사를 제목만으로 다시 훑어 빠진 주제를 찾는다.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Callable

from .curation import curation_options
from .dedupe import _different_stage, _is_similar, _priority_score, _significant_tokens, normalize_title

log = logging.getLogger(__name__)

# 보탤 수 있는 섹션. 해외 전쟁·분쟁(defense_intl_law)은 기사량이 많아 점검 대상에서 뺀다.
AUDIT_SECTIONS = {
    "special_counsel": "특검 수사·기소·재판, 내란·계엄 관련 형사재판",
    "defense_general": "국방부·합참·각군 정책·인사, 작전권·부대 개편, 군 사법·징계, 병역·병영, 장병 사건사고, 군사기지 분쟁",
    "defense_nk_alliance": "북한 군사 동향, 한미동맹·주한미군·전작권, 한미·남북 외교안보",
    "defense_industry": "방위사업·방산 수출·무기체계·드론 등 미래전",
}


def _terms(config: dict, category: str) -> set[str]:
    return {
        *((config.get("keywords") or {}).get(category) or []),
        *((config.get("priority_title_terms") or {}).get(category) or []),
    }


def audit_pool(articles: list[dict], config: dict) -> list[dict]:
    """점검 대상 — 제목에 국방·특검 어휘가 있는 기사(수집 카테고리는 보지 않음), 같은 제목은 1건만, 우선순위 순."""
    terms = _terms(config, "special_counsel") | _terms(config, "defense")
    seen, pool = set(), []
    for a in articles:
        key = normalize_title(a["title"])
        if key in seen or not any(t in a["title"] for t in terms):
            continue
        seen.add(key)
        pool.append(a)
    pool.sort(key=lambda a: -_priority_score({"coverage": 1, **a}, config))
    limit = int((config.get("coverage_audit") or {}).get("max_pool", 2000))
    if len(pool) > limit:
        log.warning("주제 누락 점검 대상 %d건 중 %d건만 점검(max_pool)", len(pool), limit)
    return pool[:limit]


# 기사 엄선(config curation)을 켰을 때만 더하는 조건 — 없으면 3단계가 중요도가 낮아 뺀 주제를 이 단계가 되살린다
CURATED_LINE = ("- 독자가 오늘 꼭 알아야 할 주요 주제만 고른다(법령·제도·정책의 변화, 수사·기소·재판·징계의 진전, 군 사건·사고와 "
                "안보 상황의 실질적 변화, 주요 인사). 그 밖의 주제는 새 주제여도 고르지 않는다.\n")


def _prompt(sections: dict[str, list[dict]], pool: list[dict], recent_titles: list[str], curated: bool = False) -> str:
    selected = [a["title"] for arts in sections.values() for a in arts]
    rows = [{"id": i, "title": a["title"], "source": a["source"]} for i, a in enumerate(pool)]
    return (
        "당신은 군 법무관과 법조 종사자가 읽는 국방·법무 일간 브리핑의 편집자다. selected는 오늘 싣기로 한 기사 제목이고 "
        "pool은 싣지 않은 국방·특검 관련 기사 제목이다. pool에서 selected의 어떤 기사도 다루지 않은 주제를 찾아라.\n"
        "- 보도한 매체가 하나뿐이어도 새로운 주제면 고른다. 매체 수가 적다는 이유로 빼지 마라.\n"
        "- 같은 주제의 기사가 pool에 여럿이면 내용을 가장 잘 대표하는 1건만 고른다.\n"
        "- selected에 같은 사건이 있어도 결과가 달라지는 다음 단계(임명·기소·선고·확정 등)면 새 주제로 본다. "
        "같은 사건의 반응·논평·다른 표현은 새 주제가 아니다.\n"
        "- recently_sent(최근 발송분)와 같은 사건은 새 진전이 없으면 고르지 않는다.\n"
        "- 고르지 않는 것: 부대 봉사·기부·위문 행사, 부고·동정·채용, 포토·영상 모음, 주가·시황, 지자체 홍보, 연말 결산, "
        "사설, 단어만 겹치고 군·특검과 무관한 기사, 한국과 직접 관련 없는 해외 분쟁·외국 군 소식.\n"
        + (CURATED_LINE if curated else "") +
        "- 해당하는 주제가 없으면 빈 배열을 낸다. 중요한 순으로 나열하고 section은 다음 중 하나로 정한다: "
        f"{json.dumps(AUDIT_SECTIONS, ensure_ascii=False)}\n\n"
        f"selected:\n{json.dumps(selected, ensure_ascii=False)}\n\n"
        f"recently_sent:\n{json.dumps(recent_titles, ensure_ascii=False)}\n\n"
        f"pool:\n{json.dumps(rows, ensure_ascii=False)}"
    )


_SCHEMA = {
    "type": "object",
    "properties": {
        "uncovered": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "section": {"type": "string", "enum": list(AUDIT_SECTIONS)},
                },
                "required": ["id", "section"],
            },
        }
    },
    "required": ["uncovered"],
}


def _ask(prompt: str, config: dict) -> list:
    from google import genai

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    response = client.models.generate_content(
        model=config.get("gemini_model", "gemini-4-hydrogen"),
        contents=prompt,
        config={"response_mime_type": "application/json", "response_json_schema": _SCHEMA},
    )
    usage = getattr(response, "usage_metadata", None)
    log.info(
        "주제 누락 점검 토큰 (in=%s out=%s thinking=%s)", getattr(usage, "prompt_token_count", 0),
        getattr(usage, "candidates_token_count", 0), getattr(usage, "thoughts_token_count", 0),
    )
    return json.loads(response.text)["uncovered"]


def find_uncovered(
    sections: dict[str, list[dict]], pool: list[dict], config: dict, recent_titles: list[str] | None = None
) -> list[tuple[str, dict]]:
    """선정 기사가 다루지 않은 국방·특검 주제의 대표 기사를 (섹션 키, 기사)로 반환. 키가 없거나 꺼져 있으면 []."""
    opts = config.get("coverage_audit") or {}
    if not opts.get("enabled") or not pool:
        return []
    if not os.environ.get("GEMINI_API_KEY"):
        log.info("Gemini API 키 없음 — 국방·특검 주제 누락 점검 건너뜀")
        return []
    found, used = [], set()
    curated = curation_options(config)["enabled"]
    for row in _ask(_prompt(sections, pool, recent_titles or [], curated), config):
        i, key = row.get("id"), row.get("section")
        if not isinstance(i, int) or not 0 <= i < len(pool) or i in used or key not in AUDIT_SECTIONS:
            continue
        used.add(i)
        found.append((key, pool[i]))
    limit = int(opts.get("max_additions", 20))
    if len(found) > limit:
        log.warning("누락 주제 %d건 중 %d건만 보탬(max_additions)", len(found), limit)
    for key, a in found[:limit]:
        log.info("누락 주제 추가 [%s] %s (%s)", key, a["title"][:50], a["source"])
    log.info("주제 누락 점검: 대상 %d건, 추가 %d건", len(pool), len(found[:limit]))
    return found[:limit]


def _same_event(a: dict, b: dict, config: dict) -> bool:
    na, nb = normalize_title(a["title"]), normalize_title(b["title"])
    return not _different_stage(na, nb) and _is_similar(
        na, _significant_tokens(na), nb, _significant_tokens(nb),
        config.get("dedupe_threshold", 82), config.get("dedupe_overlap_threshold", 40),
        config.get("dedupe_min_shared_tokens", 2), {}, 1, 0, 0,
    )


def fill_from_fallback_media(
    sections: dict[str, list[dict]], articles: list[dict], config: dict, verify: Callable[[list[dict]], list[dict]]
) -> None:
    """국방 분야 기사가 min_defense건 미만이면 모자란 만큼 보충 매체 기사를 [국방 일반]에 더한다(sections를 고침).

    verify: 링크 복원·기발송·발행일 검증을 거쳐 실을 수 있는 기사만 돌려주는 함수.
    """
    need = int((config.get("fallback_media") or {}).get("min_defense", 0))
    count = sum(len(arts) for key, arts in sections.items() if key.startswith("defense_"))
    if count >= need or not articles:
        return
    terms = _terms(config, "defense")
    ranked = sorted(
        (a for a in articles if any(t in a["title"] for t in terms)),
        key=lambda a: -_priority_score({**a, "coverage": 1}, config),
    )
    placed = [a for arts in sections.values() for a in arts]
    for a in ranked:
        if count >= need:
            break
        if any(_same_event(a, b, config) for b in placed) or not verify([a]):
            continue
        sections["defense_general"].append(a)
        placed.append(a)
        count += 1
        log.info("보충 매체 기사 추가: %s (%s)", a["title"][:50], a["source"])
